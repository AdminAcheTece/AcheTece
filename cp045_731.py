"""Um ensaio de contratação com uma malharia fictícia isolada em HML."""

import hashlib
import hmac
import os
import secrets
import time

import psycopg
import requests
from flask import abort, redirect, render_template, request, session

import cp045_finance as fin
import cp045_mp_hml as mp
import cp045_webhooks as wh
from cp045_730 import conectar, exigir, verificar
from cp045_vendedor import Vendedor

EMPRESA = 2147483601
CNPJ = "CP045HMLTEST00"
ACEITE = "CP045-HML-731-v1-180d-BRL3700"
ERROS = (
    ValueError,
    KeyError,
    TypeError,
    psycopg.Error,
    requests.RequestException,
    OverflowError,
)


def preparar(c):
    with c.transaction():
        c.execute("SET LOCAL lock_timeout='3s'; SELECT pg_advisory_xact_lock(450732)")
        c.execute("""CREATE TABLE IF NOT EXISTS cp045_hml.ensaio(
            unico boolean PRIMARY KEY DEFAULT true CHECK(unico),
            adesao bigint UNIQUE NOT NULL REFERENCES cp045_fin.intencao(adesao),
            sid text UNIQUE, revisao boolean NOT NULL DEFAULT false,
            ultima timestamptz, aceito_em timestamptz NOT NULL DEFAULT clock_timestamp())""")
        c.execute("REVOKE ALL ON cp045_hml.ensaio FROM PUBLIC,cp045_operador")
        exigir(
            not c.execute(
                "SELECT EXISTS (SELECT FROM public.empresa WHERE id=%s)", (EMPRESA,)
            ).fetchone()[0]
        )


def contratar(c, v):
    p = v.plano()
    v.validar_plano(p)
    exigir(not v.listar(p["id"]))
    with c.transaction():
        c.execute("SELECT pg_advisory_xact_lock(450732)")
        exigir(
            c.execute(
                "SELECT NOT EXISTS(SELECT FROM cp045_hml.ensaio) AND NOT EXISTS(SELECT FROM public.empresa WHERE id=%s)",
                (EMPRESA,),
            ).fetchone()[0]
        )
        cid = c.execute(
            """INSERT INTO public.campanhas_promocionais
          (nome,limite_vagas,meses_gratis,mensalidade_centavos,status,inicio_em,mp_plano_id)
          VALUES ('CP045 HML 731 • 180 dias',1,6,3700,'ativa',now(),%s) RETURNING id""",
            (p["id"],),
        ).fetchone()[0]
        c.execute("INSERT INTO public.campanhas_vagas VALUES (%s,1,1)", (cid,))
        c.execute(
            "INSERT INTO cp045_fin.elegibilidade VALUES (%s,%s,false,false,now(),now()+interval '31 minutes')",
            (CNPJ, EMPRESA),
        )
        aid = fin.reservar(c, cid, EMPRESA, CNPJ, secrets.token_hex(24))["id"]
        wh.preparar(
            c,
            aid,
            conta=v.conta,
            aplicativo=p["application_id"],
            pagador=v.comprador,
            aceite=ACEITE,
            calendario="dias180",
        )
        c.execute("INSERT INTO cp045_hml.ensaio(adesao) VALUES (%s)", (aid,))
    return p["init_point"]


def retomar(c, v):
    row = c.execute(
        """SELECT p.mp_plano_id,i.conta,i.aplicativo,i.pagador
      FROM cp045_hml.ensaio e JOIN cp045_fin.intencao i USING(adesao)
      JOIN public.campanhas_adesoes a ON a.id=e.adesao JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
      WHERE NOT e.revisao AND e.sid IS NULL AND a.status='aguardando_provedor'
      AND a.reserva_expira_em>clock_timestamp() AND i.aceite=%s""",
        (ACEITE,),
    ).fetchone()
    exigir(row)
    pid, conta, app, comprador = row
    p = v("preapproval_plan", pid)
    v.validar_plano(p)
    exigir(
        (p["id"], v.conta, p["application_id"], v.comprador)
        == (pid, conta, app, comprador)
    )
    exigir(not v.listar(pid))
    exigir(
        c.execute("""SELECT 1 FROM cp045_hml.ensaio e JOIN public.campanhas_adesoes a ON a.id=e.adesao
       WHERE NOT e.revisao AND e.sid IS NULL AND a.status='aguardando_provedor'
       AND a.reserva_expira_em>clock_timestamp()""").fetchone()
    )
    return p["init_point"]


def descobrir(c, v, row):
    aid, pid, inicio, fim, conta, app, comprador, ref = row
    exigir((conta, comprador) == (v.conta, v.comprador))
    p = v("preapproval_plan", pid)
    v.validar_plano(p)
    exigir(p["id"] == pid and p["application_id"] == app)
    itens = [x for x in v.listar(pid) if inicio <= mp.data(x["date_created"]) < fim]
    if not itens:
        print("CP045HML731 reserva_sem_candidata", flush=True)
        return
    if len(itens) != 1:
        c.execute("UPDATE cp045_hml.ensaio SET revisao=true WHERE adesao=%s", (aid,))
        return
    s = itens[0]
    sid = mp.identificador(s["id"])
    print(
        "CP045HML731 candidata",
        s["status"]
        if s["status"] in ("authorized", "cancelled", "canceled", "pending", "paused")
        else "outro",
        flush=True,
    )
    if s["status"] == "pending":
        return
    mp.validar(s, sid, "authorized", conta, app, 3700)
    exigir(
        s["preapproval_plan_id"] == pid
        and s["payer_id"] == comprador
        and s.get("external_reference") in (None, "", ref)
    )
    try:
        exigir(
            fin.prazo_180(
                mp.data(s["date_created"]), mp.data(s.get("next_payment_date"))
            )
        )
        resumo = mp.objeto(s.get("summarized"))
        for campo in (
            "charged_quantity",
            "charged_amount",
            "pending_charge_quantity",
            "pending_charge_amount",
        ):
            mp.valor(resumo.get(campo), 0)
    except ValueError:
        c.execute(
            "UPDATE cp045_hml.ensaio SET sid=%s,revisao=true WHERE adesao=%s AND sid IS NULL",
            (sid, aid),
        )
        print("CP045HML731 gratuidade_nao_comprovada", flush=True)
        return
    with c.transaction():
        exigir(
            c.execute(
                """UPDATE cp045_hml.ensaio SET sid=%s WHERE adesao=%s AND sid IS NULL
            AND NOT revisao AND clock_timestamp()<%s RETURNING adesao""",
                (sid, aid, fim),
            ).fetchone()
        )
        c.execute(
            """INSERT INTO cp045_fin.caixa(chave,assunto,recurso)
          VALUES (%s,'subscription_preapproval',%s)""",
            (hashlib.sha256(("731:" + sid).encode()).hexdigest(), sid),
        )


def ciclo(c, fabrica=Vendedor):
    if not c.execute("SELECT pg_try_advisory_lock(450733)").fetchone()[0]:
        return
    try:
        fin.conciliar_expiradas(c)
        row = c.execute("""SELECT a.id,p.mp_plano_id,a.criado_em,a.reserva_expira_em,
             i.conta,i.aplicativo,i.pagador,a.referencia_externa
             FROM cp045_hml.ensaio e JOIN cp045_fin.intencao i USING(adesao)
             JOIN public.campanhas_adesoes a ON a.id=e.adesao
             JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
             WHERE e.sid IS NULL AND NOT e.revisao AND a.status='aguardando_provedor'""").fetchone()
        sid = c.execute("""SELECT f.assinatura FROM cp045_hml.ensaio e JOIN cp045_fin.contrato f USING(adesao)
            WHERE NOT e.revisao AND (e.ultima IS NULL OR e.ultima<now()-interval '10 minutes')
            AND NOT EXISTS(SELECT FROM cp045_fin.evento x WHERE x.adesao=e.adesao AND tipo='cancelada')""").fetchone()
        pendente = c.execute(
            "SELECT EXISTS(SELECT FROM cp045_fin.caixa WHERE estado='pendente' AND proxima<=now())"
        ).fetchone()[0]
        if not (row or sid or pendente):
            return
        v = fabrica()
        if row:
            descobrir(c, v, row)
        if sid:
            with c.transaction():
                wh.reconciliar(c, sid[0], v)
                c.execute("UPDATE cp045_hml.ensaio SET ultima=now() WHERE sid=%s", sid)
        for _ in range(5):
            resultado = wh.processar(c, v)
            if not resultado:
                break
            print("CP045HML731 fila", resultado, flush=True)
    finally:
        c.execute("SELECT pg_advisory_unlock(450733)")


def rotina(app, db):
    print("CP045HML731 rotina_ativa", flush=True)
    from cp045_cancelar731 import cancelar

    try:
        with app.app_context(), conectar(db.engine) as c:
            cancelar(c)
    except ERROS as exc:
        print("CP045HML732 bloqueado", type(exc).__name__, flush=True)
    while True:
        try:
            with app.app_context(), conectar(db.engine) as c:
                ciclo(c)
        except ERROS as exc:
            print("CP045HML731 pausa", type(exc).__name__, flush=True)
        time.sleep(45)


def _checkout_permitido():
    # Ensaio suspenso após divergência de gratuidade e live_mode.
    return False


def registrar(app, db, limiter):
    if "cp045_webhooks.receber" not in app.view_functions:
        return
    with app.app_context(), conectar(db.engine) as c:
        verificar(c)
        preparar(c)
    print(
        "CP045HML731 convite", len(os.getenv("CP045_HML_CONVITE", "")) >= 32, flush=True
    )
    app.extensions["cp045_731"] = db

    @app.after_request
    def proteger731(response):
        if request.endpoint == "ensaio731":
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.route("/hml/cp045/adesao", methods=["GET", "POST"])
    @limiter.limit("8 per minute", methods=["POST"])
    def ensaio731():
        convite = os.getenv("CP045_HML_CONVITE", "")
        if len(convite) < 32:
            return "Aguardando configuração do convite de homologação.", 503

        def assinatura(nonce):
            return hmac.digest(convite.encode(), nonce.encode(), "sha256").hex()

        if request.method == "POST" and "convite" in request.form:
            if not hmac.compare_digest(
                convite.encode(), request.form["convite"].strip().encode()
            ):
                abort(403)
            session.clear()
            n = secrets.token_hex(16)
            session["731"] = [n, assinatura(n), int(time.time()) + 3600]
            return redirect(request.path, 303)
        n, codigo, ate = session.get("731", ["", "", 0])
        if ate <= time.time() or not hmac.compare_digest(codigo, assinatura(n)):
            return render_template("cp045_731.html", login=True)
        try:
            with conectar(db.engine) as c:
                if request.method == "POST":
                    if not _checkout_permitido():
                        return (
                            "Checkout suspenso para revisão da gratuidade. Não tente outro pagamento.",
                            409,
                        )
                    if request.form.get("retomar") == "sim":
                        return redirect(retomar(c, Vendedor()), 303)
                    if request.form.get("aceite") != ACEITE:
                        abort(400)
                    link = contratar(c, Vendedor())
                    return redirect(link, 303)
                r = c.execute("""SELECT a.status,a.reserva_expira_em,e.revisao,
                    x.estado,x.liberado,x.ate,
                    EXISTS(SELECT FROM cp045_fin.caixa WHERE recurso=e.sid AND estado='revisar'),e.sid IS NULL AND a.reserva_expira_em>clock_timestamp()
                    FROM cp045_hml.ensaio e JOIN public.campanhas_adesoes a ON a.id=e.adesao
                    LEFT JOIN cp045_fin.acessos(now()) x ON x.empresa_id=a.empresa_id""").fetchone()
                return render_template(
                    "cp045_731.html",
                    r=r,
                    aceite=ACEITE,
                    br=fin.BR,
                    suspenso=not _checkout_permitido(),
                )
        except ERROS:
            return (
                "Não foi possível confirmar a operação. Volte à página para consultar a reserva antes de tentar novamente.",
                409,
            )
