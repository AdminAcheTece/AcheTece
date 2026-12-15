"""Operação única autorizada para a adesão divergente de 15/12/2026."""

import requests

import cp045_finance as fin
import cp045_mp_hml as mp
from cp045_730 import exigir
from cp045_vendedor import Vendedor


def cancelar(c):
    with c.transaction():
        exigir(c.execute("SELECT pg_try_advisory_xact_lock(450735)").fetchone()[0])
        r = c.execute("""SELECT e.sid,p.mp_plano_id,i.conta,i.aplicativo,i.pagador,a.criado_em,a.reserva_expira_em
        FROM cp045_hml.ensaio e JOIN cp045_fin.intencao i USING(adesao)
        JOIN public.campanhas_adesoes a ON a.id=e.adesao JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
        WHERE e.revisao AND e.sid IS NOT NULL AND i.aceite='CP045-HML-731-v1-180d-BRL3700'
        AND a.criado_em BETWEEN '2026-12-15 18:57:00+00' AND '2026-12-15 18:58:00+00'
        AND NOT EXISTS(SELECT FROM cp045_fin.contrato f WHERE f.adesao=e.adesao)""").fetchone()
        exigir(r)
        sid, pid, conta, app, buyer, start, end = r
        mp.identificador(sid)
        v = Vendedor()
        exigir((conta, buyer) == (v.conta, v.comprador))
        p = v("preapproval_plan", pid)
        v.validar_plano(p)
        exigir(p["id"] == pid and p["application_id"] == app)

        def ler():
            s = v("preapproval", sid)
            exigir(
                s["id"] == sid
                and s["preapproval_plan_id"] == pid
                and s["application_id"] == app
                and s["payer_id"] == buyer
                and s["collector_id"] == conta
                and start <= mp.data(s["date_created"]) < end
            )
            return s

        s = ler()
        if s["status"] in ("cancelled", "canceled"):
            print("CP045HML732 ja_cancelada", flush=True)
            return
        mp.validar(s, sid, "authorized", conta, app, 3700)
        exigir(
            mp.data(s["next_payment_date"]).astimezone(fin.BR).date().isoformat()
            == "2027-01-15"
        )
        itens = v._ler("authorized_payments/search", preapproval_id=sid)["results"]
        exigir(len(itens) == 1)
        f = v("authorized_payments", str(itens[0]["id"]))
        exigir(f["preapproval_id"] == sid)
        pg = v("v1/payments", str(f["payment"]["id"]))
        exigir(
            str(pg["id"]) == str(f["payment"]["id"])
            and pg["collector_id"] == conta
            and str(pg["payer"]["id"]) == str(buyer)
            and pg["currency_id"] == "BRL"
            and pg["transaction_amount"] == 37
            and pg["status"] == "approved"
        )
        exigir(ler()["status"] == "authorized")
        with requests.Session() as sess:
            sess.trust_env = False
            try:
                resp = sess.put(
                    "https://api.mercadopago.com/preapproval/" + sid,
                    headers={"Authorization": "Bearer " + v.token},
                    json={"status": "cancelled"},
                    allow_redirects=False,
                    timeout=(3, 8),
                )
                print("CP045HML732 cancelamento_http", resp.status_code, flush=True)
            except requests.RequestException:
                print("CP045HML732 resposta_incerta", flush=True)
        print(
            "CP045HML732 cancelamento_confirmado",
            ler()["status"] in ("cancelled", "canceled"),
            flush=True,
        )
