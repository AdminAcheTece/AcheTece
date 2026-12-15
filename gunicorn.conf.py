"""Somente na homologação de assinaturas. Sem novas rotas."""

import os


def post_worker_init(worker):
    if os.getenv("RENDER_SERVICE_ID") != "srv-dbpl0qrrjlhs738ajv80":
        return
    try:
        from threading import Thread
        from cp045_hml_check import executar

        with open("/tmp/cp045-hml-726-verificacao", "x"):
            pass
        Thread(target=executar, daemon=True).start()
    except FileExistsError:
        pass
    except Exception:
        print("CP045HML726 verificacao_indisponivel", flush=True)
