from io import BytesIO
import unittest
from openpyxl import Workbook
from fastapi.testclient import TestClient
from main import app, _employee_import_valid_tax_id

class ImportNominaValidationTest(unittest.TestCase):
    def cuil(self, i):
        base = '99' + f'{i:08d}'
        check = 11 - sum(int(a)*b for a,b in zip(base,[5,4,3,2,7,6,5,4,3,2])) % 11
        return base + str(0 if check == 11 else 9 if check == 10 else check)
    def preview(self, rows):
        w=Workbook(); s=w.active
        s.append(['legajo','apellido_y_nombre','cuil','fecha_ingreso','rama','agrupamiento','categoria','horas_semanales','estado'])
        for i,(cuil,fecha,hs) in enumerate(rows,1):
            s.append([i,f'PRUEBA FICTICIA {i}',cuil,fecha,'GENERAL','GENERAL','MAESTRANZA A',hs,'Activo'])
        b=BytesIO(); w.save(b)
        result=TestClient(app).post('/employees-import-preview',files={'file':('nomina_prueba.xlsx',b.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
        self.assertEqual(result.status_code,200)
        return result.json()
    def test_valid_30_rows(self):
        x=self.preview([(self.cuil(i),'2026-01-01',[24,30,48][i%3]) for i in range(1,31)])
        self.assertTrue(x['ok']); self.assertEqual(x['count'],30); self.assertEqual(x['errors'],[])
    def test_invalid_rows_and_explicit_default(self):
        x=self.preview([(self.cuil(100),'2026-02-31',48),(self.cuil(101),'2026-01-01',0),(self.cuil(102),'2026-01-01',99),(self.cuil(103),'2026-01-01',-4),('20000000000','2026-01-01',48),(self.cuil(104),'2026-01-01',None),(self.cuil(105),'2026-01-01','24,5'),(self.cuil(105),'2026-01-01',24)])
        self.assertFalse(x['ok']); self.assertEqual(x['count'],2); self.assertEqual(len(x['errors']),6); self.assertEqual(len(x['warnings']),1)
        self.assertEqual(sorted(row['profile']['weekly_hours'] for row in x['rows']),[24.5,48.0]); self.assertFalse(_employee_import_valid_tax_id('20000000000'))

if __name__=='__main__': unittest.main()
