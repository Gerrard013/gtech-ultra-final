"""Real Chromium form navigation, isolated DB and intercepted gateway; no real charge."""
import base64
import logging
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DEST = ROOT / "artifacts" / "site-preview"
DEST.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory(prefix="gtech-checkout-journey-") as tmp:
    os.environ.update(DATABASE_URL="sqlite:///" + str(Path(tmp) / "test.sqlite"),
                      SECRET_KEY="isolated-checkout-journey-not-a-production-secret",
                      RAILWAY_ENVIRONMENT="", CRM_LEAD_SYNC_ENABLED="false", CRM_PAYMENT_SYNC_ENABLED="false", GTECH_NFC_INITIAL_STOCK="5")
    from app import app, db, CheckoutOrder
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    destination = "https://www.mercadopago.com.br/checkout/v1/redirect?pref_id=isolated-test-only"
    server = make_server("127.0.0.1", 0, app, threaded=True)
    origin = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with patch("app._checkout_enabled", return_value=True), \
             patch("app._nfc_checkout_enabled", return_value=True), \
             patch("app._print_sales_enabled", return_value=True), \
             patch("app.config_for", return_value=("test", "66033570", {})), \
             patch("app.quote_correios", side_effect=lambda *args: [{"id":"1","name":"PAC","cents":2300,"days":5}]), \
             patch("app.lookup_cep", return_value={"street":"Rua Teste","neighborhood":"Centro","city":"São Paulo","state":"SP"}), \
             patch("app._create_mercadopago_preference", return_value=destination) as gateway, \
             patch("app._mp_request", side_effect=AssertionError("Remote payment API forbidden in this test")), \
             sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            for label, width, height, sku, cents in [("desktop",1440,900,"foto",1000),("mobile",390,844,"google",15000),("mobile_nfc",390,844,"nfc",7999),("mobile_rena",390,844,"rena_3d",7280),("desktop_kit",1440,900,"kit_misto_3d",12280)]:
                page = browser.new_page(viewport={"width":width,"height":height})
                # CDP pauses each redirect hop. Playwright's route handler only
                # runs for the initial URL, which could let a 303 escape the mock.
                cdp = page.context.new_cdp_session(page)
                gateway_requests = []
                def intercept(event):
                    url = event["request"]["url"]
                    params = {"requestId":event["requestId"]}
                    if url.startswith(origin + "/"):
                        cdp.send("Fetch.continueRequest", params)
                    elif url == destination:
                        gateway_requests.append(event["request"]["method"])
                        cdp.send("Fetch.fulfillRequest", dict(params, responseCode=200,
                            responseHeaders=[{"name":"Content-Type","value":"text/html; charset=utf-8"}],
                            body=base64.b64encode(b"<h1>Isolated gateway reached</h1>").decode()))
                    else:
                        cdp.send("Fetch.failRequest", dict(params, errorReason="BlockedByClient"))
                cdp.on("Fetch.requestPaused", intercept)
                cdp.send("Fetch.enable", {"patterns":[{"urlPattern":"*","requestStage":"Request"}]})
                physical = sku.endswith('_3d')
                page.goto(origin + ('/loja/3d/' if physical else '/comprar/') + sku, wait_until='domcontentloaded')
                if physical:
                    page.get_by_label('CEP de entrega', exact=True).fill('01001000')
                    page.locator('form').first.locator('select[name="quantity"]').select_option('2')
                    page.get_by_role('button', name='Calcular frete', exact=True).click()
                    assert f"R$ {cents/100:.2f}".replace('.', ',') in page.locator('body').inner_text()
                    assert page.locator('input[name="street"]').input_value() == 'Rua Teste'
                else:
                    assert page.locator('.checkout-total strong').inner_text().replace('\u00a0', ' ') == 'R$ ' + f'{cents/100:.2f}'.replace('.', ',')
                assert page.evaluate("document.documentElement.scrollWidth-window.innerWidth") <= 3
                page.screenshot(path=str(DEST / f"{label}_checkout_live_layout.png"),full_page=True)
                page.locator('input[name="nome"]').fill('Cliente de teste isolado')
                page.locator('input[name="whatsapp"]').fill('(91) 98273-6418')
                if physical:
                    page.locator('input[name="number"]').fill('10')
                if sku == 'nfc':
                    for field, value in {'nfc_cep':'66035000','nfc_city':'Belém','nfc_state':'PA','nfc_street':'Rua Teste','nfc_number':'10','nfc_neighborhood':'Centro'}.items():
                        page.locator(f'input[name="{field}"]').fill(value)
                    page.locator('input[name="nfc_local_delivery"]').check()
                page.locator('input[name="consentimento"]').check()
                page.locator('input[name="termos"]').check()
                with page.expect_navigation(url=destination,timeout=10000):
                    page.get_by_role("button",name="Continuar para Mercado Pago" if physical else "Ir ao Mercado Pago").click()
                assert gateway_requests == ["GET"], "303 must navigate to hosted checkout exactly once"
                assert page.locator("h1").inner_text() == "Isolated gateway reached", "CSP blocked hosted checkout navigation"
                with app.app_context():
                    order = CheckoutOrder.query.filter_by(sku=sku).one()
                    assert order.total_cents == cents and order.status == "pending"
                print(f"PASS {label}: correct total, real browser 303 to intercepted Mercado Pago, no real charge")
                page.close()
            assert gateway.call_count == 5
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
