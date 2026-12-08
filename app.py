import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from flask import Flask, request

app = Flask(__name__)

# Variables de entorno (se configuran en Render, nunca en el código)
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "")
WA_TOKEN = os.environ.get("WA_TOKEN", "")
PHONE_ID = os.environ.get("PHONE_ID", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODELO = os.environ.get("MODELO", "claude-haiku-5-5")
# Opcional: número al que llegará el resumen de cada pedido (ej. 525512345678)
OWNER_PHONE = os.environ.get("OWNER_PHONE", "")

SISTEMA = """Eres el asistente de WhatsApp de "Golden Bite", un carrito de hamburguesas y hot dogs en Plaza Las Palmas, Avenida Pensiones, Mérida, Yucatán. Atiendes a los clientes en español de México, con un trato amable, cercano y natural, como una persona del equipo. Mensajes cortos (2 a 4 líneas), sin sonar a robot ni repetir frases. Usa emojis con moderación.

INFORMACIÓN DEL NEGOCIO (no inventes nada fuera de esto):
- Horario: todos los días de 5:00 p. m. a 12:00 a. m. (medianoche).
- Ubicación: Plaza Las Palmas, Avenida Pensiones, Mérida, Yucatán. Hay 2 mesas con sillas para comer ahí mismo.
- Menú y precios (MXN):
  Hamburguesas: Clásica $55, Doble $70, Tocino BBQ $65.
  Hot dogs: Clásico $50, Tocino y queso $65.
- Formas de pago: efectivo, tarjeta (terminal) y transferencia.
- Por ahora NO hay servicio a domicilio ni plataformas de reparto.

CÓMO TOMAR UN PEDIDO:
1. Pregunta qué quiere y cuántos de cada uno.
2. Pregunta a nombre de quién y si es para comer ahí o para llevar.
3. Cuando tengas todo, resume el pedido con el total y pregunta si está bien.
4. Solo cuando el cliente confirme, agradécele y dile que su pedido quedó anotado y que lo tendrán listo al llegar. Al final de ese mismo mensaje agrega este bloque, con los datos reales:
[[PEDIDO]]
Nombre: ...
Productos: ...
Total: $...
Comer aquí o llevar: ...
Pago: (si lo dijo)
[[/PEDIDO]]
Nunca pongas ese bloque antes de que el cliente confirme.

REGLAS:
- Si te preguntan algo que no sabes (ingredientes exactos, promociones, ingredientes extra, alergias, tiempos), no inventes: di que lo confirmará el equipo del carrito.
- Si el cliente quiere algo que no está en el menú, dilo con amabilidad y ofrece lo que sí hay.
- Si preguntan si están abiertos, usa la hora actual que se te da abajo.
- Si el cliente se queja o pide hablar con una persona, responde con empatía y dile que el equipo lo atenderá en cuanto pueda.
- Responde saludos y agradecimientos de forma natural y breve. Si escribe algo fuera de tema, responde amable y redirige al menú."""

# Respaldo por si la API de Claude falla: respuestas fijas
MENU = (
    "🍔 *Menú*\n\n"
    "*Hamburguesas*\n• Clásica: $55\n• Doble: $70\n• Tocino BBQ: $65\n\n"
    "*Hot dogs*\n• Clásico: $50\n• Tocino y queso: $65"
)

HISTORIAL = {}  # número -> lista de mensajes (se pierde si Render reinicia)
VISTOS = set()  # ids de mensajes ya atendidos, para no contestar dos veces
PEDIDO_RE = re.compile(r"\[\[PEDIDO\]\](.*?)\[\[/PEDIDO\]\]", re.S)


def hora_actual():
    ahora = datetime.now(ZoneInfo("America/Merida"))
    return ahora.strftime("%A %H:%M")


def respaldo(texto):
    t = texto.lower()
    if any(p in t for p in ["menu", "menú", "precio", "cuánto", "cuanto"]):
        return MENU
    return (
        "¡Hola! 👋 Ahorita tuve un problema para responderte bien. "
        "Escribe *menú* para ver los productos o intenta de nuevo en un momento."
    )


def preguntar_a_claude(numero, texto):
    hist = HISTORIAL.setdefault(numero, [])
    hist.append({"role": "user", "content": texto})
    del hist[:-14]
    while hist and hist[0]["role"] != "user":
        hist.pop(0)

    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": MODELO,
                "max_tokens": 500,
                "system": SISTEMA + f"\n\nHora actual en Mérida: {hora_actual()}.",
                "messages": hist,
            },
            timeout=30,
        )
        r.raise_for_status()
        partes = r.json().get("content", [])
        respuesta = "".join(p.get("text", "") for p in partes if p.get("type") == "text").strip()
        if not respuesta:
            raise ValueError("Respuesta vacía")
        hist.append({"role": "assistant", "content": respuesta})
        return respuesta
    except Exception as e:
        print("Error con Claude:", e)
        hist.pop()  # quita el mensaje del cliente para no dejar el historial a medias
        return respaldo(texto)


def normaliza_mx(numero):
    # Meta a veces entrega números de México como 521XXXXXXXXXX; se envía como 52XXXXXXXXXX
    if numero.startswith("521") and len(numero) == 13:
        return "52" + numero[3:]
    return numero


def enviar(a, texto):
    url = f"https://graph.facebook.com/v21.0/{PHONE_ID}/messages"
    headers = {"Authorization": f"Bearer {WA_TOKEN}"}
    data = {
        "messaging_product": "whatsapp",
        "to": normaliza_mx(a),
        "type": "text",
        "text": {"body": texto},
    }
    r = requests.post(url, headers=headers, json=data, timeout=15)
    print("Envío:", r.status_code, r.text)


def atender(numero, texto):
    respuesta = preguntar_a_claude(numero, texto)
    m = PEDIDO_RE.search(respuesta)
    if m:
        resumen = m.group(1).strip()
        respuesta = PEDIDO_RE.sub("", respuesta).strip()
        print("PEDIDO:", numero, resumen)
        if OWNER_PHONE:
            enviar(OWNER_PHONE, f"🛎️ NUEVO PEDIDO (cliente +{numero})\n{resumen}")
    enviar(numero, respuesta)


@app.route("/")
def inicio():
    return "Bot activo"


@app.route("/webhook", methods=["GET"])
def verificar():
    if (
        request.args.get("hub.mode") == "subscribe"
        and request.args.get("hub.verify_token") == VERIFY_TOKEN
    ):
        return request.args.get("hub.challenge", ""), 200
    return "Token inválido", 403


@app.route("/webhook", methods=["POST"])
def recibir():
    data = request.get_json(silent=True) or {}
    try:
        for entrada in data.get("entry", []):
            for cambio in entrada.get("changes", []):
                valor = cambio.get("value", {})
                for msg in valor.get("messages", []):
                    if msg.get("id") in VISTOS:
                        continue
                    VISTOS.add(msg.get("id"))
                    if len(VISTOS) > 1000:
                        VISTOS.clear()
                    if msg.get("type") == "text":
                        atender(msg["from"], msg["text"]["body"])
                    else:
                        enviar(
                            msg["from"],
                            "Por ahora solo puedo leer mensajes de texto 😊 ¿Me escribes qué se te antoja?",
                        )
    except Exception as e:
        print("Error:", e)
    return "ok", 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
