import os
import requests
from flask import Flask, request

app = Flask(__name__)

# Estos 3 datos se configuran como variables de entorno en Render (no van en el código)
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "")
WA_TOKEN = os.environ.get("WA_TOKEN", "")
PHONE_ID = os.environ.get("PHONE_ID", "")

MENU = (
    "🍔 *Menú*\n\n"
    "*Hamburguesas*\n"
    "• Clásica: $55\n"
    "• Doble: $70\n"
    "• Tocino BBQ: $65\n\n"
    "*Hot dogs*\n"
    "• Clásico: $50\n"
    "• Tocino y queso: $65"
)

HORARIO = "🕔 Abrimos todos los días de 5:00 p. m. a 12:00 a. m."
UBICACION = "📍 Plaza Las Palmas, Avenida Pensiones, Mérida, Yucatán."

AYUDA = (
    "¡Hola! 👋 Soy el asistente del carrito. Escribe:\n"
    "• *menú* para ver productos y precios\n"
    "• *horario* para saber cuándo abrimos\n"
    "• *ubicación* para saber dónde estamos\n"
    "• *pedido* para hacer tu pedido"
)


def respuesta(texto):
    t = texto.lower()
    if any(p in t for p in ["menu", "menú", "precio", "cuanto", "cuánto", "carta"]):
        return MENU
    if any(p in t for p in ["horario", "hora", "abren", "abierto", "cierran"]):
        return HORARIO
    if any(p in t for p in ["ubicacion", "ubicación", "donde", "dónde", "direccion", "dirección"]):
        return UBICACION
    if any(p in t for p in ["pedido", "pedir", "quiero", "ordenar", "orden"]):
        return (
            "¡Con gusto! 🙌 Escríbenos qué quieres pedir y a nombre de quién. "
            "En un momento te confirmamos."
        )
    return AYUDA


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
                    if msg.get("type") == "text":
                        texto = msg["text"]["body"]
                        enviar(msg["from"], respuesta(texto))
                    else:
                        enviar(msg["from"], AYUDA)
    except Exception as e:
        print("Error:", e)
    return "ok", 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
