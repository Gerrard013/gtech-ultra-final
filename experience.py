"""G Tech Experience: isolated storefront preview, never creates a charge."""
from flask import Blueprint, abort, render_template, request, session, make_response
import secrets
import re
from urllib.parse import urlencode

experience = Blueprint("experience", __name__)
PRODUCTS = {
    "rena": ("Rena natalina", 2490, "Natal"),
    "boneco": ("Boneco de neve articulado", 2990, "Natal"),
    "kit-2-renas": ("Kit 2 renas", 4490, "Natal"),
    "kit-2-bonecos": ("Kit 2 bonecos", 5490, "Natal"),
    "kit-misto": ("Kit misto", 4990, "Natal"),
    "kit-natal-premium": ("Kit Natal Premium", 8990, "Natal"),
    "desk-organizer": ("Desk Organizer 3D", 6990, "Organização"),
    "nfc": ("Plaquinha NFC", 8000, "Tecnologia"),
}
MAX_QUANTITY = 8  # Preview guard, not a stock assertion.

def money(cents):
    return "R$ " + f"{cents // 100},{cents % 100:02d}"

def calculate_cart(raw):
    """Accept only known SKUs and bounded integer quantities; ignore no inputs."""
    if set(raw) - set(PRODUCTS):
        raise ValueError("Produto desconhecido")
    items = []
    for sku, values in raw.items():
        if len(values) != 1 or not re.fullmatch(r"[0-8]", values[0]):
            raise ValueError("Quantidade inválida")
        qty = int(values[0])
        if qty:
            title, cents, _ = PRODUCTS[sku]
            items.append({"sku": sku, "title": title, "qty": qty, "cents": cents * qty})
    if sum(i["qty"] for i in items) > 20:
        raise ValueError("Limite de 20 itens por consulta")
    return items, sum(i["cents"] for i in items)

@experience.route("/loja", methods=["GET", "POST"])
@experience.route("/catalogo", methods=["GET"])
def storefront():
    session.setdefault("experience_csrf", secrets.token_urlsafe(32))
    selected = request.args.get("produto", "")
    if selected and selected not in PRODUCTS:
        abort(404)
    items, subtotal, cep, whatsapp = [], 0, "", ""
    if request.method == "POST":
        token = request.form.get("csrf", "")
        if not token or not secrets.compare_digest(token, session["experience_csrf"]):
            abort(400)
        if set(request.form) - (set(PRODUCTS) | {"csrf", "cep"}):
            abort(400)
        try:
            items, subtotal = calculate_cart({k: request.form.getlist(k) for k in request.form if k in PRODUCTS})
        except ValueError:
            abort(422)
        cep = request.form.get("cep", "").strip()
        if cep and not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", cep):
            abort(422)
        if items:
            message = "Olá! Gostaria de confirmar disponibilidade e entrega na G Tech Experience. "
            message += "; ".join(f'{i["qty"]}x {i["title"]}' for i in items)
            message += ". Subtotal dos produtos: " + money(subtotal) + ". Frete a confirmar."
            if cep:
                message += " CEP: " + cep
            whatsapp = "https://wa.me/5591986152222?" + urlencode({"text": message})
    response = make_response(render_template("experience.html", products=PRODUCTS, money=money,
        selected=selected, items=items, subtotal=subtotal, cep=cep, whatsapp=whatsapp,
        csrf=session["experience_csrf"]))
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response
