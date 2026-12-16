"""Webhook CP045 para o banco descartável. Sem registro automático no app comercial."""

import os
import secrets

import psycopg
from flask import Blueprint, request
from psycopg.rows import dict_row

import cp045_finance as fin
import cp045_mp_hml as mp
from cp045_signature import AssinaturaInvalida, validar_entrega


def _local(db):
    base_ci = (
        db.info.dbname == "achetece_cp045_ci"
        and db.info.host == "127.0.0.1"
    )
    disposable_740 = (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("CP045_DISPOSABLE") == "740"
        and os.environ.get("CP045_CONNECTION_MODE") == "loopback-test"
        and not os.environ.get("RENDER_SERVICE_ID")
        and db.info.dbname == "achetece_cp045_737c"
        and db.info.host == "127.0.0.1"
    )
    mp.exigir(base_ci or disposable_740, "ambiente")


def preparar(db, adesao, *, conta, aplicativo, pagador, aceite, calendario="meses"):
    """O servidor grava os termos já aceitos antes de iniciar o contato externo."""
    _local(db)
    with db.transaction():
        mp.exigir(type(pagador) is int and pagador > 0, "pagador")
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,450732))", (str(pagador),)
        )
        mp.exigir(
            not db.execute(
                """SELECT 1 FROM cp045_fin.intencao i
              JOIN public.campanhas_adesoes a ON a.id=i.adesao
              WHERE i.pagador=%s AND (a.confirmada_em IS NOT NULL OR
                 a.status IN ('reservada','aguardando_provedor','reconciliacao'))
              LIMIT 1""",
                (pagador,),
            ).fetchone(),
            "pagador com histórico ou reserva",
        )
        ref = fin.encaminhar(db, adesao)
        db.execute(
            """INSERT INTO cp045_fin.intencao
            (adesao,conta,aplicativo,pagador,aceite,calendario)
            VALUES (%s,%s,%s,%s,%s,%s)""",
            (adesao, conta, aplicativo, pagador, aceite, calendario),
        )
        return ref


def criar_blueprint(conectar, segredo):
    """conectar devolve uma conexão nova. O 202 só sai depois do commit."""
    mp.exigir(isinstance(segredo, bytes) and len(segredo) >= 16, "segredo")
    bp = Blueprint("cp045_webhooks", __name__)

    @bp.post("/hml/cp045/webhook")
    def receber():
        try:
            chave, assunto, recurso = validar_entrega(request, segredo)
        except AssinaturaInvalida:
            return "", 401
        except OverflowError:
            return "", 413
        except (ValueError, RecursionError):
            return "", 400
        try:
            with conectar() as db:
                _local(db)
                with db.transaction():
                    db.execute(
                        """INSERT INTO cp045_fin.caixa(chave,assunto,recurso)
                        VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                        (chave, assunto, recurso),
                    )
                    if not db.execute(
                        """SELECT 1 FROM cp045_fin.caixa
                        WHERE chave=%s AND assunto=%s AND recurso=%s""",
                        (chave, assunto, recurso),
                    ).fetchone():
                        return "", 409
        except (mp.Conciliar, RecursionError):
            return "", 400
        except psycopg.Error:
            return "", 503
        return "", 202

    return bp


def _buscar(consultar, tipo, codigo):
    mp.identificador(codigo)
    r = mp.objeto(consultar(tipo, codigo))
    mp.exigir(str(r.get("id")) == codigo and r.get("live_mode") is False, "identidade")
    return r


def _vinculo(q, sub):
    mp.exigir(
        sub.get("status")
        in ("authorized", "pending", "paused", "cancelled", "canceled"),
        "estado",
    )
    ref = sub.get("external_reference")
    mp.exigir(isinstance(ref, str) and ref.strip(), "referência")
    dados = q.execute(
        """SELECT i.*,a.mp_assinatura_id,c.mp_plano_id,c.mensalidade_centavos,
        c.meses_gratis,f.inicio,f.fim_gratis
        FROM public.campanhas_adesoes a JOIN cp045_fin.intencao i ON i.adesao=a.id
        JOIN public.campanhas_promocionais c ON c.id=a.campanha_id
        LEFT JOIN cp045_fin.contrato f ON f.adesao=a.id
        WHERE a.referencia_externa=%s""",
        (ref,),
    ).fetchone()
    mp.exigir(
        dados
        and sub.get("preapproval_plan_id") == dados["mp_plano_id"]
        and sub.get("payer_id") == dados["pagador"]
        and dados["mp_assinatura_id"] in (None, sub["id"]),
        "vínculo",
    )
    mp.validar(
        sub,
        sub["id"],
        sub.get("status"),
        dados["conta"],
        dados["aplicativo"],
        dados["mensalidade_centavos"],
    )
    return dados


def _assinatura(db, q, sid, consultar):
    sub = _buscar(consultar, "preapproval", sid)
    d = _vinculo(q, sub)
    if sub.get("status") in ("cancelled", "canceled"):
        mp.exigir(d["inicio"] is not None, "cancelamento sem contrato")
        return fin.registrar(
            db,
            sid,
            "mp:cancelada:" + sid,
            "cancelada",
            mp.data(sub.get("last_modified")),
        )
    mp.exigir(sub.get("status") == "authorized", "aguardar autorização")
    if d["inicio"] is not None:
        local = fin.situacao(db, sid, fin._agora(q))
        mp.exigir(
            local["estado"] not in ("cancelada", "conciliar"), "estado divergente"
        )
        if local["estado"] in ("gratuita", "paga"):
            mp.exigir(
                mp.data(sub.get("next_payment_date")) == local["ate"],
                "agenda divergente",
            )
        return False

    def obter(tipo, codigo):
        return (
            sub if tipo == "preapproval" and codigo == sid else consultar(tipo, codigo)
        )

    return mp.verificar(
        db,
        d["adesao"],
        sid,
        conta=d["conta"],
        app=d["aplicativo"],
        pagador=d["pagador"],
        aceite=d["aceite"],
        calendario=d["calendario"],
        consultar=obter,
    )


def _pagamento(db, q, assunto, codigo, consultar, esperada):
    if assunto == "payment":
        pg = _buscar(consultar, "v1/payments", codigo)
        fid = mp.identificador(str(pg.get("authorized_payment_id") or ""))
    else:
        fid = codigo
        pg = None
    fatura = _buscar(consultar, "authorized_payments", fid)
    parcela = mp.objeto(fatura.get("payment"))
    pid = mp.identificador(str(parcela.get("id") or ""))
    if pg is None:
        pg = _buscar(consultar, "v1/payments", pid)
    sid = mp.identificador(fatura.get("preapproval_id"))
    mp.exigir(esperada in (None, sid), "assinatura divergente")
    sub = _buscar(consultar, "preapproval", sid)
    d = _vinculo(q, sub)
    mp.exigir(
        d["inicio"] is not None
        and str(pg["id"]) == pid
        and pg.get("live_mode") is False
        and pg.get("collector_id") == d["conta"]
        and str(mp.objeto(pg.get("payer")).get("id")) == str(d["pagador"])
        and str(pg.get("authorized_payment_id", fid)) == fid
        and pg.get("preapproval_id", sid) == sid
        and pg.get("subscription_id", sid) == sid,
        "pagamento",
    )
    for item in (fatura, pg):
        mp.exigir(
            item.get("external_reference") == sub["external_reference"]
            and item.get("currency_id") == "BRL",
            "referência ou moeda",
        )
        mp.valor(item.get("transaction_amount"), d["mensalidade_centavos"])
    status = pg.get("status")
    tipos = {
        "approved": "aprovada",
        "rejected": "recusada",
        "refunded": "estornada",
        "charged_back": "contestada",
    }
    mp.exigir(isinstance(status, str) and status in tipos, "estado")
    if status in ("approved", "rejected"):
        mp.exigir(
            sub.get("status") == "authorized" and parcela.get("status") == status,
            "estado",
        )
    if status == "approved":
        mp.exigir(pg.get("captured") is True, "captura")
        mp.valor(pg.get("transaction_amount_refunded"), 0)
    venc = mp.data(fatura.get("debit_date")).astimezone(fin.BR)
    primeiro = d["fim_gratis"].astimezone(fin.BR)
    n = (venc.year - primeiro.year) * 12 + venc.month - primeiro.month
    mp.exigir(n >= 0 and venc.date() == fin.vencimento(d, n).date(), "competência")
    at = mp.data(
        pg.get("date_approved" if status == "approved" else "date_last_updated")
    )
    return fin.registrar(
        db,
        sid,
        f"mp:{pid}:{status}",
        tipos[status],
        at,
        ciclo=n + 1,
        pagamento=pid,
        centavos=d["mensalidade_centavos"],
    )


def reconciliar(db, assinatura, consultar):
    """Varredura sob demanda. Resultados de busca só agendam releituras individuais."""
    _local(db)
    sid = mp.identificador(assinatura)
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        mp.exigir(
            q.execute(
                """SELECT FROM cp045_fin.contrato c JOIN cp045_fin.intencao i
            USING(adesao) WHERE assinatura=%s""",
                (sid,),
            ).fetchone()
            is not None,
            "contrato",
        )
        pagina = mp.objeto(consultar("authorized_payments/search", sid))
        itens = pagina.get("results")
        total = mp.objeto(pagina.get("paging")).get("total")
        mp.exigir(
            isinstance(itens, list)
            and type(total) is int
            and len(itens) == total <= 100,
            "consulta incompleta",
        )
        recursos = [("subscription_preapproval", sid)]
        for item in itens:
            mp.exigir(mp.objeto(item).get("preapproval_id") == sid, "fatura divergente")
            codigo = mp.identificador(str(item.get("id") or ""))
            recursos.append(("subscription_authorized_payment", codigo))
        mp.exigir(len(set(recursos)) == len(recursos), "resultado duplicado")
        for assunto, codigo in recursos:
            q.execute(
                """INSERT INTO cp045_fin.caixa(chave,assunto,recurso,origem,assinatura_esperada)
                         VALUES (%s,%s,%s,'consulta',%s)""",
                (secrets.token_hex(32), assunto, codigo, sid),
            )
        return len(recursos)


def processar(db, consultar):
    """Processa uma linha sob bloqueio. Uma falha antes do commit mantém a entrega disponível."""
    _local(db)
    with db.transaction(), db.cursor(row_factory=dict_row) as q:
        item = q.execute("""SELECT * FROM cp045_fin.caixa WHERE estado='pendente'
           AND proxima<=clock_timestamp() ORDER BY proxima,chave LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not item:
            return None
        n = item["tentativas"] + 1
        motivo = None
        try:
            with db.transaction():
                if item["assunto"] == "subscription_preapproval":
                    novo = _assinatura(db, q, item["recurso"], consultar)
                else:
                    novo = _pagamento(
                        db,
                        q,
                        item["assunto"],
                        item["recurso"],
                        consultar,
                        item["assinatura_esperada"],
                    )
                resultado = "aplicado" if novo else "repetido"
        except (ValueError, psycopg.IntegrityError, OverflowError) as exc:
            # Apenas códigos internos. Nunca gravar corpo, headers ou mensagem da API.
            motivo = type(exc).__name__
            if isinstance(exc, mp.Conciliar) and str(exc) in (
                "primeira cobrança",
                "agenda divergente",
                "consulta não confirmada",
                "vínculo",
                "pagador",
                "valor",
                "competência",
                "pagamento",
                "captura",
                "referência ou moeda",
                "cancelamento sem contrato",
                "estado",
                "aguardar autorização",
                "reserva",
            ):
                motivo = str(exc)
            resultado = "pendente" if n < 5 else "revisar"
        q.execute(
            """UPDATE cp045_fin.caixa SET tentativas=%s,estado=%s,motivo=%s,
           proxima=clock_timestamp()+%s*interval '1 second' WHERE chave=%s""",
            (n, resultado, motivo, 30 * 2 ** (n - 1), item["chave"]),
        )
        q.execute(
            "INSERT INTO cp045_fin.processamento(chave,tentativa,resultado,motivo) VALUES (%s,%s,%s,%s)",
            (item["chave"], n, resultado, motivo),
        )
        return resultado
