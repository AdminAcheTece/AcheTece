import unittest
from datetime import datetime, timedelta
from gratuidade_lembretes import eventos_gratuidade

class TestLembretes(unittest.TestCase):
    fim = datetime(2027,3,16,23,27)
    def keys(self, agora, ativa=False, status='pendente', inicio=None, fim_pago=None):
        return [x[0] for x in eventos_gratuidade(agora,self.fim,ativa,status,inicio,fim_pago)]
    def test_sete_dias(self):
        self.assertEqual(self.keys(self.fim-timedelta(days=7)),['7d'])
    def test_um_dia(self):
        self.assertEqual(self.keys(self.fim-timedelta(days=1)),['1d'])
    def test_antes_horario(self):
        self.assertEqual(self.keys(self.fim-timedelta(seconds=1)),[])
    def test_no_vencimento(self):
        self.assertEqual(self.keys(self.fim),['expirada'])
    def test_pago(self):
        self.assertEqual(self.keys(self.fim,True,'ativo',self.fim,self.fim+timedelta(days=30)),[])
    def test_pago_programado(self):
        self.assertEqual(self.keys(self.fim-timedelta(days=7),False,'ativo',self.fim,self.fim+timedelta(days=365)),[])
    def test_pendente_nao_cobre(self):
        self.assertEqual(self.keys(self.fim,False,'pendente',self.fim,self.fim+timedelta(days=30)),['expirada'])
    def test_fuso_brasilia(self):
        self.assertEqual(self.keys(datetime(2027,3,10,1)),['7d'])

if __name__ == '__main__':
    unittest.main()
