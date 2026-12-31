import sys, unittest, os
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
import main
BASE=dict(rama='GENERAL',agrup='GENERAL',categoria='VENDEDOR B',mes='2027-01',jornada=48)
class QuotaTest(unittest.TestCase):
 def setUp(self):
  self.used=set()
  def quota(action,token,signature=''):
   if token=='failure': raise OSError("fixture")
   limit=5 if token=='employee' else 10 if token=='firm' else None
   s=self.used; allowed=True
   if action=='consume' and limit is not None:
    current={h for t,h in s if t==token}
    if signature in current:pass
    elif len(current)<limit:s.add((token,signature))
    else:allowed=False
   used=sum(t==token for t,h in s)
   return dict(ok=True,allowed=allowed,unlimited=limit is None,limit=limit,remaining=None if limit is None else max(0,limit-used),period='2026-12',reason='empleado')
  def auth(header):
   tok=header.split(' ')[-1]
   if not tok:raise main.HTTPException(status_code=401,detail='Sesi\u00f3n')
   if tok=='worker':return {"service":"payroll_worker"}
   return {"user":{"id":tok}}
  self.p1=patch.object(main,'_require_calculator_session',side_effect=auth);self.p2=patch.object(main,'_quota_api_request',side_effect=quota);self.p1.start();self.p2.start()
  self.client=TestClient(main.app)
 def tearDown(self):self.p2.stop();self.p1.stop()
 def req(self,tok,extra=0,path='/calcular',**override):
  return self.client.get(path,params=dict(BASE,comisiones_rem=extra,**override),headers={'Authorization':'Bearer '+tok})
 def test_quota_employee(self):
  for i in range(5):
   r=self.req('employee',i*1000);self.assertEqual(r.status_code,200);self.assertEqual(r.headers['X-Quota-Remaining'],str(4-i))
  r=self.req('employee',2000);self.assertEqual(r.status_code,200);self.assertEqual(r.headers['X-Quota-Remaining'],'0')
  r=self.req('employee',6000);self.assertEqual(r.status_code,429);self.assertNotIn('items',r.json());self.assertEqual(r.json()['detail']['code'],'quota')
  self.assertEqual(self.client.get('/consulta-cupo',headers={'Authorization':'Bearer employee'}).json()['remaining'],0)
 def test_firm_and_unlimited(self):
  for i in range(10):self.assertEqual(self.req('firm',i*1000).status_code,200)
  self.assertEqual(self.req('firm',11000).status_code,429)
  for token in ['sindicato','admin','professional','worker']:
   for i in range(12):self.assertEqual(self.req(token,i*1000).status_code,200)
 def test_preview_and_invalid(self):
  for i in range(8):
   r=self.req('employee',i*1000,path='/calcular-base-final');self.assertEqual(r.status_code,200)
   self.assertNotIn('totales',r.json());self.assertNotIn('recibo_sac',r.json())
  self.assertEqual(len(self.used),0)
  r=self.client.get('/calcular',params=dict(BASE,mes='2020-01'),headers={'Authorization':'Bearer employee'});self.assertNotEqual(r.json().get('ok'),True)
  self.assertEqual(len(self.used),0)
  self.assertEqual(self.client.get('/calcular',params=BASE).status_code,401)
 def test_fail_closed(self):
  self.assertEqual(self.req('failure').status_code,503)
if __name__=='__main__':unittest.main(verbosity=2)
