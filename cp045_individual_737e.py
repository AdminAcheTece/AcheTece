"""Disposable CI only. No financial authorization, no external transport."""
import os
from cp045_trial_737a import exigir, instante
from cp045_adapter_737b import preparar, avaliar, fim_civil, Oferta, Reserva


def _guard(db, *, allow_transaction=False):
    status = db.info.transaction_status
    expected = 2 if allow_transaction else 0  # psycopg: INTRANS or IDLE
    exigir(os.environ.get('GITHUB_ACTIONS')=='true'
           and os.environ.get('CP045_DISPOSABLE') in ('737e','740','741')
           and not os.environ.get('RENDER_SERVICE_ID')
           and db.info.dbname=='achetece_cp045_737c'
           and db.info.host=='127.0.0.1'
           and status==expected, 'somente CI descartavel')


def _conferir(db, adesao, o, r, h, agora):
    row=db.execute("""SELECT c.id,c.modalidade,c.status,c.moeda,c.mp_plano_id,
      c.meses_gratis,c.mensalidade_centavos,c.limite_vagas,c.inicio_em,c.fim_adesoes_em,
      a.empresa_id,a.cnpj,a.vaga_numero,a.referencia_externa,a.criado_em,a.reserva_expira_em,
      a.status,a.confirmada_em,a.mp_assinatura_id,e.ja_pagou,e.ja_usou,e.verificada_em,e.valida_ate
      FROM public.campanhas_adesoes a JOIN public.campanhas_promocionais c ON c.id=a.campanha_id
      JOIN public.campanhas_vagas v ON v.campanha_id=c.id AND v.numero=a.vaga_numero
      JOIN cp045_fin.elegibilidade e ON e.cnpj=a.cnpj AND e.empresa_id=a.empresa_id
      WHERE a.id=%s""",(adesao,)).fetchone()
    exigir(row is not None,'reserva ausente')
    (cid,modo,status,moeda,plano,meses,centavos,limite,inicio,fim,empresa,cnpj,
     vaga,ref,criada,expira,estado,confirmada,sid,pagou,usou,verificada,validade)=row
    exigir((modo,status,moeda,plano,estado,confirmada,sid,pagou,usou)==
           ('individual','ativa','BRL',None,'reservada',None,None,False,False),'estado impeditivo')
    exigir(o==Oferta(cid,o.versao,meses,centavos,limite,inicio,fim,True)
           and r==Reserva(cid,r.versao,empresa,cnpj,r.pagador,r.meses_aceitos,
                 r.centavos_aceitos,vaga,ref,r.aceite,criada,expira),'termos divergentes')
    exigir(instante(verificada)<=instante(h.verificado)<=instante(agora)
           <instante(h.valido_ate)<=instante(validade),'historico vencido')
    conflitos=db.execute("""SELECT count(*) FROM public.campanhas_adesoes b
       LEFT JOIN cp045_fin.intencao i ON i.adesao=b.id
       LEFT JOIN cp045_fin.individual_termos t ON t.adesao=b.id
       WHERE b.id<>%s AND (b.empresa_id=%s OR b.cnpj=%s OR i.pagador=%s OR t.pagador=%s)
       AND (b.confirmada_em IS NOT NULL OR b.status IN ('reservada','aguardando_provedor','reconciliacao'))""",
       (adesao,empresa,cnpj,r.pagador,r.pagador)).fetchone()[0]
    outros=db.execute("""SELECT count(*) FROM cp045_fin.elegibilidade
       WHERE empresa_id=%s AND cnpj<>%s AND (ja_pagou OR ja_usou)""",(empresa,cnpj)).fetchone()[0]
    exigir(conflitos==0 and outros==0,'conflito local')


def registrar_termos_transacional(db,adesao,p,a,o,r,h,*,agora=None):
    """Write immutable individual acceptance inside a caller-owned CI transaction."""
    _guard(db, allow_transaction=True)
    agora = agora or db.execute('SELECT clock_timestamp()').fetchone()[0]
    payload,minimo=preparar(p,a,o,r,h,agora)
    _conferir(db,adesao,o,r,h,agora)
    dias=payload['auto_recurring']['free_trial']['frequency']
    db.execute("""INSERT INTO cp045_fin.individual_termos
      (adesao,versao,aceite,conta,aplicativo,pagador,meses,centavos,dias,minimo,aceito_em)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
      (adesao,o.versao,r.aceite,p.vendedor,p.aplicativo,p.comprador,o.meses,
       o.centavos,dias,minimo,agora))
    return payload,minimo


def registrar_termos_fixture(db,adesao,p,a,o,r,h):
    _guard(db)
    with db.transaction():
        return registrar_termos_transacional(db,adesao,p,a,o,r,h)


def projetar_fixture(db,adesao,p,a,o,r,h,resposta,faturas,meses_pagos=0):
    """A theoretical calendar only; never writes a contract or grants access."""
    _guard(db)
    exigir(type(meses_pagos) is int and 0<=meses_pagos<=120,'ciclos invalidos')
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        agora=db.execute('SELECT clock_timestamp()').fetchone()[0]
        _conferir(db,adesao,o,r,h,agora)
        payload,minimo=preparar(p,a,o,r,h,agora)
        dias=payload['auto_recurring']['free_trial']['frequency']
        t=db.execute("""SELECT versao,aceite,conta,aplicativo,pagador,meses,centavos,dias,minimo
           FROM cp045_fin.individual_termos WHERE adesao=%s""",(adesao,)).fetchone()
        exigir(t==(o.versao,r.aceite,p.vendedor,p.aplicativo,p.comprador,o.meses,o.centavos,dias,minimo),
               'aceite imutavel ausente ou divergente')
        resultado=avaliar(p,a,o,r,h,agora,resposta,faturas)
        primeira=resultado['primeira_prevista']
        return dict(resultado,vigencia_teorica_ate=fim_civil(primeira,meses_pagos),
                    acesso_liberado=False,contrato_confirmado=False)
