"""Executar em cluster local descartável sem credenciais externas."""

import os, time, hmac
from types import SimpleNamespace
from flask import Flask
from sqlalchemy import create_engine
from cp045_recibos import preparar, amostra

app = Flask(__name__)
app.view_functions["cp045_simulacao"] = lambda: None
db = SimpleNamespace(
    engine=create_engine(
        "postgresql+psycopg://127.0.0.1:56579/achetece_release_v1_test"
    )
)
preparar(app, db)
preparar(app, db)
key = "local-test-secret-729"
os.environ["CP045_HML_WEBHOOK_SECRET"] = key
ts = int(time.time())
sig = hmac.digest(
    key.encode(), f"id:123456;request-id:abc;ts:{ts};".encode(), "sha256"
).hex()
headers = {"X-Request-Id": "abc", "X-Signature": f"ts={ts},v1={sig}"}
url = "/webhook?data.id=123456&type=subscription_authorized_payment"
body = dict(
    action="updated",
    entity="preapproval",
    type="subscription_preapproval",
    version=8,
    data={"id": "123456"},
)
for h, b, expected in [
    ({}, body, 401),
    (headers, dict(body, live_mode=True), 400),
    (headers, body, 200),
    (headers, body, 200),
]:
    with app.test_request_context(url, method="POST", json=b, headers=h):
        assert amostra(db)[1] == expected
with db.engine.connect() as c:
    assert c.exec_driver_sql("select count(*) from cp045_hml.recibos").scalar() == 1
