import sqlite3
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from cp045_trial_737a import Bloqueio, DAY
from cp045_integration_737c import carregar_fixture, consultar_fixture, ler_postgres
import test_cp045_adapter_737b as anterior


class Cursor:
    def __init__(self, db): self.cur=db.cursor()
    def execute(self, sql, params): return self.cur.execute(sql.replace('%s','?'),params)
    def fetchone(self): return self.cur.fetchone()


class Integration(unittest.TestCase):
    def setUp(self):
        self.x=anterior.Adapter();self.x.setUp();x=self.x
        sqlite3.register_converter('BOOL',lambda v: bool(int(v)))
        sqlite3.register_converter('TS',lambda v: datetime.fromisoformat(v.decode()))
        self.db=sqlite3.connect(':memory:',detect_types=sqlite3.PARSE_DECLTYPES)
        self.addCleanup(self.db.close)
        self.db.executescript("""
        ATTACH ':memory:' AS public;
        ATTACH ':memory:' AS cp045_fin;
        CREATE TABLE public.campanhas_promocionais(id INTEGER PRIMARY KEY,meses_gratis INTEGER,mensalidade_centavos INTEGER,limite_vagas INTEGER,inicio_em TS,fim_adesoes_em TS,status TEXT,moeda TEXT);
        CREATE TABLE public.campanhas_vagas(campanha_id INTEGER,numero INTEGER);
        CREATE TABLE public.campanhas_adesoes(id INTEGER PRIMARY KEY,campanha_id INTEGER,empresa_id INTEGER,cnpj TEXT,vaga_numero INTEGER,referencia_externa TEXT,criado_em TS,reserva_expira_em TS,status TEXT,confirmada_em TS,mp_assinatura_id TEXT);
        CREATE TABLE cp045_fin.intencao(adesao INTEGER PRIMARY KEY,conta INTEGER,aplicativo INTEGER,pagador INTEGER,aceite TEXT,calendario TEXT);
        CREATE TABLE cp045_fin.elegibilidade(cnpj TEXT PRIMARY KEY,empresa_id INTEGER,ja_pagou BOOL,ja_usou BOOL,verificada_em TS,valida_ate TS);
        """)
        self.db.execute('INSERT INTO public.campanhas_promocionais VALUES(?,?,?,?,?,?,?,?)',(4,6,3700,10,x.o.inicio.isoformat(),None,'ativa','BRL'))
        self.db.execute('INSERT INTO public.campanhas_vagas VALUES(4,10)')
        self.db.execute('INSERT INTO public.campanhas_adesoes VALUES(?,?,?,?,?,?,?,?,?,?,?)',(1,4,5,x.r.cnpj,10,'ref',x.t.isoformat(),x.r.expira.isoformat(),'aguardando_provedor',None,None))
        self.db.execute("INSERT INTO cp045_fin.intencao VALUES(1,1,3,2,'aceite','meses')")
        self.db.execute('INSERT INTO cp045_fin.elegibilidade VALUES(?,?,?,?,?,?)',(x.r.cnpj,5,0,0,x.h.verificado.isoformat(),x.h.valido_ate.isoformat()))

    def load(self,**kw):
        x=self.x;return carregar_fixture(Cursor(self.db),kw.get('adesao',1),x.p,x.a,kw.get('o',x.o),kw.get('r',x.r),kw.get('h',x.h),kw.get('now',x.now))

    def get(self):
        x=self.x;s,f=x.response();f.pop('consultada_para');u=x.a.vendedor
        responses=[Mock(status_code=200,**{'json.return_value':v}) for v in (u,s,f)]
        return Mock(side_effect=responses),responses

    def consult(self,g,sid='sub-fixture'):
        x=self.x;return consultar_fixture(g,x.p,x.a,*self.load(),x.now,sid)

    def test_consulta_sql_e_revalidacao(self):
        x=self.x;self.assertEqual(self.load(),(x.o,x.r,x.h))
        self.db.execute('UPDATE public.campanhas_promocionais SET mensalidade_centavos=4799')
        with self.assertRaises(Bloqueio):self.load()
        self.assertEqual(self.load(o=replace(x.o,centavos=4799),r=replace(x.r,centavos_aceitos=4799))[0].centavos,4799)

    def test_ausencia_dados(self):
        with self.assertRaises(Bloqueio):self.load(adesao=2)
        self.db.execute('DELETE FROM cp045_fin.intencao')
        with self.assertRaises(Bloqueio):self.load()

    def test_historico_local(self):
        self.db.execute('UPDATE cp045_fin.elegibilidade SET ja_pagou=1')
        with self.assertRaises(Bloqueio):self.load()
        self.db.execute('UPDATE cp045_fin.elegibilidade SET ja_pagou=0,ja_usou=1')
        with self.assertRaises(Bloqueio):self.load()

    def test_validade(self):
        x=self.x;self.db.execute('UPDATE cp045_fin.elegibilidade SET valida_ate=?',(x.now.isoformat(),))
        with self.assertRaises(Bloqueio):self.load()
        self.db.execute('UPDATE cp045_fin.elegibilidade SET valida_ate=?',((x.now+timedelta(seconds=1)).isoformat(),))
        with self.assertRaises(Bloqueio):self.load()

    def test_conflito_pagador(self):
        x=self.x;self.db.execute('INSERT INTO public.campanhas_adesoes VALUES(?,?,?,?,?,?,?,?,?,?,?)',(2,4,6,'11111111111111',9,'ref2',x.t.isoformat(),x.r.expira.isoformat(),'reservada',None,None))
        self.db.execute("INSERT INTO cp045_fin.intencao VALUES(2,1,3,2,'outro','meses')")
        with self.assertRaises(Bloqueio):self.load()

    def test_outro_cnpj(self):
        x=self.x;self.db.execute('INSERT INTO cp045_fin.elegibilidade VALUES(?,?,?,?,?,?)',('11111111111111',5,0,1,x.h.verificado.isoformat(),x.h.valido_ate.isoformat()))
        with self.assertRaises(Bloqueio):self.load()

    def test_aceite_divergente(self):
        self.db.execute("UPDATE cp045_fin.intencao SET aceite='outro'")
        with self.assertRaises(Bloqueio):self.load()

    def test_banco_guard(self):
        db=Mock(info=SimpleNamespace(dbname='achetece_db',host='127.0.0.1',transaction_status=0))
        with self.assertRaises(Bloqueio):ler_postgres(db)
        db.transaction.assert_not_called()
        db.info.dbname='achetece_cp045_737c';db.info.host='externo'
        with self.assertRaises(Bloqueio):ler_postgres(db)
        db.transaction.assert_not_called()

    def test_get_simulado(self):
        g,_=self.get();result=self.consult(g)
        self.assertFalse(result['checkout_liberado']);self.assertFalse(result['garantia_pre_autorizacao'])
        self.assertEqual([v.args[0] for v in g.call_args_list],['https://api.mercadopago.com/users/me','https://api.mercadopago.com/preapproval/sub-fixture','https://api.mercadopago.com/authorized_payments/search'])
        self.assertEqual(g.call_args.kwargs['params'],{'preapproval_id':'sub-fixture','limit':15,'offset':0})
        self.assertTrue(all(c.kwargs['allow_redirects'] is False for c in g.call_args_list))

    def test_get_bloqueios(self):
        for sid in ('../x','https://example.invalid',''):
            g,_=self.get()
            with self.subTest(sid=sid),self.assertRaises(Bloqueio):self.consult(g,sid)
            g.assert_not_called()
        for pos,status in ((0,302),(1,403),(2,500)):
            g,res=self.get();res[pos].status_code=status
            with self.subTest(pos=pos),self.assertRaises(Bloqueio):self.consult(g)
        g,res=self.get();res[0].json.return_value={'id':10,'site_id':'MLB','user_type':'test_user'}
        with self.assertRaises(Bloqueio):self.consult(g)
        g,res=self.get();res[2].json.return_value={'paging':{'total':16},'results':[]}
        with self.assertRaises(Bloqueio):self.consult(g)


if __name__=='__main__':unittest.main()
