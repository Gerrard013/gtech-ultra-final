import json
import unittest
from unittest.mock import MagicMock, patch

from shipping_3d import lookup_cep


class TestCheckoutCep(unittest.TestCase):
    @patch("shipping_3d.urllib.request.urlopen")
    def test_prefills_only_public_address_fields(self, urlopen):
        response = MagicMock()
        response.read.return_value = json.dumps({
            "logradouro": "Rua de Teste", "bairro": "Bairro Teste",
            "localidade": "Belém", "uf": "PA", "cep": "66000-000"
        }).encode()
        urlopen.return_value.__enter__.return_value = response
        self.assertEqual(lookup_cep("66000000"), {
            "street": "Rua de Teste", "neighborhood": "Bairro Teste",
            "city": "Belém", "state": "PA"
        })
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 3)

    @patch("shipping_3d.urllib.request.urlopen")
    def test_invalid_cep_does_not_call_provider(self, urlopen):
        self.assertEqual(lookup_cep("invalid"), {})
        urlopen.assert_not_called()

    @patch("shipping_3d.urllib.request.urlopen", side_effect=TimeoutError)
    def test_provider_failure_allows_manual_entry(self, _):
        self.assertEqual(lookup_cep("66000000"), {})

    @patch("shipping_3d.urllib.request.urlopen")
    def test_missing_cep_allows_manual_entry(self, urlopen):
        response = MagicMock()
        response.read.return_value = b'{"erro":true}'
        urlopen.return_value.__enter__.return_value = response
        self.assertEqual(lookup_cep("66000000"), {})


if __name__ == "__main__":
    unittest.main()
