import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import main
from escalas import calcular_payload
class ProfessionalBasic(unittest.TestCase):
    params=dict(rama="GENERAL",agrup="GENERAL",categoria="MAESTRANZA A",mes="2026-12",jornada=48,anios_antig=5)
    def concept(self,result,name):
        return next(row["r"] for row in result["items"] if row["concepto"].casefold().startswith(name.casefold()))
    def test_above_scale_and_derivatives(self):
        orig=calcular_payload(**self.params)
        new=calcular_payload(**self.params,basico_cct_superior=2500000)
        self.assertGreater(new["totales"]["rem"],orig["totales"]["rem"])
        self.assertEqual(self.concept(new,"Básico"),2500000)
        self.assertEqual(self.concept(new,"Antigüedad"),125000)
        self.assertEqual(self.concept(new,"Presentismo"),218750)
        self.assertAlmostEqual(new["totales"]["neto"],new["totales"]["rem"]+new["totales"]["nr"]-new["totales"]["ded"],places=2)
    def test_conventional_floor_default(self):
        orig=calcular_payload(**self.params)
        self.assertEqual(orig,calcular_payload(**self.params,basico_cct_superior=1))
        self.assertEqual(orig,calcular_payload(**self.params,basico_cct_superior=0))
    def test_partial(self):
        x=calcular_payload(**{**self.params,"jornada":24},basico_cct_superior=2500000)
        self.assertEqual(self.concept(x,"Básico"),1250000)
    def test_http_route(self):
        with patch.object(main,"_require_calculator_session",return_value={}):
            response=TestClient(main.app).get("/calcular",params={**self.params,"basico_cct_superior":2500000})
            self.assertEqual(response.status_code,200)
            self.assertEqual(self.concept(response.json(),"Básico"),2500000)
if __name__=="__main__": unittest.main()
