"""PostgreSQL integration: all identities and provider evidence are synthetic."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from types import SimpleNamespace
import psycopg
from cp045_adapter_737b import prazo


class Concurrency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ.get('GITHUB_ACTIONS')=='true'
        assert os.environ.get('CP045_DISPOSABLE')=='738'
        assert os.environ.get('PGHOST')=='127.0.0.1'
        assert os.environ.get('PGDATABASE')=='achetece_cp045_737c'
        assert not os.environ.get('RENDER_SERVICE_ID')
        cls.db=cls.connect()
        cls.addClassCleanup(cls.db.close)
        assert cls.db.execute("SELECT count(*) FROM public.cp045_schema_migrations WHERE version='010_cp045_eligibilidade_hml'").fetchone()[0]==1

    @staticmethod
    def connect():
        return psycopg.connect(host='127.0.0.1',port=5432,dbname='achetece_cp045_737c',
            user='postgres',password='postgres',autocommit=True,
            options='-c lock_timeout=5000 -c statement_timeout=12000')

    def campaign(self,mode,name,n=2):
        cid=self.db.execute("""INSERT INTO public.campanhas_promocionais
          (nome,status,limite_vagas,meses_gratis,mensalidade_centavos,inicio_em,modalidade,mp_plano_id)
          VALUES(%s,'ativa',%s,6,3700,clock_timestamp()-interval '1 day',%s,%s) RETURNING id""",
          (name,n,mode,'plan-'+name if mode=='compartilhada' else None)).fetchone()[0]
        self.db.execute('INSERT INTO public.campanhas_vagas SELECT %s,i,%s FROM generate_series(1,%s) i',(cid,n,n))
        return cid

    def eligible(self,empresa,cnpj,paid=False,used=False,expired=False):
        self.db.execute("""INSERT INTO cp045_fin.elegibilidade
          VALUES(%s,%s,%s,%s,clock_timestamp()-interval '2 days',
          clock_timestamp()+%s::interval)""",(cnpj,empresa,paid,used,'-1 day' if expired else '1 day'))

    @staticmethod
    def reserve(db,cid,empresa,cnpj,ref,slot=1,seconds=1800):
        return db.execute("""INSERT INTO public.campanhas_adesoes
            (campanha_id,vaga_numero,empresa_id,cnpj,referencia_externa,criado_em,reserva_expira_em)
            SELECT %s,%s,%s,%s,%s,t,t+make_interval(secs=>%s) FROM (SELECT clock_timestamp() t) x
            RETURNING id""",(cid,slot,empresa,cnpj,ref,seconds)).fetchone()[0]

    @staticmethod
    def claim(db,aid,payer,mode):
        if mode=='compartilhada':
            db.execute("UPDATE public.campanhas_adesoes SET status='aguardando_provedor' WHERE id=%s",(aid,))
            db.execute("""INSERT INTO cp045_fin.intencao
                (adesao,conta,aplicativo,pagador,aceite,calendario)
                VALUES(%s,111,113,%s,'fixture','meses')""",(aid,payer))
        else:
            created,expires=db.execute('SELECT criado_em,reserva_expira_em FROM public.campanhas_adesoes WHERE id=%s',(aid,)).fetchone()
            minimum,days=prazo(SimpleNamespace(emitida=created,expira=expires),6)
            db.execute("""INSERT INTO cp045_fin.individual_termos
                (adesao,versao,aceite,conta,aplicativo,pagador,meses,centavos,dias,minimo,aceito_em)
                VALUES(%s,'v1','fixture',111,113,%s,6,3700,%s,%s,clock_timestamp())""",
                (aid,payer,days,minimum))

    def race(self,fn1,fn2):
        barrier=Barrier(2,timeout=10)
        def run(fn):
            with self.connect() as db:
                pid=db.execute('SELECT pg_backend_pid()').fetchone()[0]
                barrier.wait()
                try:
                    with db.transaction():
                        fn(db)
                    return pid,'ok'
                except (psycopg.errors.UniqueViolation,psycopg.errors.CheckViolation):
                    return pid,'blocked'
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run,fn) for fn in (fn1,fn2)]
            results=[f.result(timeout=20) for f in futures]
        self.assertNotEqual(results[0][0],results[1][0])
        self.assertEqual(sorted(x[1] for x in results),['blocked','ok'])
        return results

    def test_01_tenth_slot(self):
        c=self.campaign('individual','ten',10)
        for i in range(9):
            self.eligible(1000+i,f'{1000+i:014d}')
            self.reserve(self.db,c,1000+i,f'{1000+i:014d}',f'ten-{i}',i+1)
        for i in (1010,1011):self.eligible(i,f'{i:014d}')
        self.race(lambda db:self.reserve(db,c,1010,f'{1010:014d}','ten-a',10),
                  lambda db:self.reserve(db,c,1011,f'{1011:014d}','ten-b',10))
        self.assertEqual(self.db.execute("SELECT count(*) FROM public.campanhas_adesoes WHERE campanha_id=%s AND status='reservada'",(c,)).fetchone()[0],10)
        print('CP045_738_LAST_SLOT_OK',flush=True)

    def test_02_same_cnpj_between_modes(self):
        a=self.campaign('compartilhada','cnpj-a');b=self.campaign('individual','cnpj-b')
        self.eligible(201,'00000000000201')
        self.race(lambda db:self.reserve(db,a,201,'00000000000201','cnpj-a'),
                  lambda db:self.reserve(db,b,201,'00000000000201','cnpj-b'))
        self.assertEqual(self.db.execute("SELECT count(*) FROM public.campanhas_adesoes WHERE cnpj='00000000000201'").fetchone()[0],1)

    def test_03_same_company_distinct_cnpj(self):
        a=self.campaign('compartilhada','company-a');b=self.campaign('individual','company-b')
        for i in (301,302):self.eligible(301,f'{i:014d}')
        self.race(lambda db:self.reserve(db,a,301,f'{301:014d}','company-a'),
                  lambda db:self.reserve(db,b,301,f'{302:014d}','company-b'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM public.campanhas_adesoes WHERE empresa_id=301').fetchone()[0],1)
        print('CP045_738_COMPANY_OK',flush=True)

    def test_04_same_payer_between_modes(self):
        a=self.campaign('compartilhada','payer-a');b=self.campaign('individual','payer-b')
        for i in (401,402):self.eligible(i,f'{i:014d}')
        x=self.reserve(self.db,a,401,f'{401:014d}','payer-a')
        y=self.reserve(self.db,b,402,f'{402:014d}','payer-b')
        self.race(lambda db:self.claim(db,x,4001,'compartilhada'),
                  lambda db:self.claim(db,y,4001,'individual'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.pagador_guard WHERE pagador=4001').fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT (SELECT count(*) FROM cp045_fin.intencao WHERE pagador=4001)+(SELECT count(*) FROM cp045_fin.individual_termos WHERE pagador=4001)').fetchone()[0],1)
        print('CP045_738_PAYER_OK',flush=True)

    def test_05_history_blocked(self):
        c=self.campaign('individual','history',4)
        for i,flags in [(501,(True,False,False)),(502,(False,True,False)),(503,(False,False,True))]:
            self.eligible(i,f'{i:014d}',*flags)
        for i in (501,502,503,504):
            with self.subTest(i=i),self.assertRaises(psycopg.errors.CheckViolation):
                self.reserve(self.db,c,i,f'{i:014d}',f'hist-{i}')
        self.eligible(505,f'{505:014d}',True)
        self.eligible(505,f'{506:014d}')
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.reserve(self.db,c,505,f'{506:014d}','hist-other')

    def test_06_expiry_and_reuse(self):
        c=self.campaign('individual','expiry',1)
        self.eligible(601,f'{601:014d}')
        x=self.reserve(self.db,c,601,f'{601:014d}','exp-old',seconds=1)
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("UPDATE public.campanhas_adesoes SET status='expirada' WHERE id=%s",(x,))
        self.db.execute('SELECT pg_sleep(1.1)')
        self.assertGreaterEqual(self.db.execute('SELECT public.cp043_expire_reservations(500)').fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT status FROM public.campanhas_adesoes WHERE id=%s',(x,)).fetchone()[0],'expirada')
        self.assertNotEqual(self.reserve(self.db,c,601,f'{601:014d}','exp-new'),x)
        self.assertEqual(self.db.execute("SELECT count(*) FROM public.campanhas_eventos WHERE adesao_id=%s AND tipo='reserva_expirada_prazo'",(x,)).fetchone()[0],1)

    def test_07_shared_reconciliation(self):
        c=self.campaign('compartilhada','reconcile',1)
        self.eligible(701,f'{701:014d}')
        x=self.reserve(self.db,c,701,f'{701:014d}','reconcile',seconds=2)
        with self.db.transaction():self.claim(self.db,x,7001,'compartilhada')
        self.db.execute('SELECT pg_sleep(2.1)')
        self.db.execute('SELECT public.cp043_expire_reservations(500)')
        self.assertEqual(self.db.execute('SELECT status FROM public.campanhas_adesoes WHERE id=%s',(x,)).fetchone()[0],'aguardando_provedor')
        self.db.execute("UPDATE public.campanhas_adesoes SET status='reconciliacao' WHERE id=%s",(x,))
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.execute("UPDATE public.campanhas_adesoes SET status='expirada' WHERE id=%s",(x,))
        self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.pagador_guard WHERE pagador=7001').fetchone()[0],1)
        # Synthetic reconciliation evidence, never a real provider assertion.
        self.db.execute("""UPDATE public.campanhas_adesoes SET status='expirada',
          liberacao_verificada_em=clock_timestamp(),liberacao_motivo='nao_criada_confirmada' WHERE id=%s""",(x,))
        self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.pagador_guard WHERE pagador=7001').fetchone()[0],0)
        print('CP045_738_RECONCILIATION_OK',flush=True)

    def test_08_individual_accepted_payer_retained(self):
        a=self.campaign('individual','retained-a');b=self.campaign('compartilhada','retained-b')
        for i in (801,802):self.eligible(i,f'{i:014d}')
        x=self.reserve(self.db,a,801,f'{801:014d}','retained-a')
        with self.db.transaction():self.claim(self.db,x,8001,'individual')
        self.db.execute("UPDATE public.campanhas_adesoes SET status='rejeitada' WHERE id=%s",(x,))
        y=self.reserve(self.db,b,802,f'{802:014d}','retained-b')
        with self.assertRaises(psycopg.errors.UniqueViolation),self.db.transaction():
            self.claim(self.db,y,8001,'compartilhada')
        self.assertEqual(self.db.execute("SELECT status FROM public.campanhas_adesoes WHERE id=%s",(y,)).fetchone()[0],'reservada')

    def test_09_no_financial_effect(self):
        for table in ('contrato','evento','tentativa','caixa'):
            self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.'+table).fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM public.campanhas_adesoes WHERE confirmada_em IS NOT NULL OR mp_assinatura_id IS NOT NULL').fetchone()[0],0)
        self.assertFalse(self.db.execute("SELECT has_table_privilege('cp045_operador','cp045_fin.pagador_guard','SELECT,INSERT,UPDATE,DELETE')").fetchone()[0])
        print('CP045_738_NO_FINANCIAL_EFFECT',flush=True)


    def test_10_confirmed_benefit_remains_protected(self):
        a=self.campaign('compartilhada','confirmed-a');b=self.campaign('individual','confirmed-b')
        self.eligible(901,f'{901:014d}')
        self.eligible(901,f'{902:014d}')
        self.eligible(903,f'{903:014d}')
        # Local synthetic confirmation only; entire transaction rolls back.
        with self.db.transaction(force_rollback=True):
            x=self.reserve(self.db,a,901,f'{901:014d}','confirmed-a')
            self.claim(self.db,x,9001,'compartilhada')
            self.db.execute("""UPDATE public.campanhas_adesoes SET status='autorizada',
                mp_assinatura_id='synthetic-738-confirmed',confirmada_em=clock_timestamp(),
                gratuidade_inicio_em=clock_timestamp(),
                gratuidade_fim_em=clock_timestamp()+interval '6 months' WHERE id=%s""",(x,))
            self.db.execute("UPDATE public.campanhas_adesoes SET status='cancelada' WHERE id=%s",(x,))
            for empresa,cnpj,ref in [(901,f'{901:014d}','confirmed-cnpj'),(901,f'{902:014d}','confirmed-company')]:
                with self.assertRaises(psycopg.errors.UniqueViolation),self.db.transaction():
                    self.reserve(self.db,b,empresa,cnpj,ref)
            y=self.reserve(self.db,b,903,f'{903:014d}','confirmed-payer')
            with self.assertRaises((psycopg.errors.UniqueViolation,psycopg.errors.CheckViolation)),self.db.transaction():
                self.claim(self.db,y,9001,'individual')
            self.assertEqual(self.db.execute('SELECT count(*) FROM cp045_fin.pagador_guard WHERE pagador=9001').fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM public.campanhas_adesoes WHERE referencia_externa='confirmed-a'").fetchone()[0],0)
        print('CP045_738_CONFIRMED_BENEFIT_OK',flush=True)

if __name__=='__main__':unittest.main(verbosity=2)
