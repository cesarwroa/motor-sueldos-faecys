import unittest
from unittest.mock import patch

import escalas


class CerealesAcuerdoNoviembre2026Test(unittest.TestCase):
    parametros = {
        "rama": "CEREALES",
        "agrup": "HASTA 25.000 Tn.",
        "categoria": "MAESTRANZA A",
    }
    suma_unica = "Suma No Remunerativa Única - Revisión 2026"

    def test_basicos_por_tonelaje_y_mes(self):
        escalas_publicadas = {
            "HASTA 25.000 Tn.": (1_376_453, 1_428_829, 1_483_038),
            "DESDE 25.001 A 75.000 Tn.": (1_391_888, 1_444_804, 1_499_572),
            "MAS DE 75.000 Tn.": (1_411_692, 1_465_301, 1_520_787),
        }
        for agrup, basicos in escalas_publicadas.items():
            for mes, basico, cuota in zip(("2026-11", "2026-12", "2027-01"), basicos, (40_000, 40_000, 0)):
                with self.subTest(agrup=agrup, mes=mes):
                    fila = escalas.get_payload("CEREALES", mes, agrup, "MAESTRANZA A")
                    self.assertEqual((fila["basico"], fila["suma_fija"], fila["extraordinaria"]), (basico, 120_000, cuota))

    def test_cuota_exenta_de_aportes_contribuciones_adicionales_y_sac(self):
        parametros = dict(self.parametros, mes="2026-12", anios_antig=5, osecac=True, afiliado=True, sind_pct=2)
        real = escalas.calcular_payload(**parametros)
        obtener_payload = escalas.get_payload

        def sin_cuota(*args, **kwargs):
            return dict(obtener_payload(*args, **kwargs), extraordinaria=0)

        with patch.object(escalas, "get_payload", side_effect=sin_cuota):
            referencia = escalas.calcular_payload(**parametros)

        cuotas = [item["n"] for item in real["items"] if item["concepto"] == self.suma_unica]
        self.assertEqual(cuotas, [40_000])
        def otros_conceptos(recibo):
            return [item for item in recibo["items"] if item["concepto"] not in (self.suma_unica, "Redondeo")]

        self.assertEqual(otros_conceptos(real), otros_conceptos(referencia))
        self.assertEqual(real["contribuciones_empleador"]["items"], referencia["contribuciones_empleador"]["items"])
        self.assertEqual(real["recibo_sac"], referencia["recibo_sac"])

    def test_prorrateo_por_jornada_asistencia_y_menor_de_seis_horas(self):
        parcial = escalas.calcular_payload(**self.parametros, mes="2026-11", jornada=24, dias_liquidar=15, aus_inj=3)
        self.assertEqual(parcial["extraordinaria"], 8_000)
        menor = escalas.calcular_payload(
            **dict(self.parametros, categoria="6 HS - MENOR - - 16 AÑOS"), mes="2026-11", jornada=36
        )
        self.assertEqual((menor["basico"], menor["suma_fija"], menor["extraordinaria"]), (1_294_735, 90_000, 30_000))

    def test_caja_y_kilometraje_segun_la_planilla(self):
        calculo = escalas.calcular_payload(
            **dict(self.parametros, agrup="DESDE 25.001 A 75.000 Tn."), mes="2027-01",
            manejo_caja=True, cajero_tipo="B", km_tipo="CHOFER", km_menos100=100, km_mas100=20,
        )
        items = calculo["items"]
        self.assertEqual([item["r"] for item in items if item["concepto"].startswith("Adicional por KM")], [16_318, 3_972.80])
        self.assertEqual([item["n"] for item in items if item["concepto"].startswith("Manejo de Caja")], [65_055.35])

    def test_liquidacion_final_prorratea_por_los_dias_cumplidos(self):
        calculo = escalas.calcular_final_payload(
            **self.parametros, fecha_ingreso="2024-01-01", fecha_egreso="2026-12-15",
            tipo="RENUNCIA", jornada=24, mejor_rem=750_000, mejor_nr=60_000, aus_inj=3,
        )
        self.assertEqual([item["n"] for item in calculo["items"] if item["concepto"] == self.suma_unica], [8_000])
