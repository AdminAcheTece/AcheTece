"""Offline CP045 rehearsal. No HTTP, credentials, database, links or activation."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
import re

from cp045_trial_737a import BR, DAY, TICK, calcular, exigir, instante, ler_data


@dataclass(frozen=True)
class Politica:
    servico: str
    banco: str
    vendedor: int
    comprador: int
    aplicativo: int
    contas_producao: frozenset
    apps_producao: frozenset


@dataclass(frozen=True)
class Ambiente:
    modo: str
    servico: str
    banco: str
    vendedor: dict
    comprador: dict
    aplicativo: dict
    origem: str


@dataclass(frozen=True)
class Oferta:
    campanha: int
    versao: str
    meses: int
    centavos: int
    limite: int
    inicio: datetime
    fim: datetime | None
    ativa: bool


@dataclass(frozen=True)
class Reserva:
    campanha: int
    versao: str
    empresa: int
    cnpj: str
    pagador: int
    meses_aceitos: int
    centavos_aceitos: int
    vaga: int
    referencia: str
    aceite: str
    emitida: datetime
    expira: datetime


@dataclass(frozen=True)
class Historico:
    empresa: int
    cnpj: str
    pagador: int
    campanha: int
    referencia: str
    verificado: datetime
    valido_ate: datetime
    completo: bool
    pagamentos: int
    beneficios: int
    conflitos: int
    assinaturas_anteriores: int
    origem: str


def positivo(n):
    return type(n) is int and n > 0


def texto(s):
    return isinstance(s, str) and bool(s.strip()) and len(s) <= 200


def ambiente(p, a):
    exigir(a.origem == 'fixture-local' and a.modo == 'simulacao', 'somente simulacao')
    exigir(p.servico == 'achetece-assinaturas-hml'
           and p.banco == 'achetece_release_v1_test'
           and a.servico == p.servico and a.banco == p.banco, 'ambiente divergente')
    exigir(all(positivo(i) for i in (p.vendedor,p.comprador,p.aplicativo))
           and p.vendedor != p.comprador, 'identidades invalidas')
    exigir(type(p.contas_producao) is frozenset and type(p.apps_producao) is frozenset
           and bool(p.contas_producao) and bool(p.apps_producao)
           and all(positivo(i) for i in p.contas_producao | p.apps_producao)
           and not {p.vendedor,p.comprador} & p.contas_producao
           and p.aplicativo not in p.apps_producao, 'segregacao insuficiente')
    for conta, esperado in ((a.vendedor,p.vendedor),(a.comprador,p.comprador)):
        exigir(isinstance(conta,dict) and type(conta.get('id')) is int
               and conta['id']==esperado and conta.get('site_id')=='MLB'
               and conta.get('user_type')=='test_user', 'conta de teste nao comprovada')
    # Internal synthetic attestation; not a claimed Mercado Pago API schema.
    app=a.aplicativo
    exigir(isinstance(app,dict) and type(app.get('id')) is int and app['id']==p.aplicativo
           and type(app.get('owner_id')) is int and app['owner_id']==p.vendedor
           and app.get('dedicada_hml') is True, 'aplicativo nao comprovado')


def fim_civil(v, meses):
    t=instante(v).astimezone(BR)
    y,m=divmod(t.month-1+meses,12)
    y+=t.year
    return instante(t.replace(year=y,month=m+1,day=min(t.day,monthrange(y,m+1)[1])))


def prazo(r, meses):
    a,b=instante(r.emitida),instante(r.expira)
    exigir(timedelta(0)<b-a<=timedelta(minutes=30), 'janela invalida')
    pontos=[a,b]
    d=a.astimezone(BR).date()
    if d!=b.astimezone(BR).date():
        meia=instante(datetime.combine(d+DAY,datetime.min.time(),BR))
        pontos.extend(t for t in (meia-TICK,meia) if a<=t<=b)
    # Pilot rejects nonstandard offsets rather than assuming old/future DST rules.
    exigir(all(t.astimezone(BR).utcoffset()==timedelta(hours=-3)
               and fim_civil(t,meses).astimezone(BR).utcoffset()==timedelta(hours=-3)
               for t in pontos), 'fuso fora do piloto')
    minimo=max(fim_civil(t,meses) for t in pontos)
    n,resto=divmod(minimo-a,DAY)
    dias=n+bool(resto)
    if meses==6:
        anterior=calcular(a,b)
        exigir((minimo,dias)==(anterior.minimo,anterior.dias), 'regressao 737A')
    # Conservative internal pilot ceiling; longer campaigns require review.
    exigir(1<=dias<=730, 'prazo fora do piloto')
    return minimo,dias


def preparar(p,a,o,r,h,agora):
    ambiente(p,a)
    t=instante(agora)
    exigir(positivo(o.campanha) and positivo(o.meses) and o.meses<=60
           and positivo(o.centavos) and o.centavos<=9999999
           and positivo(o.limite) and o.limite<=10000 and texto(o.versao)
           and o.ativa is True and instante(o.inicio)<=t
           and (o.fim is None or t<instante(o.fim)), 'oferta invalida ou encerrada')
    exigir(positivo(r.campanha) and r.campanha==o.campanha and r.versao==o.versao
           and positivo(r.meses_aceitos) and r.meses_aceitos==o.meses
           and positivo(r.centavos_aceitos) and r.centavos_aceitos==o.centavos
           and positivo(r.empresa)
           and positivo(r.pagador) and r.pagador==p.comprador
           and positivo(r.vaga) and r.vaga<=o.limite and texto(r.referencia)
           and texto(r.aceite) and isinstance(r.cnpj,str)
           and re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',r.cnpj) is not None
           and instante(o.inicio)<=instante(r.emitida)<=t<instante(r.expira), 'reserva divergente')
    exigir(h.origem=='fixture-local' and h.completo is True
           and all(positivo(n) for n in (h.empresa,h.pagador,h.campanha))
           and (h.empresa,h.cnpj,h.pagador,h.campanha,h.referencia)==
               (r.empresa,r.cnpj,r.pagador,r.campanha,r.referencia)
           and instante(h.verificado)<=t<instante(h.valido_ate)
           and all(type(n) is int and n==0 for n in (h.pagamentos,h.beneficios,
               h.conflitos,h.assinaturas_anteriores)), 'historico impeditivo ou desconhecido')
    minimo,dias=prazo(r,o.meses)
    return {'status':'pending','external_reference':r.referencia,'auto_recurring':{
        'frequency':1,'frequency_type':'months','currency_id':'BRL',
        'transaction_amount':Decimal(o.centavos)/100,
        'free_trial':{'frequency':dias,'frequency_type':'days'}}},minimo


def avaliar(p,a,o,r,h,agora,resposta,faturas):
    esperado,minimo=preparar(p,a,o,r,h,agora)
    exigir(isinstance(resposta,dict) and isinstance(faturas,dict), 'resposta incompleta')
    s=resposta
    exigir(texto(s.get('id')) and faturas.get('consultada_para')==s['id']
           and s.get('status')=='pending' and 'preapproval_plan_id' in s
           and s['preapproval_plan_id'] is None and s.get('live_mode') is False
           and s.get('external_reference')==r.referencia
           and all(type(s.get(k)) is int and s[k]==v for k,v in (
               ('collector_id',p.vendedor),('payer_id',p.comprador),('application_id',p.aplicativo))),
           'identidade ou modo divergente')
    rec=s.get('auto_recurring')
    exigir(isinstance(rec,dict), 'recorrencia ausente')
    e=esperado['auto_recurring']; valor=rec.get('transaction_amount'); trial=rec.get('free_trial')
    exigir(type(rec.get('frequency')) is int and rec['frequency']==1
           and rec.get('frequency_type')=='months' and rec.get('currency_id')=='BRL'
           and type(valor) in (int,Decimal) and valor==e['transaction_amount']
           and isinstance(trial,dict) and type(trial.get('frequency')) is int
           and trial==e['free_trial'], 'termos divergentes')
    criada=ler_data(s.get('date_created')); proxima=ler_data(s.get('next_payment_date'))
    exigir(instante(r.emitida)<=criada<=instante(agora) and proxima>=minimo
           and proxima<=criada+trial['frequency']*DAY+DAY, 'calendario divergente')
    resumo=s.get('summarized'); pag=faturas.get('paging')
    exigir(isinstance(resumo,dict) and all(type(resumo.get(k)) in (int,Decimal)
           and resumo[k]==0 for k in ('charged_quantity','charged_amount',
                'pending_charge_quantity','pending_charge_amount'))
           and isinstance(pag,dict) and type(pag.get('total')) is int
           and pag['total']==0 and faturas.get('results')==[], 'zero nao comprovado')
    return {'simulacao_compativel':True,'checkout_liberado':False,
            'garantia_pre_autorizacao':False,'primeira_prevista':proxima,'minimo':minimo}
