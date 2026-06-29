"""
Reconecta – Motor de matching de personas.
Usa RapidFuzz para matching difuso de nombres + reglas de cédula/edad/ubicación.
"""
from rapidfuzz import fuzz
from database import normalizar_nombre, buscar_por_cedula


# Umbrales de confianza
UMBRAL_AUTO = 0.90       # Auto-match, notificar directo
UMBRAL_REVISION = 0.60   # Cola de revisión humana
UMBRAL_DESCARTE = 0.60   # Por debajo, descartar


def calcular_score(persona_nueva: dict, candidato: dict) -> float:
    """Calcula un score de similitud entre 0 y 1 para dos registros de persona."""
    scores = []
    pesos = []

    # 1. Nombre (peso mayor)
    nombre_a = normalizar_nombre(persona_nueva.get("nombre_completo", ""))
    nombre_b = normalizar_nombre(candidato.get("nombre_completo", ""))
    if nombre_a and nombre_b:
        # Combinar token_sort_ratio y partial_ratio
        token_sort = fuzz.token_sort_ratio(nombre_a, nombre_b) / 100.0
        partial = fuzz.partial_ratio(nombre_a, nombre_b) / 100.0
        score_nombre = 0.6 * token_sort + 0.4 * partial
        scores.append(score_nombre)
        pesos.append(0.55)

    # 2. Cédula (match exacto, peso alto)
    cedula_a = persona_nueva.get("cedula")
    cedula_b = candidato.get("cedula")
    if cedula_a and cedula_b:
        cedula_a_clean = "".join(c for c in str(cedula_a) if c.isdigit())
        cedula_b_clean = "".join(c for c in str(cedula_b) if c.isdigit())
        if cedula_a_clean and cedula_b_clean:
            score_cedula = 1.0 if cedula_a_clean == cedula_b_clean else 0.0
            scores.append(score_cedula)
            pesos.append(0.25)

    # 3. Edad (tolerancia de ±5 años)
    edad_a = persona_nueva.get("edad")
    edad_b = candidato.get("edad")
    if edad_a and edad_b:
        try:
            diff = abs(int(edad_a) - int(edad_b))
            score_edad = max(0, 1.0 - diff / 10.0)
            scores.append(score_edad)
            pesos.append(0.10)
        except (ValueError, TypeError):
            pass

    # 4. Ubicación (fuzzy match)
    ubi_a = persona_nueva.get("ultima_ubicacion") or persona_nueva.get("barrio_sector") or ""
    ubi_b = candidato.get("ultima_ubicacion") or candidato.get("barrio_sector") or ""
    if ubi_a and ubi_b:
        score_ubi = fuzz.token_sort_ratio(
            normalizar_nombre(ubi_a), normalizar_nombre(ubi_b)
        ) / 100.0
        scores.append(score_ubi)
        pesos.append(0.10)

    if not scores:
        return 0.0

    # Promedio ponderado normalizado
    total_peso = sum(pesos)
    return sum(s * p for s, p in zip(scores, pesos)) / total_peso


def buscar_matches(conn, persona_nueva: dict) -> list[dict]:
    """
    Busca matches para una persona nueva contra la BD.
    - Si la persona nueva tiene estatus 'buscado', busca entre encontrados/en_refugio/etc.
    - Si la persona nueva tiene estatus diferente, busca entre 'buscado'.
    """
    estatus_nuevo = persona_nueva.get("estatus", "buscado")

    if estatus_nuevo == "buscado":
        # Busco a alguien → buscar entre los que ya fueron reportados como encontrados
        target_estatus = "('visto_con_vida','en_refugio','en_hospital','encontrado','fallecido')"
    else:
        # Reporto haber encontrado a alguien → buscar entre los que están siendo buscados
        target_estatus = "('buscado',)"

    # Primero: match exacto por cédula
    cedula = persona_nueva.get("cedula")
    if cedula:
        matches_cedula = buscar_por_cedula(conn, cedula)
        matches_cedula = [m for m in matches_cedula if m["estatus"] in target_estatus.strip("()").replace("'", "").split(",")]
        if matches_cedula:
            return [
                {**m, "score": calcular_score(persona_nueva, m)}
                for m in matches_cedula
            ]

    # Segundo: búsqueda amplia por nombre con scoring
    nombre = persona_nueva.get("nombre_completo", "")
    if not nombre:
        return []

    # Obtener candidatos: todos los que tienen estatus complementario
    rows = conn.execute(
        f"SELECT * FROM personas WHERE estatus IN {target_estatus} ORDER BY created_at DESC LIMIT 500"
    ).fetchall()
    candidatos = [dict(r) for r in rows]

    resultados = []
    for cand in candidatos:
        score = calcular_score(persona_nueva, cand)
        if score >= UMBRAL_DESCARTE:
            resultados.append({**cand, "score": score})

    resultados.sort(key=lambda x: x["score"], reverse=True)
    return resultados[:10]
