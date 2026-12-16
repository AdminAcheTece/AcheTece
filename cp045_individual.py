"""Integrated individual-gratuity rehearsal. CI-only, rollback-only, no provider transport."""
from dataclasses import dataclass
from datetime import datetime
from secrets import token_hex
import os

import cp045_finance as fin
from cp045_mp_hml import exigir
from cp045_adapter_737b import (
    Ambiente, Historico, Oferta, Politica, Reserva, avaliar, preparar, prazo,
)
from cp045_individual_737e import registrar_termos_transacional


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
    versao: str = "v1"


@dataclass(frozen=True)
class Proposta:
    pedido: Pedido
    referencia: str
    emitida: datetime
    expira: datetime
    primeira: datetime
    dias: int
    moeda: str = "BRL"
    intervalo_meses: int = 1


@dataclass(frozen=True)
class Evidencia:
    """Internal typed fixture; never deserialize from a form or webhook."""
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
    politica: Politica
    ambiente: Ambiente
    historico: Historico
    faturas: dict


def _ci_guard(db):
    exigir(
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("CP045_DISPOSABLE") == "741"
        and not os.environ.get("RENDER_SERVICE_ID")
        and db.info.dbname == "achetece_cp045_737c"
        and db.info.host == "127.0.0.1"
        and db.info.transaction_status == 0,
        "somente CI descartavel 7.41",
    )


def ensaiar(db, pedido, simular):
    """Run reservation + immutable individual acceptance, then roll everything back."""
    _ci_guard(db)
    p = pedido
    exigir(
        all(
            type(n) is int and n > 0
            for n in (
                p.campanha, p.empresa, p.conta, p.aplicativo,
                p.pagador, p.meses, p.centavos,
            )
        )
        and p.conta != p.pagador
        and isinstance(p.cnpj, str)
        and isinstance(p.aceite, str) and bool(p.aceite.strip())
        and isinstance(p.versao, str) and bool(p.versao.strip()),
        "identidade ou termos",
    )

    with db.transaction(force_rollback=True):
        campanha = db.execute(
            """SELECT status,modalidade,moeda,mp_plano_id,meses_gratis,
                      mensalidade_centavos,limite_vagas,inicio_em,fim_adesoes_em
               FROM public.campanhas_promocionais WHERE id=%s FOR UPDATE""",
            (p.campanha,),
        ).fetchone()
        exigir(
            campanha is not None
            and campanha[0] == "ativa"
            and campanha[1] == "individual"
            and campanha[2] == "BRL"
            and campanha[3] is None
            and campanha[4] == p.meses
            and campanha[5] == p.centavos,
            "campanha individual divergente",
        )
        empresa = db.execute(
            "SELECT data_pagamento,status_pagamento FROM public.empresa WHERE id=%s FOR UPDATE",
            (p.empresa,),
        ).fetchone()
        exigir(
            empresa == (None, "pendente"),
            "historico local impeditivo ou desconhecido",
        )

        referencia = token_hex(24)
        reserva_criada = fin.reservar(
            db, p.campanha, p.empresa, p.cnpj, referencia
        )
        agora = db.execute("SELECT clock_timestamp()").fetchone()[0]
        row = db.execute(
            """SELECT c.id,c.status,c.modalidade,c.moeda,c.mp_plano_id,
                      c.meses_gratis,c.mensalidade_centavos,c.limite_vagas,
                      c.inicio_em,c.fim_adesoes_em,
                      a.empresa_id,a.cnpj,a.vaga_numero,a.referencia_externa,
                      a.criado_em,a.reserva_expira_em,a.status,a.confirmada_em,
                      a.mp_assinatura_id
               FROM public.campanhas_adesoes a
               JOIN public.campanhas_promocionais c ON c.id=a.campanha_id
               WHERE a.id=%s FOR UPDATE OF a,c""",
            (reserva_criada["id"],),
        ).fetchone()
        exigir(row is not None, "reserva ausente")
        (
            cid,cstatus,modalidade,moeda,plano,meses,centavos,limite,inicio,fim,
            empresa_id,cnpj,vaga,ref,emitida,expira,estado,confirmada,sid,
        ) = row
        exigir(
            (cstatus,modalidade,moeda,plano,estado,confirmada,sid)
            == ("ativa","individual","BRL",None,"reservada",None,None)
            and (cid,empresa_id,cnpj,ref) == (p.campanha,p.empresa,p.cnpj,referencia),
            "reserva individual divergente",
        )

        oferta = Oferta(
            cid,p.versao,meses,centavos,limite,inicio,fim,True
        )
        reserva = Reserva(
            cid,p.versao,empresa_id,cnpj,p.pagador,p.meses,p.centavos,
            vaga,ref,p.aceite,emitida,expira,
        )
        minimo,dias = prazo(reserva,p.meses)
        proposta = Proposta(p,ref,emitida,expira,minimo,dias)

        evidencia = simular(proposta)
        exigir(
            type(evidencia) is Evidencia and evidencia.proposta == proposta,
            "prova individual ausente ou divergente",
        )
        exigir(
            evidencia.teste is True
            and evidencia.sem_conversao_paga is True
            and evidencia.uso_unico is True
            and evidencia.historico_completo is True,
            "garantia incompleta",
        )
        exigir(
            all(
                type(x) is int and x == 0
                for x in (
                    evidencia.imediato_centavos,
                    evidencia.pagamentos_anteriores,
                    evidencia.beneficios_anteriores,
                    evidencia.assinaturas_comprador,
                )
            ),
            "cobranca ou historico impeditivo",
        )

        payload, minimo_validado = preparar(
            evidencia.politica,evidencia.ambiente,oferta,reserva,
            evidencia.historico,agora,
        )
        exigir(
            minimo_validado == proposta.primeira
            and payload["auto_recurring"]["free_trial"]["frequency"] == proposta.dias,
            "calendario individual divergente",
        )
        resultado = avaliar(
            evidencia.politica,evidencia.ambiente,oferta,reserva,
            evidencia.historico,agora,evidencia.pendente,evidencia.faturas,
        )
        exigir(
            resultado["simulacao_compativel"] is True
            and resultado["checkout_liberado"] is False
            and resultado["garantia_pre_autorizacao"] is False
            and resultado["primeira_prevista"] >= proposta.primeira,
            "evidencia do provedor divergente",
        )

        gravado, minimo_gravado = registrar_termos_transacional(
            db,reserva_criada["id"],evidencia.politica,evidencia.ambiente,
            oferta,reserva,evidencia.historico,agora=agora,
        )
        exigir(
            gravado == payload and minimo_gravado == minimo_validado,
            "termos persistidos divergentes",
        )
        termos = db.execute(
            """SELECT versao,aceite,conta,aplicativo,pagador,meses,centavos,dias,minimo
               FROM cp045_fin.individual_termos WHERE adesao=%s""",
            (reserva_criada["id"],),
        ).fetchone()
        exigir(
            termos == (
                p.versao,p.aceite,p.conta,p.aplicativo,p.pagador,
                p.meses,p.centavos,p.dias if hasattr(p,"dias") else proposta.dias,
                proposta.primeira,
            ),
            "aceite individual nao registrado corretamente",
        )
        guard = db.execute(
            """SELECT pagador,adesao,modalidade FROM cp045_fin.pagador_guard
               WHERE adesao=%s""",
            (reserva_criada["id"],),
        ).fetchone()
        exigir(
            guard == (p.pagador,reserva_criada["id"],"individual"),
            "arbitragem de pagador ausente",
        )
        estado_final = db.execute(
            """SELECT status,mp_assinatura_id,confirmada_em
               FROM public.campanhas_adesoes WHERE id=%s""",
            (reserva_criada["id"],),
        ).fetchone()
        exigir(
            estado_final == ("reservada",None,None),
            "checkout ou confirmacao indevida",
        )
        exigir(
            db.execute(
                "SELECT 1 FROM cp045_fin.intencao WHERE adesao=%s",
                (reserva_criada["id"],),
            ).fetchone() is None,
            "intencao compartilhada criada indevidamente",
        )
        return proposta
