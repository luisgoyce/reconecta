"""
Reconecta – Extracción de nombre/cédula de texto libre.
Versión ligera: extrae lo que la persona quiere buscar sin necesidad de LLM.
Usa Claude solo como fallback para mensajes muy ambiguos.
"""
import re
import os
import logging

logger = logging.getLogger("reconecta.structurer")


def extraer_nombre_busqueda(texto: str) -> str:
    """
    Extrae el nombre o cédula que la persona quiere buscar de un mensaje de texto libre.
    Intenta primero con reglas simples; si no puede, usa el texto limpio directamente.
    No necesita LLM para el 90% de los casos.
    """
    texto = texto.strip()

    # Si es una cédula, devolver directo
    cedula = extraer_cedula(texto)
    if cedula:
        return cedula

    # Patrones comunes de búsqueda en español venezolano
    patrones = [
        r"(?:busco|buscando)\s+a\s+(.+)",
        r"(?:estoy\s+buscando)\s+a\s+(.+)",
        r"(?:donde\s+est[áa]|d[óo]nde\s+est[áa])\s+(.+)",
        r"(?:saben?\s+(?:algo\s+)?de)\s+(.+)",
        r"(?:informaci[óo]n\s+(?:de|sobre))\s+(.+)",
        r"(?:han\s+visto\s+a)\s+(.+)",
        r"(?:alguien\s+(?:sabe|conoce|ha\s+visto)\s+(?:de\s+|a\s+)?)\s*(.+)",
        r"(?:necesito\s+(?:encontrar|ubicar|saber\s+de))\s+(.+)",
        r"(?:me\s+pueden?\s+ayudar\s+(?:a\s+)?(?:buscar|encontrar|ubicar))\s+(?:a\s+)?(.+)",
    ]

    texto_lower = texto.lower()
    for patron in patrones:
        match = re.search(patron, texto_lower, re.IGNORECASE)
        if match:
            nombre = match.group(1).strip()
            # Limpiar sufijos comunes
            nombre = re.sub(
                r"\s*[,.]?\s*(?:que\s+viv[íi]a|de\s+\d+\s+a[ñn]os|ten[ií]a\s+\d+|"
                r"ella?\s+(?:viv[ií]a|estaba|trabajaba)|por\s+favor|gracias|ayuda|"
                r"urgente|porfavor|porfa).*$",
                "",
                nombre,
                flags=re.IGNORECASE,
            ).strip()
            nombre = re.sub(r"[?.!]+$", "", nombre).strip()
            if nombre and len(nombre) >= 2:
                return nombre.title()

    # Si el texto parece un nombre directo (2-5 palabras, sin verbos obvios)
    palabras = texto.split()
    if 1 <= len(palabras) <= 6:
        # Verificar que no es un comando/pregunta
        primeras = palabras[0].lower()
        no_nombres = {
            "hola", "ayuda", "help", "como", "cómo", "que", "qué",
            "cuando", "cuándo", "gracias", "ok", "si", "no", "buenas",
            "buenos", "hey", "oye", "mira", "dime",
        }
        if primeras not in no_nombres:
            return texto.title()

    # Fallback: devolver el texto limpio
    if len(texto) >= 2:
        return texto

    return ""


def extraer_cedula(texto: str) -> str:
    """Extrae un número de cédula de un texto."""
    # Patrones: V-12345678, V12345678, 12345678, CI 12345678
    match = re.search(
        r"(?:V[-.:\s]?|E[-.:\s]?|CI[-.:\s]?|c[ée]dula[-.:\s]?)?(\d{6,10})",
        texto,
        re.IGNORECASE,
    )
    if match:
        digitos = match.group(1)
        if 6 <= len(digitos) <= 10:
            return digitos
    return ""
