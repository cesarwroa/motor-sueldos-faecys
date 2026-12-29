import unittest
from unittest.mock import patch
import escalas
import main
from fastapi.testclient import TestClient

class Revision20261229(unittest.TestCase):
    def test_menor_general_escala_y_jornada(self):
        args=('GENERAL','GENERAL','MENORES 16 AÑOS 6 HS.','2026-10')
        for hours, expected, bonus in ((36,1108034,18750),(24,1108034*2/3,12500),(48,1108034,18750)):
            p=escalas.calcular_payload(*args,jornada=hours)
            self.assertTrue(p['ok'])
            self.assertAlmostEqual(p['basico'],expected,places=2)
            self.assertEqual(p['extraordinaria'],bonus)
        p=escalas.calcular_payload(*args,jornada=36,basico_cct_superior=1600000)
        self.assertEqual(p['basico'],1200000)
        p=escalas.calcular_payload(*args,jornada=24,basico_cct_superior=1600000)
        self.assertEqual(p['basico'],800000)

    def test_menores_historicos(self):
        p=escalas.calcular_payload('GENERAL','GENERAL','MENORES 16 AÑOS 6 HS.','2026-07',jornada=36)
        self.assertEqual((p['basico'],p['suma_fija']+p['no_rem'],p['extraordinaria']),(1043429,90000,18750))
        p=escalas.calcular_payload('CEREALES','HASTA 25.000 TN.','6 HS - MENOR - - 16 AÑOS','2026-07',jornada=36)
        self.assertEqual((p['basico'],p['suma_fija']+p['no_rem'],p['extraordinaria']),(1199809,90000,18750))

    def test_call_abril_junio_sin_bono(self):
        for m,b in (('2026-04',1092951),('2026-05',1110495),('2026-06',1128038)):
            p=escalas.calcular_payload('CALL CENTER','CALL CENTER','CATEGORIA 1:  MANTENIMIENTO 48HS',m)
            self.assertEqual((p['basico'],p['no_rem'],p['suma_fija'],p['extraordinaria']),(b,100000,20000,0))

    def test_cereales_octubre(self):
        for a,b in (('HASTA 25.000 TN.',1325848),('DESDE 25.001 A 75.000 TN.',1340761),('MAS DE 75.000 TN.',1359896)):
            p=escalas.calcular_payload('CEREALES',a,'MAESTRANZA A','2026-10')
            self.assertEqual((p['basico'],p['suma_fija'],p['extraordinaria']),(b,120000,0))

    def test_prorrateo_bono_mensual_final_y_art(self):
        cases=(
          ('GENERAL','GENERAL','MAESTRANZA A','2026-10',10000),
          ('AGUA POTABLE','MAESTRANZA','MAESTRANZA C','2026-10',10000),
          ('FÚNEBRES','—','MAESTRANZA – PEÓN (A)','2026-10',10000),
          ('CALL CENTER','CALL CENTER','CATEGORIA 1:  MANTENIMIENTO 48HS','2026-10',10000),
          ('CEREALES','HASTA 25.000 TN.','MAESTRANZA A','2026-11',16000),
          ('TURISMO','ADMINISTRATIVO','A1 - SUPERVISOR','2026-11',10000),
        )
        for r,a,c,m,expected in cases:
            with self.subTest(rama=r):
                p=escalas.calcular_payload(r,a,c,m,dias_liquidar=15,aus_inj=3)
                self.assertEqual(p['extraordinaria'],expected)
                orig=escalas.get_payload
                with patch.object(escalas,'get_payload',side_effect=lambda *a,**kw:dict(orig(*a,**kw),extraordinaria=0)):
                    q=escalas.calcular_payload(r,a,c,m,dias_liquidar=15,aus_inj=3)
                art=lambda x:next(i for i in x['contribuciones_empleador']['items'] if i['concepto'].startswith('ART variable'))
                self.assertEqual(art(p),art(q))
                f=escalas.calcular_final_payload(rama=r,agrup=a,categoria=c,fecha_ingreso='2024-01-01',fecha_egreso=m+'-15',tipo='RENUNCIA',mejor_rem=1400000,mejor_nr=120000,aus_inj=3)
                self.assertEqual(sum(i['n'] for i in f['items'] if escalas._es_suma_unica(i['concepto'])),expected)

    def test_http_protected_entrypoint(self):
        params=dict(rama='GENERAL',agrup='GENERAL',categoria='MENORES 16 AÑOS 6 HS.',mes='2026-10',jornada=36)
        with patch.object(main,'_require_calculator_session',return_value={}):
            response=TestClient(main.app).get('/calcular',params=params)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['basico'],1108034)

if __name__=='__main__':
    unittest.main()
