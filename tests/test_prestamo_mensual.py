from decimal import Decimal
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import main


class PrestamoMensualTest(unittest.TestCase):
    params = {
        "rama": "CEREALES", "agrup": "HASTA 25.000 Tn.",
        "categoria": "MAESTRANZA A", "mes": "2026-12",
        "embargo": 10000, "adelanto_sueldo": 12000, "sac_prop_mes": "true",
    }

    def setUp(self):
        session = patch.object(main, "_require_calculator_session", return_value={})
        session.start()
        self.addCleanup(session.stop)
        self.client = TestClient(main.app)

    def calcular(self, **extra):
        return self.client.get("/calcular", params={**self.params, **extra})

    def test_cuota_solo_cambia_descuentos_y_neto(self):
        base = self.calcular().json()
        self.assertTrue(base["ok"])
        for origen in ("banco", "empresa"):
            with self.subTest(origen=origen):
                res = self.calcular(prestamo_origen=origen, prestamo_cuota_centavos=253456,
                                    prestamo_corresponde=True)
                self.assertEqual(res.status_code, 200, res.text)
                cuota = res.json()
                row = cuota["items"][-1]
                self.assertEqual(row["concepto"], f"Cuota de préstamo ({origen.capitalize()})")
                self.assertEqual((row["r"], row["n"], row["d"]), (0, 0, 2534.56))
                self.assertEqual(cuota["items"][:-1], base["items"])
                for key in ("recibo_sac", "contribuciones_empleador", "conciliacion_vacaciones"):
                    self.assertEqual(cuota[key], base[key])
                for key in ("rem", "nr", "costo_laboral_total"):
                    self.assertEqual(cuota["totales"][key], base["totales"][key])
                for key, delta in (("ded", "2534.56"), ("neto", "-2534.56")):
                    self.assertEqual(Decimal(str(cuota["totales"][key])) - Decimal(str(base["totales"][key])),
                                     Decimal(delta))

    def test_sin_cuota_es_idem(self):
        self.assertEqual(self.calcular().json(), self.calcular(prestamo_origen="banco").json())

    def test_no_aplica_sin_confirmacion_o_datos_validos(self):
        valid = dict(prestamo_origen="banco", prestamo_cuota_centavos=100, prestamo_corresponde=True)
        for invalid in (dict(prestamo_corresponde=False), dict(prestamo_origen="otro"),
                        dict(prestamo_cuota_centavos=-1), dict(prestamo_cuota_centavos=99_999_999_999)):
            with self.subTest(invalid=invalid):
                res = self.calcular(**{**valid, **invalid})
                self.assertEqual(res.status_code, 422, res.text)
                self.assertEqual(res.json()["detail"]["code"], "prestamo")

    def test_la_norma_monetaria_no_acepta_centavos_fraccionarios(self):
        res = self.calcular(prestamo_origen="empresa", prestamo_cuota_centavos="1.5", prestamo_corresponde=True)
        self.assertEqual(res.status_code, 422)
