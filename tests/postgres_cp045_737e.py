"""Run after 737D and migration 009 in disposable GitHub Actions PostgreSQL."""
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import psycopg
from cp045_adapter_737b import Ambiente, Historico, Oferta, Politica, Reserva, fim_civil
from cp045_individual_737e import registrar_termos_fixture, projetar_fixture
from cp045_trial_737a import Bloqueio, DAY


class Individual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ.get('GITHUB_ACTIONS')=='true'
        assert os.environ.get('CP045_DISPOSABLE')=='737e'
        assert not os.environ.get('RENDER_SERVICE_ID')
        cls.db=psycopg.connect(host='127.0.0.1',port=5432,dbname='achetece_cp045_737c',
                              user='postgres',password='postgres',autocommit=True)
        cls.addClassCleanup(cls.db.close)
        q=cls.db.execute
        assert q("SELECT count(*) FROM public.cp045_schema_migrations WHERE version='009_cp045_individual_hml'").fetchone()[0]==1
        cls.t=q('SELECT clock_timestamp()').fetchone()[0]
        cls.start=cls.t-DAY
        cls.end=cls.t+timedelta(minutes=29)
        cls.cid=q("""INSERT INTO public.campanhas_promocionais
            (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,inicio_em,modalidade)
            VALUES('individual fixture','ativa',2,6,3700,%s,'individual') RETURNING id""",(cls.start,)).fetchone()[0]
        q('INSERT INTO public.campanhas_vagas SELECT %s,i,2 FROM generate_series(1,2) i',(cls.cid,))
        cls.cnpj='22222222000122'
        q('INSERT INTO cp045_fin.elegibilidade VALUES (%s,22,false,false,%s,%s)',(cls.cnpj,cls.start,cls.t+DAY))
        cls.aid=q("""INSERT INTO public.campanhas_adesoes
           (campanha_id,vaga_numero,empresa_id,cnpj,referencia_externa,criado_em,reserva_expira_em)
           VALUES(%s,1,22,%s,'individual-ref',%s,%s) RETURNING id""",(cls.cid,cls.cnpj,cls.t,cls.end)).fetchone()[0]
        cls.p=Politica('achetece-assinaturas-hml','achetece_release_v1_test',11,12,13,frozenset({10}),frozenset({30}))
        cls.a=Ambiente('simulacao',cls.p.servico,cls.p.banco,
            {'id':11,'site_id':'MLB','user_type':'test_user'},{'id':12,'site_id':'MLB','user_type':'test_user'},
            {'id':13,'owner_id':11,'dedicada_hml':True},'fixture-local')
        cls.o=Oferta(cls.cid,'v1',6,3700,2,cls.start,None,True)
        cls.r=Reserva(cls.cid,'v1',22,cls.cnpj,12,6,3700,1,'individual-ref','aceite-v1',cls.t,cls.end)
        cls.h=Historico(22,cls.cnpj,12,cls.cid,'individual-ref',cls.start,cls.t+DAY,True,0,0,0,0,'fixture-local')
        cls.payload,cls.minimo=registrar_termos_fixture(cls.db,cls.aid,cls.p,cls.a,cls.o,cls.r,cls.h)
        cls.response=deepcopy(cls.payload)
        cls.response.update(id='synthetic-sub',status='pending',preapproval_plan_id=None,live_mode=False,
            collector_id=11,application_id=13,payer_id=12,date_created=cls.t.isoformat(),
            next_payment_date=(cls.t+cls.payload['auto_recurring']['free_trial']['frequency']*DAY).isoformat(),
            summarized=dict(charged_quantity=0,charged_amount=0,pending_charge_quantity=0,pending_charge_amount=0))
        cls.faturas={'consultada_para':'synthetic-sub','paging':{'total':0},'results':[]}

    def project(self,**kw):
        return projetar_fixture(self.db,self.aid,self.p,self.a,kw.get('o',self.o),
            kw.get('r',self.r),kw.get('h',self.h),kw.get('s',self.response),
            kw.get('f',self.faturas),kw.get('pagos',0))

    def test_01_legacy_preserved(self):
        self.assertGreater(self.db.execute("SELECT count(*) FROM public.campanhas_adesoes a JOIN public.campanhas_promocionais c ON c.id=a.campanha_id WHERE c.modalidade='compartilhada'").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM public.campanhas_promocionais WHERE modalidade='individual' AND mp_plano_id IS NOT NULL").fetchone()[0],0)
        cid=self.db.execute("SELECT id FROM public.campanhas_promocionais WHERE modalidade='compartilhada' AND mp_plano_id IS NULL LIMIT 1").fetchone()[0]
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("""INSERT INTO public.campanhas_adesoes
             (campanha_id,vaga_numero,empresa_id,cnpj,referencia_externa,criado_em,reserva_expira_em)
             VALUES(%s,1,31,'33333333000133','legacy-no-plan',%s,%s)""",(cid,self.t,self.end))

    def test_02_individual_reserved(self):
        self.assertEqual(self.db.execute("SELECT a.status,c.modalidade,c.mp_plano_id FROM public.campanhas_adesoes a JOIN public.campanhas_promocionais c ON c.id=a.campanha_id WHERE a.id=%s",(self.aid,)).fetchone(),('reservada','individual',None))
        print('CP045_737E_INDIVIDUAL_RESERVA_OK',flush=True)

    def test_03_immutable_terms(self):
        for sql,params in [
            ("UPDATE public.campanhas_promocionais SET mensalidade_centavos=3800 WHERE id=%s",(self.cid,)),
            ("UPDATE public.campanhas_promocionais SET modalidade='compartilhada' WHERE id=%s",(self.cid,)),
            ("UPDATE public.campanhas_promocionais SET mp_plano_id='fixture' WHERE id=%s",(self.cid,)),
            ("UPDATE cp045_fin.individual_termos SET dias=dias+1 WHERE adesao=%s",(self.aid,)),
            ("DELETE FROM cp045_fin.individual_termos WHERE adesao=%s",(self.aid,))]:
            with self.subTest(sql=sql),self.assertRaises(psycopg.Error):self.db.execute(sql,params)

    def test_04_checkout_blocked(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("UPDATE public.campanhas_adesoes SET status='aguardando_provedor' WHERE id=%s",(self.aid,))
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("UPDATE public.campanhas_adesoes SET mp_assinatura_id='synthetic-sub' WHERE id=%s",(self.aid,))

    def test_05_terms_and_projection(self):
        t=self.db.execute('SELECT dias,minimo,centavos FROM cp045_fin.individual_termos WHERE adesao=%s',(self.aid,)).fetchone()
        self.assertEqual(t,(self.payload['auto_recurring']['free_trial']['frequency'],self.minimo,3700))
        x=self.project()
        self.assertGreaterEqual(x['vigencia_teorica_ate'],self.minimo)
        self.assertFalse(x['checkout_liberado']);self.assertFalse(x['acesso_liberado']);self.assertFalse(x['contrato_confirmado'])
        self.assertEqual(self.project(pagos=1)['vigencia_teorica_ate'],fim_civil(x['vigencia_teorica_ate'],1))
        print('CP045_737E_TERMOS_VIGENCIA_OK',flush=True)

    def test_06_early_payment_and_changed_acceptance(self):
        s=deepcopy(self.response);s['next_payment_date']=(self.minimo-timedelta(microseconds=1)).isoformat()
        with self.assertRaises(Bloqueio):self.project(s=s)
        with self.assertRaises(Bloqueio):self.project(r=replace(self.r,aceite='outro'))
        with self.assertRaises(Bloqueio):self.project(h=replace(self.h,completo=False))
        with self.assertRaises(Bloqueio):self.project(o=replace(self.o,centavos=4799))

    def test_07_no_contract_effect(self):
        for table in ('contrato','evento','tentativa','caixa'):
            self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.'+table).fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.acessos(%s)',(self.t,)).fetchone()[0],0)
        self.assertFalse(self.db.execute("SELECT has_table_privilege('cp045_operador','cp045_fin.individual_termos','SELECT,INSERT,UPDATE,DELETE')").fetchone()[0])
        print('CP045_737E_NO_FINANCIAL_EFFECT',flush=True)


if __name__=='__main__':unittest.main(verbosity=2)
