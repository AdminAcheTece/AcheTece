"""CP045 7.37A: isolated simulation; no network, database or checkout."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

BR = ZoneInfo('America/Sao_Paulo')
UTC = timezone.utc
DAY = timedelta(days=1)
TICK = timedelta(microseconds=1)


class Bloqueio(ValueError):
    pass


def exigir(ok, motivo):
    if not ok:
        raise Bloqueio(motivo)


def instante(v):
    exigir(isinstance(v, datetime) and v.utcoffset() is not None, 'fuso ausente')
    return v.astimezone(UTC)


def ler_data(v):
    try:
        return instante(datetime.fromisoformat(v))
    except (TypeError, ValueError) as e:
        raise Bloqueio('data invalida') from e


def seis_meses(v):
    t = instante(v).astimezone(BR)
    y, m = divmod(t.month - 1 + 6, 12)
    y += t.year
    return t.replace(year=y, month=m+1, day=min(t.day, monthrange(y, m+1)[1])).astimezone(UTC)


@dataclass(frozen=True)
class Proposta:
    emitida: datetime
    expira: datetime
    minimo: datetime
    dias: int


def calcular(emitida, expira):
    a, b = instante(emitida), instante(expira)
    exigir(timedelta(0) < b-a <= timedelta(minutes=30), 'janela invalida')
    # Clamping month ends can reset the target clock at midnight. Check both sides.
    pontos = [a, b]
    d = a.astimezone(BR).date()
    if d != b.astimezone(BR).date():
        meia = datetime.combine(d+DAY, datetime.min.time(), BR).astimezone(UTC)
        pontos.extend(t for t in (meia-TICK, meia) if a <= t <= b)
    minimo = max(seis_meses(t) for t in pontos)
    dias, resto = divmod(minimo-a, DAY)
    return Proposta(a, b, minimo, dias+bool(resto))


def corpo_simulado(p, referencia):
    exigir(isinstance(p, Proposta) and p == calcular(p.emitida, p.expira), 'proposta invalida')
    exigir(isinstance(referencia, str) and bool(referencia.strip()), 'referencia ausente')
    return {'status': 'pending', 'external_reference': referencia,
            'auto_recurring': {'frequency': 1, 'frequency_type': 'months',
            'currency_id': 'BRL', 'transaction_amount': 37,
            'free_trial': {'frequency': p.dias, 'frequency_type': 'days'}}}


def avaliar_simulacao(p, resposta, faturas, *, agora, referencia, vendedor,
                      aplicativo, comprador, elegivel, ambiente_comprovado):
    """Only diagnostic output; never emits an init_point or permission to charge."""
    corpo_simulado(p, referencia)
    exigir(p.emitida <= instante(agora) < p.expira, 'reserva expirada')
    exigir(elegivel is True and ambiente_comprovado is True, 'elegibilidade/ambiente')
    exigir(all(type(i) is int and i > 0 for i in (vendedor, aplicativo, comprador))
           and vendedor != comprador, 'identidade invalida')
    exigir(isinstance(resposta, dict) and isinstance(faturas, dict), 'dados ausentes')
    r = resposta
    exigir(r.get('status') == 'pending' and 'preapproval_plan_id' in r
           and r['preapproval_plan_id'] is None, 'assinatura nao individual pendente')
    exigir(r.get('live_mode') is False, 'modo de teste nao explicito')
    exigir(r.get('external_reference') == referencia and all(type(r.get(k)) is int
           and r[k] == v for k,v in (('collector_id',vendedor),('application_id',aplicativo),
                                     ('payer_id',comprador))), 'vinculo divergente')
    rec = r.get('auto_recurring')
    exigir(isinstance(rec, dict), 'recorrencia ausente')
    valor = rec.get('transaction_amount')
    exigir(type(rec.get('frequency')) is int and rec['frequency']==1
           and rec.get('frequency_type')=='months' and rec.get('currency_id')=='BRL'
           and type(valor) in (int, Decimal) and valor==37, 'termos divergentes')
    trial = rec.get('free_trial')
    exigir(isinstance(trial, dict) and type(trial.get('frequency')) is int
           and trial['frequency']==p.dias and trial.get('frequency_type')=='days', 'trial divergente')
    criada = ler_data(r.get('date_created'))
    exigir(p.emitida <= criada <= instante(agora), 'criacao fora da janela')
    proxima = ler_data(r.get('next_payment_date'))
    exigir(proxima >= p.minimo, 'cobranca antecipada')
    exigir(proxima <= criada+p.dias*DAY+DAY, 'cronograma inesperado')
    resumo = r.get('summarized')
    exigir(isinstance(resumo, dict) and all(type(resumo.get(k)) in (int,Decimal)
           and resumo[k]==0 for k in ('charged_quantity','charged_amount',
               'pending_charge_quantity','pending_charge_amount')), 'resumo nao comprova zero')
    pag = faturas.get('paging')
    exigir(isinstance(pag, dict) and type(pag.get('total')) is int
           and pag['total']==0 and faturas.get('results')==[], 'faturas nao comprovadas')
    return {'simulacao_compativel': True, 'checkout_liberado': False,
            'cobranca_prevista': proxima, 'margem': proxima-p.minimo}
