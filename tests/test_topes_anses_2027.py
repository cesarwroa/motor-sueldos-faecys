import unittest, json, pathlib, sys
from decimal import Decimal, ROUND_HALF_UP
from escalas import calcular_payload, calcular_final_payload, calcular_vacaciones_payload, _TOPES_ANSES
from fastapi.testclient import TestClient
from main import app
def rnd(x): return float(Decimal(str(x)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
def item(r,n): return next(x for x in r['items'] if x['concepto'].startswith(n))
def contrib(r,n): return next(x for x in r['contribuciones_empleador']['items'] if x['concepto'].startswith(n))
BASE=dict(rama='GENERAL',agrup='GENERAL',categoria='VENDEDOR B',jornada=48)
class TopesTests(unittest.TestCase):
    def test_all_periods(self):
        for mes,cap in _TOPES_ANSES.items():
            for b in [0, 5100000, 6000000]:
                with self.subTest(mes=mes,b=b):
                    r=calcular_payload(**BASE,mes=mes,basico_cct_superior=b)
                    self.assertTrue(r['ok'])
                    jub=item(r,'Jubilación 11%')
                    self.assertEqual(jub['base'],min(r['totales']['rem'],cap))
                    self.assertAlmostEqual(jub['d'],rnd(Decimal(str(jub['base']))*Decimal('.11')),places=2)
                    self.assertEqual(item(r,'Obra Social 3%')['base'],min(r['base_os_patronal'],cap))
                    if mes>='2026-05':
                        self.assertEqual(contrib(r,'SIPA empleador')['base'],r['totales']['rem'])
                        self.assertEqual(contrib(r,'Obra Social empleador')['base'],r['base_os_patronal'])
    def test_dec_jan(self):
        for mes,expected in [('2026-12',546390.23),('2027-01',554695.37)]:
            r=calcular_payload(**BASE,mes=mes,basico_cct_superior=6000000)
            self.assertEqual(item(r,'Jubilación 11%')['d'],expected)
    def test_sac(self):
        r=calcular_payload(**BASE,mes='2026-12',basico_cct_superior=6000000,sac_base_rem=6000000,sac_base_nr=0)
        rr=r['recibo_sac'];self.assertEqual(item(rr,'Jubilación 11%')['base'],2483591.98)
        self.assertEqual(item(rr,'Obra Social 3%')['base'],2483591.98)
        self.assertEqual(contrib(rr,'Obra Social empleador')['base'],3000000)
        self.assertEqual(contrib(rr,'SIPA empleador')['base'],3000000)
    def test_sac_prop(self):
        r=calcular_payload(**BASE,mes='2026-12',basico_cct_superior=6000000,sac_base_rem=8000000,sac_base_nr=0,sac_factor=.5)
        self.assertEqual(item(r['recibo_sac'],'Jubilación 11%')['base'],1241795.99)
    def test_alta_partial(self):
        r=calcular_payload(**BASE,mes='2027-01',fecha_alta='2027-01-16',basico_cct_superior=6000000)
        self.assertEqual(item(r,'Jubilación 11%')['base'],2521342.58)
    def test_partial_os(self):
        r=calcular_payload(**dict(BASE,jornada=24),mes='2027-01',basico_cct_superior=6000000)
        self.assertEqual(item(r,'Obra Social 3%')['base'], min(r['base_os_patronal'],5042685.15))
        self.assertEqual(contrib(r,'Obra Social empleador')['base'],r['base_os_patronal'])
    def test_manual(self):
        r=calcular_payload(**BASE,mes='2027-01',tope_aportes_mensual=600000)
        self.assertEqual(item(r,'Jubilación 11%')['base'],600000)
    def test_vacaciones(self):
        r=calcular_vacaciones_payload(**BASE,mes='2027-01',dias=15,base_rem=6000000)
        self.assertEqual(item(r,'Jubilación 11%')['base'],2521342.58)
        self.assertEqual(contrib(r,'Obra Social empleador')['base'],3600000)
    def test_final(self):
        r=calcular_final_payload(**BASE,fecha_ingreso='2020-01-01',fecha_egreso='2027-01-15',tipo='RENUNCIA',mejor_rem=6000000,sac_devengado_rem=3000000,sac_devengado_nr=0)
        self.assertTrue(r['ok'])
        expected=rnd(Decimal('5042685.15')/2)+rnd(Decimal('5042685.15')*15/360)
        self.assertAlmostEqual(item(r,'Jubilación 11%')['base'],expected,places=2)
        self.assertGreater(contrib(r,'SIPA empleador')['base'],expected)
    def test_catalog(self):
        t=TestClient(app)
        body=t.get('/catalogos_oficiales.json')
        self.assertEqual(body.status_code,200)
        rows=body.json()['topes_previsionales']
        self.assertEqual({v['periodo'][:4]+'-'+v['periodo'][4:]:v['maximo'] for v in rows},_TOPES_ANSES)
        self.assertEqual(rows[-1]['minimo'],155161.76)
        self.assertEqual(t.get('/empresas').status_code,200)
        self.assertIn('5042685.15',t.get('/empresas').text)
if __name__=='__main__':unittest.main()
