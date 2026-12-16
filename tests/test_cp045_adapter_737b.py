import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal

from cp045_trial_737a import BR, DAY, Bloqueio
from cp045_adapter_737b import Ambiente, Historico, Oferta, Politica, Reserva, preparar, avaliar, prazo, fim_civil


class Adapter(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2026,12,15,17,2,51,tzinfo=BR)
        self.now=self.t+timedelta(seconds=1)
        self.p=Politica('achetece-assinaturas-hml','achetece_release_v1_test',1,2,3,frozenset({10,20}),frozenset({30}))
        self.a=Ambiente('simulacao',self.p.servico,self.p.banco,
            {'id':1,'site_id':'MLB','user_type':'test_user'},
            {'id':2,'site_id':'MLB','user_type':'test_user'},
            {'id':3,'owner_id':1,'dedicada_hml':True},'fixture-local')
        self.o=Oferta(4,'v1',6,3700,10,self.t-DAY,None,True)
        self.r=Reserva(4,'v1',5,'00000000000100',2,6,3700,10,'ref','aceite',self.t,self.t+timedelta(minutes=30))
        self.h=Historico(5,self.r.cnpj,2,4,'ref',self.t-DAY,self.t+DAY,True,0,0,0,0,'fixture-local')

    def prep(self,**kw):
        return preparar(*(kw.get(k,getattr(self,k)) for k in ('p','a','o','r','h','now')))

    def response(self,**kw):
        payload,minimo=self.prep(**kw)
        s=deepcopy(payload)
        s.update(id='sub-fixture',preapproval_plan_id=None,live_mode=False,collector_id=1,payer_id=2,application_id=3,
            date_created=self.t.isoformat(),next_payment_date=(self.t+payload['auto_recurring']['free_trial']['frequency']*DAY).isoformat(),
            summarized=dict(charged_quantity=0,charged_amount=0,pending_charge_quantity=0,pending_charge_amount=0))
        return s,{'consultada_para':'sub-fixture','paging':{'total':0},'results':[]}

    def eval(self,s,f,**kw):
        return avaliar(*(kw.get(k,getattr(self,k)) for k in ('p','a','o','r','h','now')),s,f)

    def test_piloto(self):
        b,m=self.prep();self.assertEqual(b['auto_recurring']['free_trial']['frequency'],183)
        self.assertEqual(m.astimezone(BR),datetime(2027,6,15,17,32,51,tzinfo=BR))

    def test_preco_dinamico(self):
        o=replace(self.o,centavos=4799);r=replace(self.r,centavos_aceitos=4799)
        b,_=self.prep(o=o,r=r);self.assertEqual(b['auto_recurring']['transaction_amount'],Decimal('47.99'))
        self.assertFalse(self.eval(*self.response(o=o,r=r),o=o,r=r)['checkout_liberado'])

    def test_meses_dinamicos(self):
        for n in (1,3,6,12,23):
            with self.subTest(n=n):
                o=replace(self.o,meses=n);r=replace(self.r,meses_aceitos=n)
                b,m=self.prep(o=o,r=r);days=b['auto_recurring']['free_trial']['frequency']
                self.assertGreaterEqual(self.t+days*DAY,m)
                self.assertLess(self.t+(days-1)*DAY,m)

    def test_limites(self):
        for k,v in [('meses',0),('meses',61),('centavos',0),('centavos',10000000),('limite',0),('limite',10001),('centavos',True)]:
            with self.subTest(k=k,v=v),self.assertRaises(Bloqueio):self.prep(o=replace(self.o,**{k:v}))
        with self.assertRaises(Bloqueio):self.prep(o=replace(self.o,meses=60),r=replace(self.r,meses_aceitos=60))

    def test_ambiente(self):
        for k,v in [('modo','production'),('origem','http'),('servico','AcheTece'),('banco','achetece_db')]:
            with self.subTest(k=k),self.assertRaises(Bloqueio):self.prep(a=replace(self.a,**{k:v}))
        with self.assertRaises(Bloqueio):self.prep(p=replace(self.p,banco='achetece_db'),a=replace(self.a,banco='achetece_db'))

    def test_contas(self):
        for lado in ('vendedor','comprador'):
            for k,v in [('id',99),('id',True),('site_id','MLA'),('user_type','normal')]:
                d=dict(getattr(self.a,lado));d[k]=v
                with self.subTest(lado=lado,k=k),self.assertRaises(Bloqueio):self.prep(a=replace(self.a,**{lado:d}))

    def test_segregacao(self):
        for p in (replace(self.p,contas_producao=frozenset()),replace(self.p,contas_producao=frozenset({1})),replace(self.p,apps_producao=frozenset({3})),replace(self.p,comprador=1)):
            with self.subTest(p=p),self.assertRaises(Bloqueio):self.prep(p=p)

    def test_aplicativo(self):
        for k,v in [('id',4),('owner_id',2),('dedicada_hml',False)]:
            d=dict(self.a.aplicativo);d[k]=v
            with self.subTest(k=k),self.assertRaises(Bloqueio):self.prep(a=replace(self.a,aplicativo=d))

    def test_termos_aceitos(self):
        for k,v in [('versao','v2'),('meses',3),('centavos',4700),('campanha',6),('limite',9),('ativa',False),('fim',self.now)]:
            with self.subTest(k=k),self.assertRaises(Bloqueio):self.prep(o=replace(self.o,**{k:v}))

    def test_reserva(self):
        for k,v in [('cnpj','invalido'),('pagador',3),('vaga',11),('referencia',''),('aceite',''),('expira',self.now),('expira',self.t+timedelta(minutes=31))]:
            with self.subTest(k=k),self.assertRaises(Bloqueio):self.prep(r=replace(self.r,**{k:v}))

    def test_historico(self):
        for k,v in [('completo',False),('origem','http'),('empresa',8),('cnpj','11111111111111'),('pagador',3),('campanha',6),('referencia','outra'),('valido_ate',self.now),('verificado',self.now+DAY),('pagamentos',1),('beneficios',1),('conflitos',1),('assinaturas_anteriores',1),('pagamentos',False)]:
            with self.subTest(k=k,v=v),self.assertRaises(Bloqueio):self.prep(h=replace(self.h,**{k:v}))

    def test_fim_mes(self):
        a=datetime(2027,8,30,23,45,tzinfo=BR);r=replace(self.r,emitida=a,expira=a+timedelta(minutes=30))
        m,d=prazo(r,6);self.assertGreater(m,fim_civil(r.expira,6));self.assertGreaterEqual(a+d*DAY,m)

    def test_resposta_positiva_sem_liberar(self):
        s,f=self.response();s['init_point']='https://example.invalid/nao-usar'
        result=self.eval(s,f);self.assertTrue(result['simulacao_compativel']);self.assertFalse(result['checkout_liberado']);self.assertFalse(result['garantia_pre_autorizacao']);self.assertNotIn('init_point',result)

    def test_resposta_identidade(self):
        for k,v in [('id',''),('status','authorized'),('preapproval_plan_id','p'),('live_mode',True),('live_mode',None),('external_reference','outra'),('collector_id',8),('application_id',8),('payer_id',8)]:
            s,f=self.response();s[k]=v
            with self.subTest(k=k,v=v),self.assertRaises(Bloqueio):self.eval(s,f)
        s,f=self.response();del s['live_mode']
        with self.assertRaises(Bloqueio):self.eval(s,f)

    def test_resposta_recorrencia(self):
        for k,v in [('frequency',True),('frequency_type','days'),('currency_id','USD'),('transaction_amount',38),('free_trial',{'frequency':180,'frequency_type':'days'})]:
            s,f=self.response();s['auto_recurring'][k]=v
            with self.subTest(k=k),self.assertRaises(Bloqueio):self.eval(s,f)

    def test_resposta_calendario(self):
        _,m=self.prep()
        for k,v in [('next_payment_date',(m-timedelta(microseconds=1)).isoformat()),('next_payment_date',None),('date_created',(self.now+DAY).isoformat()),('next_payment_date',(m+10*DAY).isoformat())]:
            s,f=self.response();s[k]=v
            with self.subTest(k=k,v=v),self.assertRaises(Bloqueio):self.eval(s,f)

    def test_resposta_zero(self):
        for f in ({},{'consultada_para':'outra','paging':{'total':0},'results':[]},{'consultada_para':'sub-fixture','paging':{'total':1},'results':[]},{'consultada_para':'sub-fixture','paging':{'total':0},'results':[{}]}):
            s,_=self.response()
            with self.subTest(f=f),self.assertRaises(Bloqueio):self.eval(s,f)
        s,f=self.response();s['summarized']['charged_amount']=37
        with self.assertRaises(Bloqueio):self.eval(s,f)
        s,f=self.response();del s['summarized']['pending_charge_amount']
        with self.assertRaises(Bloqueio):self.eval(s,f)

    def test_revalida_no_momento_da_resposta(self):
        s,f=self.response()
        with self.assertRaises(Bloqueio):self.eval(s,f,h=replace(self.h,valido_ate=self.now))
        with self.assertRaises(Bloqueio):self.eval(s,f,now=self.r.expira)


if __name__=='__main__':unittest.main()
