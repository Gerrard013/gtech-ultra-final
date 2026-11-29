"""Contract tests for verified multi-parcel quotes; no provider or payment calls."""
import io
import json
import unittest
from unittest.mock import patch
from shipping_3d import quote_correios, config_for

class ShippingQuoteTests(unittest.TestCase):
    def test_provider_receives_all_parcels_and_returned_total_is_unchanged(self):
        parcel = {'height':12, 'width':14, 'length':16, 'weight':0.3}
        response = [{'id':1,'company':{'name':'Correios'},'price':'27.00','custom_price':'25.50','delivery_time':8,'custom_delivery_time':7}]
        with patch('shipping_3d.config_for', return_value=('unit-test-token','66033570',parcel)), patch('shipping_3d.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(response).encode())) as call:
            quotes = quote_correios('rena_3d','01001000',2490,3)
        body = json.loads(call.call_args.args[0].data)
        self.assertEqual(body['volumes'], [{**parcel,'insurance':24.9}]*3)
        self.assertEqual(body['services'], '1,2')
        self.assertEqual(quotes, [{'id':'1','name':'PAC','cents':2550,'days':7}])

    def test_invalid_quantity_never_contacts_provider(self):
        with patch('shipping_3d.urllib.request.urlopen') as call:
            for value in [0,6,True,'2',2.5]:
                self.assertEqual(quote_correios('rena_3d','01001000',2490,value), [])
            call.assert_not_called()

    def test_provider_timeout_and_invalid_quotes_fail_closed(self):
        with patch('shipping_3d.config_for', return_value=('test','66033570',{'height':12,'width':14,'length':16,'weight':0.3})), patch('shipping_3d.urllib.request.urlopen', side_effect=TimeoutError):
            self.assertEqual(quote_correios('rena_3d','01001000',2490), [])
        with patch.dict('os.environ', {'GTECH_MELHOR_ENVIO_TOKEN':'','GTECH_3D_PARCELS_JSON':'{}','GTECH_3D_SMALL_PARCEL_SKUS':''}):
            self.assertIsNone(config_for('rena_3d'))
