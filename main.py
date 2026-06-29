"""
Reconecta – Meta-buscador de desaparecidos vía WhatsApp + Web.
Busca en las plataformas existentes (Venezuela Reporta, etc.) y devuelve
resultados consolidados. No es otro registro — es la interfaz de WhatsApp
al ecosistema que ya existe.
"""
import os
import logging
import httpx
from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv

load_dotenv()

from fuentes import buscar_en_todas, formatear_resultados_whatsapp, formatear_resultados_web
from structurer import extraer_nombre_busqueda

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reconecta")

app = FastAPI(title="Reconecta", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory="templates")

META_VERIFY_TOKEN = os.environ.get("META_VERIFY_TOKEN", "rocky_webhook_secret")
META_ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN", "")
META_PHONE_NUMBER_ID = os.environ.get("META_PHONE_NUMBER_ID", "")
META_API_VERSION = os.environ.get("META_API_VERSION", "v19.0")


# ─── WhatsApp Webhook ──────────────────────────────────────
@app.get("/webhook")
async def verify_webhook(request: Request):
    """Verificación del webhook de Meta (challenge)."""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode == "subscribe" and token == META_VERIFY_TOKEN:
        logger.info("Webhook verificado.")
        return PlainTextResponse(content=challenge)
    return PlainTextResponse(content="Forbidden", status_code=403)


@app.post("/webhook")
async def receive_webhook(request: Request):
    """Recibe mensajes de WhatsApp y los procesa."""
    body = await request.json()

    try:
        entry = body.get("entry", [{}])[0]
        changes = entry.get("changes", [{}])[0]
        value = changes.get("value", {})
        messages = value.get("messages", [])

        for msg in messages:
            telefono = msg.get("from", "")
            msg_type = msg.get("type", "")

            if msg_type == "text":
                texto = msg["text"]["body"]
                await procesar_mensaje(telefono, texto)
            else:
                await enviar_whatsapp(
                    telefono,
                    "🙏 Envía el *nombre* de la persona que buscas como texto.\n"
                    "Ejemplo: María González"
                )
    except Exception as e:
        logger.error(f"Error procesando webhook: {e}", exc_info=True)

    return {"status": "ok"}


async def procesar_mensaje(telefono: str, texto: str):
    """Procesa un mensaje entrante — todo es una búsqueda."""
    texto_limpio = texto.strip()
    texto_lower = texto_limpio.lower()

    # Ayuda
    if texto_lower in ("hola", "ayuda", "help", "info", "menu", "menú", "inicio"):
        await enviar_whatsapp(telefono, MENSAJE_BIENVENIDA)
        return

    # Extraer el nombre/cédula a buscar
    query = extraer_nombre_busqueda(texto_limpio)

    if not query or len(query) < 2:
        await enviar_whatsapp(
            telefono,
            "Escribe el *nombre* o la *cédula* de la persona que buscas.\n\n"
            "Ejemplo: _María González_ o _V-12345678_"
        )
        return

    # Buscar en todas las fuentes
    await enviar_whatsapp(telefono, f"🔎 Buscando *{query}* en las plataformas de desaparecidos...")

    fuentes = await buscar_en_todas(query, limit=10)
    respuesta = formatear_resultados_whatsapp(query, fuentes)
    await enviar_whatsapp(telefono, respuesta)


async def enviar_whatsapp(telefono: str, texto: str):
    """Envía un mensaje de texto vía WhatsApp Cloud API."""
    if not META_ACCESS_TOKEN or not META_PHONE_NUMBER_ID:
        logger.warning(f"WhatsApp no configurado. Mensaje para {telefono}: {texto[:100]}...")
        return

    # WhatsApp tiene límite de 4096 caracteres por mensaje
    if len(texto) > 4000:
        partes = []
        lineas = texto.split("\n")
        parte_actual = ""
        for linea in lineas:
            if len(parte_actual) + len(linea) + 1 > 3900:
                partes.append(parte_actual)
                parte_actual = linea
            else:
                parte_actual += ("\n" if parte_actual else "") + linea
        if parte_actual:
            partes.append(parte_actual)

        for parte in partes:
            await _enviar_mensaje_wa(telefono, parte)
    else:
        await _enviar_mensaje_wa(telefono, texto)


async def _enviar_mensaje_wa(telefono: str, texto: str):
    url = f"https://graph.facebook.com/{META_API_VERSION}/{META_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {META_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": telefono,
        "type": "text",
        "text": {"body": texto},
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code != 200:
            logger.error(f"Error enviando WhatsApp: {resp.status_code} {resp.text}")


MENSAJE_BIENVENIDA = """🤝 *Reconecta — Terremoto de La Guaira*

Buscamos en *todas las plataformas* de desaparecidos a la vez:
• Venezuela Reporta (52.000+ registros)
• Listas de hospitales y refugios
• Y más fuentes consolidadas

*¿Cómo se usa?*

Escribe el *nombre* o la *cédula* de la persona que buscas:

_María González_
_V-12345678_
_Busco a Pedro Pérez de Caraballeda_

Te devolvemos los resultados de todas las plataformas en un solo mensaje.

━━━━━━━━━━━━━━━━━━
📋 *PLATAFORMAS DE DESAPARECIDOS*

🔍 Venezuela Te Busca (74.000+ registros)
https://venezuelatebusca.com/

🔍 Venezuela Reporta (52.000+ registros)
https://venezuelareporta.org/

🔍 Desaparecidos Terremoto Venezuela
https://desaparecidosterremotovenezuela.com/

🔍 Red de Ayuda Venezuela
https://redayudavenezuela.com/

🔍 SOS Venezuela 2026
https://sosvenezuela2026.com/

🔍 Hazlo Hoy · Venezuela Ayuda
https://terremoto.hazlohoy.org/

━━━━━━━━━━━━━━━━━━
🏥 *PERSONAS EN HOSPITALES*

🏥 Hospitales en Venezuela
https://hospitalesenvenezuela.com/

🏥 Pacientes Terremoto Vzla
https://pacientesterremotovzla.lovable.app/

🏥 Localiza Pacientes (gobierno)
https://localizapacientes.com/

━━━━━━━━━━━━━━━━━━
👶 *NIÑOS SEPARADOS*

👶 Reencuentro Seguro VE
https://reencuentroseguro.com/

━━━━━━━━━━━━━━━━━━
🗺️ *MAPAS Y REFUGIOS*

🗺️ Mapa de la emergencia
https://venezuelareporta.org/mapa

🏠 Refugios Venezuela
https://refugiosvenezuela.com/

━━━━━━━━━━━━━━━━━━
⚠️ Información comunitaria, NO oficial. Confirma siempre por medios oficiales.

📝 Envía un nombre para buscar en todas las plataformas a la vez."""


# ─── Web Pública ───────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def pagina_inicio(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/buscar", response_class=HTMLResponse)
async def pagina_buscar(
    request: Request,
    q: str = Query(default="", max_length=200),
):
    resultados = []
    fuentes_info = []
    if q.strip():
        fuentes = await buscar_en_todas(q.strip(), limit=20)
        resultados = formatear_resultados_web(fuentes)
        fuentes_info = fuentes
    return templates.TemplateResponse(
        "buscar.html",
        {
            "request": request,
            "q": q,
            "resultados": resultados,
            "fuentes": fuentes_info,
        },
    )


# ─── Health ────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "service": "reconecta", "tipo": "meta-buscador"}
