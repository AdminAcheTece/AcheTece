"""Run only in the fresh PostgreSQL service of workflow 737D; no external API."""
import os
import unittest
from dataclasses import replace
from datetime import timedelta

import psycopg
from cp045_adapter_737b import Ambiente, Historico, Oferta, Politica, Reserva
from cp045_integration_737c import ler_postgres
from cp045_trial_737a import Bloqueio


class Postgres737D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (os.environ.get('GITHUB_ACTIONS') != 'true' or
            os.environ.get('CP045_DISPOSABLE') != '737d' or
            os.environ.get('PGHOST') != '127.0.0.1' or
            os.environ.get('PGDATABASE') != 'achetece_cp045_737c' or
            os.environ.get('RENDER_SERVICE_ID')):
            raise RuntimeError('Not the disposable 737D CI service')
        cls.db = psycopg.connect(host='127.0.0.1', port=5432,
            dbname='achetece_cp045_737c', user='postgres', password='postgres', autocommit=True)
        cls.addClassCleanup(cls.db.close)
        q=cls.db.execute
        # 004 changes privileges but deliberately records no migration version.
        expected = {'001_cp045_campaigns_schema', '002_cp045_least_privilege_security',
                    '003_cp045_privilege_hardening', '005_cp045_commercial_limits',
                    '006_cp045_finance', '007_cp045_webhooks', '008_cp045_access'}
        assert {row[0] for row in q('SELECT version FROM public.cp045_schema_migrations')} == expected
        assert q("SELECT has_column_privilege('cp045_operador','public.empresa','nome','SELECT'), has_column_privilege('cp045_operador','public.empresa','senha','SELECT')").fetchone() == (True,False)
        assert q('SELECT count(*) FROM public.campanhas_adesoes').fetchone()[0]==0
        cls.now=q('SELECT clock_timestamp()').fetchone()[0]
        cls.p=Politica('achetece-assinaturas-hml','achetece_release_v1_test',1,2,3,frozenset({10}),frozenset({30}))
        cls.a=Ambiente('simulacao',cls.p.servico,cls.p.banco,
            {'id':1,'site_id':'MLB','user_type':'test_user'},
            {'id':2,'site_id':'MLB','user_type':'test_user'},
            {'id':3,'owner_id':1,'dedicada_hml':True},'fixture-local')
        cls.cnpj='00000000000100'
        cls.start=cls.now-timedelta(days=1)
        cls.created=cls.now-timedelta(seconds=1)
        cls.expires=cls.created+timedelta(minutes=30)
        cls.cid=cls.campaign('fixture-regression','fixture-plan-not-external')
        cls.no_plan=cls.campaign('fixture-individual',None)
        q('INSERT INTO cp045_fin.elegibilidade VALUES (%s,1,false,false,%s,%s)',
            (cls.cnpj,cls.start,cls.now+timedelta(days=1)))
        cls.aid=cls.reserve(cls.cid,'fixture-ref',1,cls.cnpj)
        q("UPDATE public.campanhas_adesoes SET status='aguardando_provedor' WHERE id=%s",(cls.aid,))
        q("INSERT INTO cp045_fin.intencao(adesao,conta,aplicativo,pagador,aceite,calendario) VALUES(%s,1,3,2,'fixture-accept','meses')",(cls.aid,))
        cls.o=Oferta(cls.cid,'v1',6,3700,2,cls.start,None,True)
        cls.r=Reserva(cls.cid,'v1',1,cls.cnpj,2,6,3700,1,'fixture-ref','fixture-accept',cls.created,cls.expires)
        cls.h=Historico(1,cls.cnpj,2,cls.cid,'fixture-ref',cls.start,cls.now+timedelta(days=1),True,0,0,0,0,'fixture-local')

    @classmethod
    def campaign(cls,name,plan):
        q=cls.db.execute
        cid=q("INSERT INTO public.campanhas_promocionais(nome,status,limite_vagas,meses_gratis,mensalidade_centavos,inicio_em,mp_plano_id) VALUES(%s,'ativa',2,6,3700,%s,%s) RETURNING id",(name,cls.start,plan)).fetchone()[0]
        q('INSERT INTO public.campanhas_vagas SELECT %s,i,2 FROM generate_series(1,2) i',(cid,))
        return cid

    @classmethod
    def reserve(cls,cid,ref,empresa,cnpj):
        return cls.db.execute('INSERT INTO public.campanhas_adesoes(campanha_id,vaga_numero,empresa_id,cnpj,referencia_externa,criado_em,reserva_expira_em) VALUES(%s,1,%s,%s,%s,%s,%s) RETURNING id',(cid,empresa,cnpj,ref,cls.created,cls.expires)).fetchone()[0]

    def load(self,**kw):
        return ler_postgres(self.db,self.aid,self.p,self.a,kw.get('o',self.o),kw.get('r',self.r),kw.get('h',self.h),self.now)

    def test_01_real_schema_and_read_only_adapter(self):
        self.assertEqual(self.load(),(self.o,self.r,self.h))
        print('CP045_737D_POSTGRES_READ_OK',flush=True)

    def test_02_no_plan_rejected_by_existing_trigger(self):
        with self.assertRaisesRegex(psycopg.errors.CheckViolation,'Campanha indisponivel'):
            self.reserve(self.no_plan,'no-plan',2,'11111111000111')
        self.assertEqual(self.db.execute('SELECT count(*) FROM public.campanhas_adesoes WHERE campanha_id=%s',(self.no_plan,)).fetchone()[0],0)
        print('CP045_737D_MIGRATION_REQUIRED',flush=True)

    def test_03_offer_and_history_revalidation(self):
        with self.assertRaises(Bloqueio):self.load(o=replace(self.o,centavos=4799))
        with self.assertRaises(Bloqueio):self.load(h=replace(self.h,completo=False))
        with self.assertRaises(Bloqueio):self.load(r=replace(self.r,aceite='other'))

    def test_04_read_only_enforced(self):
        with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction), self.db.transaction():
            self.db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            self.db.execute('UPDATE public.campanhas_promocionais SET nome=nome WHERE id=%s',(self.cid,))

    def test_05_unique_vacancy(self):
        with self.assertRaises(psycopg.errors.UniqueViolation):
            self.reserve(self.cid,'duplicate-slot',2,'11111111000111')

    def test_06_no_financial_effect(self):
        for tab in ('contrato','evento','tentativa','caixa'):
            self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.'+tab).fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM public.campanhas_adesoes WHERE confirmada_em IS NOT NULL OR mp_assinatura_id IS NOT NULL').fetchone()[0],0)
        print('CP045_737D_NO_FINANCIAL_EFFECT',flush=True)


if __name__=='__main__':unittest.main(verbosity=2)
