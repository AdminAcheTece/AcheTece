import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from cp045_trial_737a import (Bloqueio, calcular, corpo_simulado, avaliar_simulacao, seis_meses, BR, DAY)


class Trial(unittest.TestCase):
    def setUp(self):
        self.a = datetime(2026,12,15,17,2,51,tzinfo=BR)
        self.p = calcular(self.a,self.a+timedelta(minutes=30))
        self.r = corpo_simulado(self.p,'ref')
        self.r.update(preapproval_plan_id=None,live_mode=False,collector_id=1,
            application_id=2,payer_id=3,date_created=self.a.isoformat(),
            next_payment_date=(self.p.emitida+self.p.dias*DAY).isoformat(),
            summarized=dict(charged_quantity=0,charged_amount=0,pending_charge_quantity=0,pending_charge_amount=0))
        self.f = {'paging':{'total':0},'results':[]}
        self.kw = dict(agora=self.a+timedelta(seconds=1),referencia='ref',vendedor=1,
                       aplicativo=2,comprador=3,elegivel=True,ambiente_comprovado=True)

    def test_caso_render(self):
        self.assertEqual(self.p.dias,183)
        self.assertEqual(self.p.minimo.astimezone(BR),datetime(2027,6,15,17,32,51,tzinfo=BR))

    def test_calendario_400_anos(self):
        d=datetime(2000,1,1,12,tzinfo=timezone.utc)
        fim=datetime(2400,1,1,12,tzinfo=timezone.utc)
        n=0
        while d<fim:
            p=calcular(d,d+timedelta(minutes=30))
            self.assertGreaterEqual(p.emitida+p.dias*DAY,p.minimo)
            self.assertLess(p.emitida+(p.dias-1)*DAY,p.minimo)
            self.assertGreaterEqual(p.minimo,seis_meses(p.expira))
            d+=DAY; n+=1
        self.assertEqual(n,146097)

    def test_meia_noite_fim_mes(self):
        a=datetime(2027,8,30,23,45,tzinfo=BR)
        p=calcular(a,a+timedelta(minutes=30))
        self.assertGreater(p.minimo,seis_meses(p.expira))
        self.assertGreaterEqual(p.minimo,seis_meses(a))

    def test_bissexto(self):
        self.assertEqual(seis_meses(datetime(2027,8,31,12,tzinfo=BR)).astimezone(BR).day,29)

    def test_janela_invalida(self):
        for b in (self.a,self.a-timedelta(seconds=1),self.a+timedelta(minutes=31),self.a.replace(tzinfo=None)):
            with self.subTest(b=b),self.assertRaises(Bloqueio): calcular(self.a,b)

    def test_payload_sem_plano_ou_cartao(self):
        self.assertEqual(self.r['auto_recurring']['free_trial'],{'frequency':183,'frequency_type':'days'})
        self.assertEqual(set(corpo_simulado(self.p,'ref')),{'status','external_reference','auto_recurring'})

    def test_compativel_nunca_libera(self):
        self.assertEqual(avaliar_simulacao(self.p,self.r,self.f,**self.kw)['checkout_liberado'],False)

    def test_respostas_bloqueadas(self):
        casos=[('status','authorized'),('preapproval_plan_id','plano'),('live_mode',True),
               ('live_mode',None),('external_reference','outra'),('collector_id',99),
               ('application_id',99),('payer_id',True),('date_created','2026-12-15'),
               ('next_payment_date',(self.p.minimo-timedelta(seconds=1)).isoformat()),
               ('next_payment_date',None),('summarized',{}),('summarized',{'charged_amount':37})]
        for k,v in casos:
            r=deepcopy(self.r);r[k]=v
            with self.subTest(k=k,v=v),self.assertRaises(Bloqueio): avaliar_simulacao(self.p,r,self.f,**self.kw)

    def test_termos_bloqueados(self):
        for k,v in [('frequency',True),('currency_id','USD'),('transaction_amount',38),
                    ('free_trial',{'frequency':180,'frequency_type':'days'}),
                    ('free_trial',{'frequency':183,'frequency_type':'months'})]:
            r=deepcopy(self.r);r['auto_recurring'][k]=v
            with self.subTest(k=k),self.assertRaises(Bloqueio): avaliar_simulacao(self.p,r,self.f,**self.kw)

    def test_faturas_e_contexto(self):
        for f in ({},{'paging':{'total':1},'results':[]},{'paging':{'total':0},'results':[{}]}):
            with self.subTest(f=f),self.assertRaises(Bloqueio): avaliar_simulacao(self.p,self.r,f,**self.kw)
        for k,v in [('agora',self.p.expira),('elegivel',False),('ambiente_comprovado',False)]:
            with self.subTest(k=k),self.assertRaises(Bloqueio): avaliar_simulacao(self.p,self.r,self.f,**(self.kw|{k:v}))


if __name__=='__main__': unittest.main()
