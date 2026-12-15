"""Entrada financeira de homologação e consumidor de uma entrega por comando."""

import os

import click
import psycopg

from cp045_730 import conectar, verificar
from cp045_mp_hml import consulta_teste
from cp045_webhooks import criar_blueprint, processar


def integrar(app, db, csrf, limiter):
    if "cp045_simulacao" not in app.view_functions:
        return
    segredo = os.getenv("CP045_HML_WEBHOOK_SECRET", "").strip().encode()
    if len(segredo) < 16:
        print("CP045HML730 sem_chave", flush=True)
        return
    try:
        with app.app_context(), conectar(db.engine) as c:
            verificar(c)
            if not c.execute(
                "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
            ).fetchone()[0]:
                return
            vazio = c.execute("""SELECT NOT EXISTS(SELECT FROM cp045_fin.contrato)
            AND NOT EXISTS(SELECT FROM cp045_fin.caixa)
            AND NOT EXISTS(SELECT FROM public.campanhas_promocionais)
            AND NOT EXISTS(SELECT FROM cp045_fin.evento)""").fetchone()[0]
    except (ValueError, psycopg.Error, RuntimeError):
        print("CP045HML730 indisponivel", flush=True)
        return
    bp = criar_blueprint(
        lambda: conectar(db.engine), segredo, rota="/hml/cp045/financeiro"
    )
    csrf.exempt(bp)
    limiter.limit("30 per minute")(bp)
    app.register_blueprint(bp)
    print("CP045HML730 integrada", "sem_dados" if vazio else "com_dados", flush=True)

    @app.cli.command("cp045-conciliar")
    def consumir():
        """Consulta uma pendência com token de teste dedicado e sem ações remotas de escrita."""
        try:
            consultar = consulta_teste(os.getenv("CP045_HML_ACCESS_TOKEN", "").strip())
            with conectar(db.engine) as c:
                verificar(c)
                resultado = processar(c, consultar)
        except (ValueError, psycopg.Error, RuntimeError):
            raise click.ClickException(
                "Verifique o token de teste dedicado e o banco de homologação."
            ) from None
        click.echo(resultado or "sem pendências")
