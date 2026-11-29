"""Server-side shipping quote adapter. No credentials or parcel guesses in source."""
import json
import os
import re
import urllib.request
from decimal import Decimal, InvalidOperation

ENDPOINT = "https://melhorenvio.com.br/api/v2/me/shipment/calculate"
# Conservative shipping class, not measured product dimensions. Weight in kg.
SMALL_PARCEL = {"height": 15.0, "width": 15.0, "length": 15.0, "weight": 0.5}

def config_for(sku):
    token = os.getenv("GTECH_MELHOR_ENVIO_TOKEN", "").strip()
    cep = re.sub(r"\D", "", os.getenv("GTECH_SHIPPING_ORIGIN_CEP", ""))
    try:
        parcels = json.loads(os.getenv("GTECH_3D_PARCELS_JSON", "{}"))
        if not isinstance(parcels, dict):
            return None
        confirmed = {x.strip() for x in os.getenv("GTECH_3D_SMALL_PARCEL_SKUS", "").split(",") if x.strip()}
        parcel = parcels.get(sku, SMALL_PARCEL if sku in confirmed else None)
        if parcel is None:
            return None
        dimensions = {key: float(parcel[key]) for key in ("height", "width", "length", "weight")}
        if not all(0 < v <= 100 for v in dimensions.values()) or dimensions["weight"] > 30:
            return None
        if not token or not re.fullmatch(r"\d{8}", cep):
            return None
        return token, cep, dimensions
    except (ValueError, TypeError, KeyError, OverflowError):
        return None

def quote_correios(sku, destination, value_cents, quantity=1):
    """Quote every verified parcel together; never multiply an estimated freight."""
    if (not isinstance(destination, str) or not re.fullmatch(r"\d{8}", destination)
            or not isinstance(value_cents, int) or isinstance(value_cents, bool) or value_cents <= 0
            or not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 5):
        return []
    cfg = config_for(sku)
    if not cfg:
        return []
    token, origin, parcel = cfg
    body = {"from": {"postal_code": origin}, "to": {"postal_code": destination},
            "volumes": [{**parcel, "insurance": value_cents / 100} for _ in range(quantity)],
            "options": {"receipt": False, "own_hand": False},
            "services": "1,2"}
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": "G Tech (gtechinnovationsolutions@gmail.com)"})
    try:
        with urllib.request.urlopen(request, timeout=8) as reply:
            raw = json.load(reply)
        if not isinstance(raw, list):
            return []
        offers = []
        for row in raw:
            if not isinstance(row, dict) or row.get("error"):
                continue
            company = row.get("company") or {}
            if str(company.get("name", "")).casefold() != "correios" or str(row.get("id")) not in {"1", "2"}:
                continue
            try:
                price = Decimal(str(row.get("custom_price") or row.get("price"))) * 100
            except InvalidOperation:
                continue
            days = row.get("custom_delivery_time") or row.get("delivery_time")
            if not price.is_finite() or price != price.to_integral_value() or not 0 < price <= 1000000:
                continue
            if not isinstance(days, int) or isinstance(days, bool) or not 0 < days <= 180:
                continue
            offers.append({"id": str(row["id"]), "name": "PAC" if str(row["id"]) == "1" else "SEDEX",
                           "cents": int(price), "days": days})
        return sorted(offers, key=lambda o: o["cents"])
    except (OSError, ValueError, TypeError, AttributeError, InvalidOperation):
        return []


def lookup_cep(cep):
    """Optional public CEP lookup; manual address entry remains available."""
    if not isinstance(cep, str) or not re.fullmatch(r"\d{8}", cep):
        return {}
    request = urllib.request.Request("https://viacep.com.br/ws/" + cep + "/json/",
        headers={"Accept": "application/json", "User-Agent": "G Tech checkout"})
    try:
        with urllib.request.urlopen(request, timeout=3) as reply:
            result = json.loads(reply.read(16384))
        if not isinstance(result, dict) or result.get("erro"):
            return {}
        return {field: result[key].strip()[:limit] for field, key, limit in (
            ("street", "logradouro", 160), ("neighborhood", "bairro", 90),
            ("city", "localidade", 90), ("state", "uf", 2))
            if isinstance(result.get(key), str)}
    except (OSError, ValueError, TypeError):
        return {}
