import os
from threading import Thread


def post_worker_init(worker):
    if os.getenv("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80":
        from cp045_731 import rotina
        from main import app

        if "cp045_731" in app.extensions:
            Thread(
                target=rotina, args=(app, app.extensions["cp045_731"]), daemon=True
            ).start()
