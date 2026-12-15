"""Último teste do banco descartável. Exercita dois commits concorrentes."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import psycopg

import cp045_finance as f

if __name__ == "__main__":
    if (
        os.getenv("PGHOST") != "127.0.0.1"
        or os.getenv("PGDATABASE") != "achetece_cp045_ci"
    ):
        raise SystemExit("Somente no banco descartável")
    with psycopg.connect("") as db:
        c = db.execute("""INSERT INTO public.campanhas_promocionais
           (nome,limite_vagas,meses_gratis,mensalidade_centavos,status,inicio_em,mp_plano_id)
           VALUES ('Corrida',1,6,3700,'ativa',now(),'simulado') RETURNING id""").fetchone()[
            0
        ]
        db.execute("INSERT INTO public.campanhas_vagas VALUES (%s,1,1)", (c,))
        db.execute("""INSERT INTO cp045_fin.elegibilidade VALUES
           ('11111111000111',1,false,false,now(),now()+interval '1 day')""")
        a = f.reservar(db, c, 1, "11111111000111", "corrida")["id"]
        f.encaminhar(db, a)
        inicio = db.execute("SELECT clock_timestamp()").fetchone()[0]
        f.confirmar(db, a, "assinatura-teste", "v1", "aut-teste", inicio)
    data = f.mes(inicio, 6)
    barreira = Barrier(2, timeout=10)

    def receber(chave):
        with psycopg.connect("") as db:
            db.execute("SET LOCAL lock_timeout='5s'")
            barreira.wait()
            return f.registrar(
                db,
                "assinatura-teste",
                chave,
                "aprovada",
                data,
                ciclo=1,
                pagamento="mp-teste",
                centavos=3700,
            )

    with patch.object(f, "_agora", return_value=data), ThreadPoolExecutor(2) as pool:
        resultados = list(pool.map(receber, ["a", "b"]))
    with psycopg.connect("") as db:
        total = db.execute(
            """SELECT count(*) FROM cp045_fin.aviso WHERE adesao=%s
                         AND tipo='aprovacao'""",
            (a,),
        ).fetchone()[0]
        if sorted(resultados) != [False, True] or total != 1:
            raise RuntimeError("Duplicidade")
    print("CP045_FIN_CONCURRENCY_OK")
