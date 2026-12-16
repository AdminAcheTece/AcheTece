"""CP045-HML.7.40: integrated individual pre-provider path.

This module is CI-only. It persists an eligible reservation and immutable
accepted terms atomically, but deliberately does not create a provider
preapproval, checkout, financial contract, or access grant.
"""
from dataclasses import dataclass
import os
import re

import cp045_finance as fin
from cp045_adapter_737b import (
    Ambiente, Historico, Oferta, Politica, Reserva,
)
from cp045_individual_737e import registrar_termos_fixture, projetar_fixture
from cp045_trial_737a import exigir


@dataclass(frozen=True)
class ResultadoIndividual:
    adesao: int
    referencia: str
    vaga: int
    criado_em: object
    reserva_expira_em: object
    minimo: object
    dias_trial: int
    status: str
    checkout_liberado: bool = False
    acesso_liberado: bool = False
    contrato_confirmado: bool = False


def _guard(db):
    exigir(
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("CP045_DISPOSABLE") == "740"
        and os.environ.get("CP045_CONNECTION_MODE") == "loopback-test"
        and not os.environ.get("RENDER_SERVICE_ID")
        and db.info.dbname == "achetece_cp045_737c"
        and db.info.host == "127.0.0.1"
        and int(db.info.transaction_status) == 0,
        "somente CI descartavel",
    )


def preparar_adesao_individual(
    db, *, politica: Politica, ambiente: Ambiente, campanha: int,
    empresa: int, cnpj: str, referencia: str, aceite: str,
    versao: str, historico: Historico,
):
    """Reserve and persist accepted terms in one DB transaction; never calls MP."""
    _guard(db)
    exigir(
        type(campanha) is int and campanha > 0
        and type(empresa) is int and empresa > 0
        and isinstance(cnpj, str)
        and re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", cnpj) is not None
        and isinstance(referencia, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{16,128}", referencia) is not None
        and isinstance(aceite, str) and 1 <= len(aceite.strip()) <= 200
        and isinstance(versao, str) and 1 <= len(versao.strip()) <= 200
        and isinstance(historico, Historico),
        "identidade ou termos invalidos",
    )

    with db.transaction():
        row = db.execute(
            """SELECT modalidade,status,moeda,mp_plano_id,meses_gratis,
                      mensalidade_centavos,limite_vagas,inicio_em,fim_adesoes_em
               FROM public.campanhas_promocionais WHERE id=%s FOR UPDATE""",
            (campanha,),
        ).fetchone()
        exigir(
            row is not None
            and row[0] == "individual"
            and row[1] == "ativa"
            and row[2] == "BRL"
            and row[3] is None,
            "campanha individual indisponivel",
        )
        oferta = Oferta(
            campanha, versao, row[4], row[5], row[6], row[7], row[8], True
        )
        exigir(
            (historico.empresa, historico.cnpj, historico.pagador,
             historico.campanha, historico.referencia)
            == (empresa, cnpj, politica.comprador, campanha, referencia),
            "historico divergente",
        )

        reserva_criada = fin.reservar(
            db, campanha, empresa, cnpj, referencia
        )
        adesao = reserva_criada["id"]
        dados = db.execute(
            """SELECT vaga_numero,referencia_externa,criado_em,
                      reserva_expira_em,status,mp_assinatura_id,confirmada_em
               FROM public.campanhas_adesoes WHERE id=%s FOR UPDATE""",
            (adesao,),
        ).fetchone()
        exigir(
            dados is not None
            and dados[1] == referencia
            and dados[4] == "reservada"
            and dados[5] is None
            and dados[6] is None,
            "reserva individual fora do estado inicial",
        )
        reserva = Reserva(
            campanha, versao, empresa, cnpj, politica.comprador,
            oferta.meses, oferta.centavos, dados[0], referencia,
            aceite, dados[2], dados[3],
        )
        payload, minimo = registrar_termos_fixture(
            db, adesao, politica, ambiente, oferta, reserva, historico
        )
        termos = db.execute(
            """SELECT versao,aceite,conta,aplicativo,pagador,meses,
                      centavos,dias,minimo
               FROM cp045_fin.individual_termos WHERE adesao=%s""",
            (adesao,),
        ).fetchone()
        guarda = db.execute(
            """SELECT adesao,modalidade FROM cp045_fin.pagador_guard
               WHERE pagador=%s""",
            (politica.comprador,),
        ).fetchone()
        intencoes = db.execute(
            "SELECT count(*) FROM cp045_fin.intencao WHERE adesao=%s",
            (adesao,),
        ).fetchone()[0]
        exigir(
            termos is not None
            and termos[0:7] == (
                versao, aceite, politica.vendedor, politica.aplicativo,
                politica.comprador, oferta.meses, oferta.centavos,
            )
            and termos[7] == payload["auto_recurring"]["free_trial"]["frequency"]
            and termos[8] == minimo
            and guarda == (adesao, "individual")
            and intencoes == 0,
            "termos individuais ou guarda do pagador nao persistidos",
        )

    return ResultadoIndividual(
        adesao, referencia, dados[0], dados[2], dados[3], minimo,
        payload["auto_recurring"]["free_trial"]["frequency"], dados[4],
    )


def projetar_calendario_individual(
    db, adesao, politica, ambiente, oferta, reserva, historico,
    resposta_sintetica, faturas_sinteticas, meses_pagos=0,
):
    """Read-only projection using synthetic provider data; never calls MP."""
    _guard(db)
    return projetar_fixture(
        db, adesao, politica, ambiente, oferta, reserva, historico,
        resposta_sintetica, faturas_sinteticas, meses_pagos,
    )
