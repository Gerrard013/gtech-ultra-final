import unittest
from flask import Flask
from experience import experience, calculate_cart, PRODUCTS

class ExperienceTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__, template_folder="../templates", static_folder="../static", root_path=__import__("os").path.dirname(__file__))
        app.config.update(TESTING=True, SECRET_KEY="isolated-test-key")
        app.register_blueprint(experience)
        self.client = app.test_client()

    def test_prices(self):
        self.assertEqual([v[1] for v in PRODUCTS.values()], [2490,2990,4490,5490,4990,8990,6990,8000])
        self.assertEqual(calculate_cart({"rena":["2"],"nfc":["1"]})[1],12980)

    def test_reject_bad_quantity(self):
        for raw in [{"rena":["-1"]},{"rena":["9"]},{"rena":["1","2"]},{"unknown":["1"]},{"rena":["1.5"]},{"rena":["8"],"boneco":["8"],"nfc":["8"]}]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                calculate_cart(raw)

    def test_catalog_and_cart(self):
        response=self.client.get("/catalogo")
        self.assertEqual(response.status_code,200)
        self.assertIn(b"R$ 89,90",response.data)
        self.assertIn("noindex",response.headers["X-Robots-Tag"])
        with self.client.session_transaction() as session:
            token=session["experience_csrf"]
        response=self.client.post("/loja",data={"csrf":token,"rena":"2","cep":"66000-000"})
        self.assertEqual(response.status_code,200)
        self.assertIn(b"R$ 49,80",response.data)
        self.assertIn(b"Frete: a confirmar",response.data)
        self.assertIn(b"wa.me/5591986152222",response.data)
        self.assertNotIn(b"mercadopago.com",response.data)
        self.assertEqual(self.client.post("/loja",data={"csrf":token,"rena":"1","price":"1"}).status_code,400)
        self.assertEqual(self.client.post("/loja",data={"csrf":token,"rena":"1","cep":"bad"}).status_code,422)
        self.assertEqual(self.client.post("/loja",data={"csrf":"wrong","rena":"1"}).status_code,400)
        self.assertEqual(self.client.get("/loja?produto=unknown").status_code,404)

if __name__ == "__main__":
    unittest.main()
