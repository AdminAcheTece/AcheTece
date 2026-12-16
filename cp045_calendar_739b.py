"""CP045-HML.7.39B: calendário civil + pré-validação simulada do Mercado Pago.

Sem HTTP, credenciais, banco de dados, checkout ou liberação de contratação.
"""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from cp045_adapter_737b import prazo
from cp045_trial_737a import instante, ler_data, Bloqueio

DAY = timedelta(days=1)
MAX_PROVIDER_SLACK = DAY + timedelta(minutes=30, seconds=1)


@dataclass(frozen=True)
class Planejamento:
    reserva_inicio: object
    reserva_expira: object
    minimo_calendario: object
    dias_trial: int
    primeira_data_maxima: object


def planejar(reserva_inicio, reserva_expira, *, meses=6):
    """Calcula o menor trial inteiro em dias que cobre toda a janela de reserva."""
    if meses != 6:
        raise Bloqueio("esta etapa valida exclusivamente seis meses")
    minimo, dias = prazo(
        SimpleNamespace(emitida=reserva_inicio, expira=reserva_expira), meses
    )
    inicio = instante(reserva_inicio)
    expira = instante(reserva_expira)
    if not (inicio < expira and 1 <= dias <= 730):
        raise Bloqueio("janela ou prazo inválido")
    return Planejamento(
        reserva_inicio=inicio,
        reserva_expira=expira,
        minimo_calendario=minimo,
        dias_trial=dias,
        primeira_data_maxima=minimo + MAX_PROVIDER_SLACK,
    )


def payload_simulado(plano, referencia, *, centavos=3700):
    """Representa o corpo candidato. Não envia requisições ao provedor."""
    if not isinstance(plano, Planejamento):
        raise Bloqueio("planejamento ausente")
    if not isinstance(referencia, str) or not referencia.strip():
        raise Bloqueio("referência ausente")
    if type(centavos) is not int or centavos <= 0:
        raise Bloqueio("valor inválido")
    return {
        "status": "pending",
        "external_reference": referencia,
        "auto_recurring": {
            "frequency": 1,
            "frequency_type": "months",
            "currency_id": "BRL",
            "transaction_amount": Decimal(centavos) / Decimal(100),
            "free_trial": {
                "frequency": plano.dias_trial,
                "frequency_type": "days",
            },
        },
    }


def validar_preflight_simulado(
    plano,
    resposta,
    faturas,
    *,
    vendedor,
    aplicativo,
    comprador,
    conta_teste_comprovada,
):
    """Valida fixture GET-like local. Nunca autoriza checkout nesta etapa."""
    if conta_teste_comprovada is not True:
        raise Bloqueio("identidade de teste não comprovada")
    if not isinstance(resposta, dict) or not isinstance(faturas, dict):
        raise Bloqueio("resposta incompleta")
    if resposta.get("status") != "pending":
        raise Bloqueio("assinatura não está pendente antes do checkout")
    if "preapproval_plan_id" not in resposta or resposta["preapproval_plan_id"] is not None:
        raise Bloqueio("assinatura não é individual")
    if resposta.get("live_mode") not in (None, False):
        raise Bloqueio("ambiente de produção detectado")
    for campo, esperado in (
        ("collector_id", vendedor),
        ("application_id", aplicativo),
        ("payer_id", comprador),
    ):
        if type(esperado) is not int or type(resposta.get(campo)) is not int or resposta[campo] != esperado:
            raise Bloqueio("identidade divergente: " + campo)

    recorrencia = resposta.get("auto_recurring")
    if not isinstance(recorrencia, dict):
        raise Bloqueio("recorrência ausente")
    trial = recorrencia.get("free_trial")
    if not (
        isinstance(trial, dict)
        and type(trial.get("frequency")) is int
        and trial.get("frequency") == plano.dias_trial
        and trial.get("frequency_type") == "days"
    ):
        raise Bloqueio("free_trial divergente")

    offset = resposta.get("first_invoice_offset")
    if type(offset) is not int or offset != plano.dias_trial:
        raise Bloqueio("first_invoice_offset ausente ou divergente")

    criada = ler_data(resposta.get("date_created"))
    proxima = ler_data(resposta.get("next_payment_date"))
    if not (plano.reserva_inicio <= criada < plano.reserva_expira):
        raise Bloqueio("criação fora da janela da reserva")
    if not (plano.minimo_calendario <= proxima <= plano.primeira_data_maxima):
        raise Bloqueio("primeira cobrança antecipada ou cronograma inesperado")
    offset_calculado = criada + timedelta(days=offset)
    if not (offset_calculado <= proxima <= offset_calculado + timedelta(seconds=1)):
        raise Bloqueio("next_payment_date diverge do first_invoice_offset")

    # start_date é opcional. Se o provedor retornar o campo, ele não pode
    # contradizer next_payment_date, que é o campo público da próxima cobrança.
    if recorrencia.get("start_date") is not None:
        inicio = ler_data(recorrencia["start_date"])
        if inicio > proxima:
            raise Bloqueio("start_date posterior a next_payment_date")

    paging = faturas.get("paging")
    if not (
        isinstance(paging, dict)
        and type(paging.get("total")) is int
        and paging["total"] == 0
        and faturas.get("results") == []
    ):
        raise Bloqueio("ausência de faturas não comprovada")

    resumo = resposta.get("summarized")
    if resumo is not None:
        if not isinstance(resumo, dict):
            raise Bloqueio("resumo financeiro inválido")
        for campo in ("charged_quantity", "charged_amount",
                      "pending_charge_quantity", "pending_charge_amount"):
            if campo in resumo and resumo[campo] not in (0, Decimal("0"), 0.0):
                raise Bloqueio("resumo indica cobrança ou valor pendente")

    return {
        "preflight_aprovado_em_simulacao": True,
        "primeira_cobranca_minima": plano.minimo_calendario,
        "primeira_cobranca_simulada": proxima,
        "margem": proxima - plano.minimo_calendario,
        "checkout_liberado": False,
        "requisicao_externa_executada": False,
    }
