"""Ensaio transacional local. Sem rede, autorização, link ou persistência."""

from dataclasses import dataclass
from datetime import datetime
from secrets import token_hex

import cp045_finance as fin
import cp045_mp_hml as mp
import cp045_webhooks as wh
from cp045_mp_hml import exigir


@dataclass(frozen=True)
class Pedido:
    campanha: int
    empresa: int
    cnpj: str
    conta: int
    aplicativo: int
    pagador: int
    aceite: str
    meses: int
    centavos: int


@dataclass(frozen=True)
class Proposta:
    pedido: Pedido
    referencia: str
    expira: datetime
    primeira: datetime
    moeda: str = "BRL"
    intervalo_meses: int = 1


@dataclass(frozen=True)
class Evidencia:
    """Contrato interno hipotético. Nunca desserializar de formulário ou webhook."""

    proposta: Proposta
    pendente: dict
    teste: bool
    imediato_centavos: int
    sem_conversao_paga: bool
    uso_unico: bool
    historico_completo: bool
    pagamentos_anteriores: int
    beneficios_anteriores: int
    assinaturas_comprador: int


def ensaiar(db, pedido, simular):
    """Exercita a intenção real no CI e reverte inclusive o caminho positivo."""
    wh._local(db)
    p = pedido
    exigir(
        all(
            type(n) is int and n > 0
            for n in (
                p.campanha,
                p.empresa,
                p.conta,
                p.aplicativo,
                p.pagador,
                p.meses,
                p.centavos,
            )
        )
        and p.conta != p.pagador,
        "identidade",
    )
    with db.transaction(force_rollback=True):
        termos = db.execute(
            """SELECT meses_gratis,mensalidade_centavos
            FROM public.campanhas_promocionais WHERE id=%s AND status='ativa'
            AND inicio_em<=clock_timestamp() AND
            (fim_adesoes_em IS NULL OR fim_adesoes_em>clock_timestamp()) FOR UPDATE""",
            (p.campanha,),
        ).fetchone()
        exigir(termos == (p.meses, p.centavos), "oferta divergente")
        empresa = db.execute(
            """SELECT data_pagamento,status_pagamento
            FROM public.empresa WHERE id=%s FOR UPDATE""",
            (p.empresa,),
        ).fetchone()
        exigir(
            empresa == (None, "pendente"), "histórico local impeditivo ou desconhecido"
        )
        ref = token_hex(24)
        r = fin.reservar(db, p.campanha, p.empresa, p.cnpj, ref)
        fim = r["reserva_expira_em"]
        # Até a última autorização possível deve receber o prazo integral.
        proposta = Proposta(p, ref, fim, fin.mes(fim, p.meses))
        e = simular(proposta)
        exigir(
            type(e) is Evidencia and e.proposta == proposta,
            "prova individual ausente ou divergente",
        )
        exigir(
            e.teste is True
            and e.sem_conversao_paga is True
            and e.uso_unico is True
            and e.historico_completo is True,
            "garantia incompleta",
        )
        exigir(
            all(
                type(x) is int and x == 0
                for x in (
                    e.imediato_centavos,
                    e.pagamentos_anteriores,
                    e.beneficios_anteriores,
                    e.assinaturas_comprador,
                )
            ),
            "cobrança ou histórico impeditivo",
        )
        exigir(
            db.execute(
                """SELECT 1 FROM public.campanhas_promocionais
            WHERE id=%s AND (fim_adesoes_em IS NULL OR fim_adesoes_em>clock_timestamp())""",
                (p.campanha,),
            ).fetchone(),
            "campanha encerrada",
        )
        sub = mp.objeto(e.pendente)
        rec = mp.validar(
            sub,
            mp.identificador(sub.get("id")),
            "pending",
            p.conta,
            p.aplicativo,
            p.centavos,
        )
        exigir(
            type(sub.get("payer_id")) is int
            and sub["payer_id"] == p.pagador
            and sub.get("external_reference") == ref
            and sub.get("preapproval_plan_id") is None
            and mp.data(rec.get("start_date")) == proposta.primeira
            and mp.data(sub.get("next_payment_date")) == proposta.primeira,
            "assinatura individual divergente",
        )
        wh.preparar(
            db,
            r["id"],
            conta=p.conta,
            aplicativo=p.aplicativo,
            pagador=p.pagador,
            aceite=p.aceite,
            calendario="meses",
        )
        return proposta
