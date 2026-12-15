import os


def post_worker_init(worker):
    if os.getenv("RENDER_SERVICE_ID") == "srv-dbpl0qrrjlhs738ajv80":
        from threading import Thread
        from cp045_vendedor import sondar

        Thread(target=sondar, daemon=True).start()
