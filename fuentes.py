"""
Reconecta – Fuentes externas.
Consulta las plataformas existentes de búsqueda de desaparecidos.
"""
import httpx
import logging
from typing import Optional

logger = logging.getLogger("reconecta.fuentes")

# ─── Venezuela Reporta (API abierta, sin llave) ───────────
VREPORTA_BASE = "https://venezuelareporta.org/api/v1"


async def buscar_venezuelareporta(
    query: str, status: Optional[str] = None, limit: int = 20
) -> dict:
    """
    Busca en Venezuela Reporta (52K+ registros consolidados de múltiples fuentes).
    API abierta, sin llave, CORS abierto. Límite: 120 req/min.
    """
    params = {"q": query, "limit": limit}
    if status:
        params["status"] = status

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{VREPORTA_BASE}/personas", params=params)
            resp.raise_for_status()
            data = resp.json()
            return {
                "fuente": "Venezuela Reporta",
                "fuente_url": "https://venezuelareporta.org",
                "total": data.get("total", 0),
                "personas": data.get("personas", []),
                "ok": True,
            }
    except Exception as e:
        logger.error(f"Error consultando Venezuela Reporta: {e}")
        return {"fuente": "Venezuela Reporta", "ok": False, "error": str(e), "personas": []}


async def buscar_hospitales_vreporta(
    query: str, hospital: Optional[str] = None, limit: int = 20
) -> dict:
    """
    Busca en las listas de hospitales consolidadas por Venezuela Reporta.
    """
    params = {"q": query, "limit": limit}
    if hospital:
        params["hospital"] = hospital

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{VREPORTA_BASE}/ingresos", params=params)
            resp.raise_for_status()
            data = resp.json()
            return {
                "fuente": "Hospitales (Venezuela Reporta)",
                "fuente_url": "https://venezuelareporta.org",
                "total": data.get("total", 0),
                "personas": data.get("personas", []),
                "ok": True,
            }
    except Exception as e:
        logger.error(f"Error consultando hospitales VReporta: {e}")
        return {"fuente": "Hospitales (Venezuela Reporta)", "ok": False, "error": str(e), "personas": []}


# ─── Búsqueda consolidada en todas las fuentes ────────────
async def buscar_en_todas(query: str, limit: int = 10) -> list[dict]:
    """
    Busca en todas las fuentes disponibles y devuelve resultados consolidados.
    """
    import asyncio

    tareas = [
        buscar_venezuelareporta(query, limit=limit),
        buscar_hospitales_vreporta(query, limit=limit),
    ]

    resultados = await asyncio.gather(*tareas, return_exceptions=True)

    fuentes = []
    for r in resultados:
        if isinstance(r, Exception):
            logger.error(f"Error en búsqueda: {r}")
            continue
        if isinstance(r, dict):
            fuentes.append(r)

    return fuentes


def formatear_resultados_whatsapp(query: str, fuentes: list[dict]) -> str:
    """
    Formatea los resultados de múltiples fuentes para WhatsApp.
    """
    total_global = sum(f.get("total", 0) for f in fuentes if f.get("ok"))
    errores = [f["fuente"] for f in fuentes if not f.get("ok")]

    if total_global == 0 and not errores:
        return (
            f"No encontramos resultados para *\"{query}\"* en ninguna plataforma.\n\n"
            "Puedes intentar:\n"
            "• Buscar con otro nombre o apellido\n"
            "• Buscar por cédula\n"
            "• Registrarlo en venezuelareporta.org/reportar\n\n"
            "Escribe otro nombre para buscar."
        )

    partes = [f"🔍 *Resultados para \"{query}\"*\n"]

    for fuente in fuentes:
        if not fuente.get("ok"):
            continue

        personas = fuente.get("personas", [])
        if not personas:
            continue

        partes.append(f"📋 *{fuente['fuente']}* ({fuente.get('total', 0)} encontrados)")

        for i, p in enumerate(personas[:5]):
            estatus = p.get("status", p.get("estatus", ""))
            nombre = p.get("nombre", "Sin nombre")

            emoji = {
                "buscando": "🔍",
                "a_salvo": "✅",
                "encontrado": "✅",
                "fallecido": "🕯️",
            }.get(estatus, "❓")

            estatus_texto = {
                "buscando": "Se busca",
                "a_salvo": "A salvo",
                "encontrado": "Encontrado/a",
            }.get(estatus, estatus or "Sin estado")

            linea = f"{emoji} *{nombre}* — {estatus_texto}"

            edad = p.get("edad")
            if edad:
                linea += f" · {edad} años"

            zona = p.get("zona") or p.get("ubicacion") or p.get("ciudad") or ""
            if zona:
                linea += f" · {zona}"

            ficha_url = p.get("ficha_url")
            if ficha_url:
                linea += f"\n   👉 {ficha_url}"

            partes.append(linea)

        if fuente.get("total", 0) > 5:
            partes.append(f"   ...y {fuente['total'] - 5} más en {fuente['fuente_url']}")

        partes.append("")

    if errores:
        partes.append(f"⚠️ No pudimos consultar: {', '.join(errores)}")

    partes.append(
        "────────────────\n"
        "ℹ️ Información comunitaria, NO verificada oficialmente.\n"
        "Confirma siempre por medios oficiales.\n"
        "Fuente: Venezuela Reporta (venezuelareporta.org)\n\n"
        "📝 Envía otro nombre para buscar."
    )

    return "\n".join(partes)


def formatear_resultados_web(fuentes: list[dict]) -> list[dict]:
    """
    Consolida los resultados de múltiples fuentes en una lista plana para la web.
    """
    todos = []
    for fuente in fuentes:
        if not fuente.get("ok"):
            continue
        for p in fuente.get("personas", []):
            p["_fuente"] = fuente["fuente"]
            p["_fuente_url"] = fuente.get("fuente_url", "")
            todos.append(p)
    return todos
