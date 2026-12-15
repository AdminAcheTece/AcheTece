"""Conferir exclusivamente o ensaio de 15/12. Nenhuma escrita no provedor."""

import cp045_finance as fin
import cp045_mp_hml as mp
from cp045_730 import exigir
from cp045_vendedor import Vendedor


def conferir(c):
    r = c.execute("""SELECT e.sid,p.mp_plano_id,i.conta,i.aplicativo,i.pagador,a.criado_em,a.reserva_expira_em,
    EXISTS(SELECT FROM cp045_fin.contrato f WHERE f.adesao=e.adesao)
    FROM cp045_hml.ensaio e JOIN cp045_fin.intencao i USING(adesao)
    JOIN public.campanhas_adesoes a ON a.id=e.adesao JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
    WHERE e.sid IS NOT NULL AND a.criado_em BETWEEN '2026-12-15 18:57:00+00' AND '2026-12-15 18:58:00+00'""").fetchone()
    if not r:
        return
    sid, pid, conta, app, buyer, start, end, contrato = r
    v = Vendedor()
    exigir((conta, buyer) == (v.conta, v.comprador))
    s = v("preapproval", sid)
    exigir(
        s["id"] == sid
        and s["preapproval_plan_id"] == pid
        and s["application_id"] == app
        and s["payer_id"] == buyer
        and s["collector_id"] == conta
        and start <= mp.data(s["date_created"]) < end
    )
    print(
        "CP045HML732 contrato",
        contrato,
        "autorizada",
        s["status"] == "authorized",
        "cancelada",
        s["status"] in ("cancelled", "canceled"),
        flush=True,
    )
    if s.get("next_payment_date"):
        prox = mp.data(s["next_payment_date"])
        ok = fin.prazo_180(mp.data(s["date_created"]), prox)
        print(
            "CP045HML732 prazo180",
            ok,
            "janeiro15",
            prox.astimezone(fin.BR).date().isoformat() == "2027-01-15",
            flush=True,
        )
        if not ok and not contrato:
            c.execute(
                "UPDATE cp045_hml.ensaio SET revisao=true WHERE sid=%s AND NOT revisao",
                (sid,),
            )
    print(
        "CP045HML732 resumo37",
        (s.get("summarized") or {}).get("charged_amount") == 37,
        flush=True,
    )
    try:
        extrato = v._ler(
            "v1/payments/search",
            range="date_created",
            begin_date="2026-12-15T19:19:00.000Z",
            end_date="NOW",
            limit=50,
        )
        for item in extrato["results"][:5]:
            x = v("v1/payments", str(item["id"]))
            if x.get("collector_id") != conta:
                continue
            vinculo = (
                x.get("preapproval_id")
                or (x.get("metadata") or {}).get("preapproval_id")
                or x.get("subscription_id")
            )
            print(
                "CP045HML732 extrato teste",
                x.get("live_mode") is False,
                "live",
                x.get("live_mode") is True,
                "aprovado",
                x.get("status") == "approved",
                "brl37",
                x.get("currency_id") == "BRL" and x.get("transaction_amount") == 37,
                "comprador",
                str((x.get("payer") or {}).get("id")) == str(buyer),
                "vinculo",
                vinculo == sid,
                "estornado",
                x.get("transaction_amount_refunded") == 37,
                flush=True,
            )
    except (ValueError, TypeError, KeyError):
        print("CP045HML732 extrato_incompleto", flush=True)
    page = v._ler("authorized_payments/search", preapproval_id=sid)
    print("CP045HML732 faturas", len(page["results"]), flush=True)
    for item in page["results"][:3]:
        f = v("authorized_payments", str(item["id"]))
        exigir(f["preapproval_id"] == sid)
        pg = v("v1/payments", str(f["payment"]["id"]))
        exigir(str(pg["id"]) == str(f["payment"]["id"]) and pg["collector_id"] == conta)
        print(
            "CP045HML732 teste",
            pg.get("live_mode") is False,
            "live",
            pg.get("live_mode") is True,
            "aprovado",
            pg.get("status") == "approved",
            "brl37",
            pg.get("currency_id") == "BRL" and pg.get("transaction_amount") == 37,
            "pagador",
            str((pg.get("payer") or {}).get("id")) == str(buyer),
            "estornado",
            pg.get("transaction_amount_refunded") == 37,
            flush=True,
        )
