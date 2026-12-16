"""Offline integration rehearsal. No writes, no live transport, no checkout."""
from dataclasses import replace
import os
import re
from decimal import Decimal

from cp045_trial_737a import Bloqueio, exigir, instante
from cp045_adapter_737b import Oferta, Reserva, preparar, avaliar, ambiente

# The accepted version and completeness of payer history are not in migrations 001-007.
# They must be supplied by trusted fixture evidence; never inferred from absence of rows.
SQL = """SELECT c.id,c.meses_gratis,c.mensalidade_centavos,c.limite_vagas,
 c.inicio_em,c.fim_adesoes_em,c.status,c.moeda,a.empresa_id,a.cnpj,a.vaga_numero,
 a.referencia_externa,a.criado_em,a.reserva_expira_em,a.status,a.confirmada_em,
 a.mp_assinatura_id,i.conta,i.aplicativo,i.pagador,i.aceite,i.calendario,
 e.ja_pagou,e.ja_usou,e.verificada_em,e.valida_ate
 FROM public.campanhas_adesoes a
 JOIN public.campanhas_promocionais c ON c.id=a.campanha_id
 JOIN public.campanhas_vagas v ON v.campanha_id=a.campanha_id AND v.numero=a.vaga_numero
 JOIN cp045_fin.intencao i ON i.adesao=a.id
 JOIN cp045_fin.elegibilidade e ON e.cnpj=a.cnpj AND e.empresa_id=a.empresa_id
 WHERE a.id=%s"""
CONFLITOS = """SELECT COUNT(*) FROM public.campanhas_adesoes a
 LEFT JOIN cp045_fin.intencao i ON i.adesao=a.id
 WHERE a.id<>%s AND (a.empresa_id=%s OR a.cnpj=%s OR i.pagador=%s)
 AND (a.confirmada_em IS NOT NULL OR a.status IN
 ('reservada','aguardando_provedor','reconciliacao'))"""
OUTRO_CNPJ = """SELECT COUNT(*) FROM cp045_fin.elegibilidade
 WHERE empresa_id=%s AND cnpj<>%s AND (ja_pagou OR ja_usou)"""


def carregar_fixture(cursor, adesao, p, a, oferta_aceita, reserva_aceita, h, agora):
    """Internal cursor only; reads existing schema plus explicit synthetic attestations."""
    ambiente(p,a)
    exigir(type(adesao) is int and adesao>0, 'adesao invalida')
    cursor.execute(SQL,(adesao,)); row=cursor.fetchone()
    exigir(row is not None, 'registro incompleto')
    (cid,meses,centavos,limite,inicio,fim,status,moeda,empresa,cnpj,vaga,ref,
     criada,expira,estado,confirmada,sid,conta,app,pagador,aceite,calendario,
     ja_pagou,ja_usou,verificada,validade)=row
    exigir(moeda=='BRL' and status=='ativa' and estado=='aguardando_provedor'
           and confirmada is None and sid is None and calendario=='meses'
           and (conta,app,pagador)==(p.vendedor,p.aplicativo,p.comprador), 'estado ou identidade divergente')
    exigir(ja_pagou is False and ja_usou is False and
           instante(verificada)<=instante(agora)<instante(validade), 'historico local impeditivo')
    # Never extend validity of independent evidence with a newer local row.
    exigir(instante(verificada)<=instante(h.verificado)<=instante(agora)
           and instante(h.valido_ate)<=instante(validade), 'validade do historico divergente')
    cursor.execute(CONFLITOS,(adesao,empresa,cnpj,pagador)); conflitos=cursor.fetchone()[0]
    cursor.execute(OUTRO_CNPJ,(empresa,cnpj)); outros=cursor.fetchone()[0]
    exigir(conflitos==0 and outros==0, 'conflito local')
    o=Oferta(cid,oferta_aceita.versao,meses,centavos,limite,inicio,fim,True)
    r=Reserva(cid,reserva_aceita.versao,empresa,cnpj,pagador,reserva_aceita.meses_aceitos,
        reserva_aceita.centavos_aceitos,vaga,ref,aceite,criada,expira)
    exigir(o==oferta_aceita and r==reserva_aceita, 'oferta ou aceite divergente')
    preparar(p,a,o,r,h,agora)
    return o,r,h


def ler_postgres(db,*args):
    """Only fresh local disposable database. Caller owns connection; no mutation."""
    exigir(not os.environ.get('RENDER_SERVICE_ID') and
           db.info.dbname=='achetece_cp045_737c' and db.info.host=='127.0.0.1', 'banco nao descartavel')
    exigir(db.info.transaction_status==0, 'transacao previa')
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        with db.cursor() as cursor:
            return carregar_fixture(cursor,*args)


def consultar_fixture(get,p,a,o,r,h,agora,sid):
    """GET-only contract with injected synthetic transport; no credentials or HTTP client."""
    preparar(p,a,o,r,h,agora)
    exigir(isinstance(sid,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',sid) is not None,'id invalido')
    def ler(path,params=None):
        try:
            resposta=get('https://api.mercadopago.com'+path,params=params or {},
                         timeout=(3,6),allow_redirects=False)
            exigir(resposta.status_code==200,'consulta indisponivel')
            obj=resposta.json(parse_float=Decimal)
            exigir(isinstance(obj,dict),'resposta incompleta')
            return obj
        except Exception:
            raise Bloqueio('consulta nao confirmada') from None
    u=ler('/users/me')
    exigir(type(u.get('id')) is int and u['id']==p.vendedor and u.get('site_id')=='MLB'
           and u.get('user_type')=='test_user','vendedor nao confirmado')
    s=ler('/preapproval/'+sid)
    exigir(s.get('id')==sid,'assinatura divergente')
    f=ler('/authorized_payments/search',{'preapproval_id':sid,'limit':15,'offset':0})
    # Only a complete empty result can pass; never accept a truncated nonempty page.
    f=dict(f,consultada_para=sid)
    return avaliar(p,a,o,r,h,agora,s,f)
