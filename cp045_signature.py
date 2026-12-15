"""Validação comum ao receptor de teste e ao consumidor CP045."""

import hashlib
import hmac
import re
import time

ASSUNTOS = frozenset(
    ("subscription_preapproval", "subscription_authorized_payment", "payment")
)


class AssinaturaInvalida(ValueError):
    pass


def autenticar(segredo, assinatura, pedido, recurso):
    if not isinstance(segredo, bytes) or len(segredo) < 16:
        raise AssinaturaInvalida("config")
    for campo in (pedido, recurso):
        if not isinstance(campo, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,100}", campo
        ):
            raise AssinaturaInvalida("formato_id")
    if not isinstance(assinatura, str) or len(assinatura) > 160:
        raise AssinaturaInvalida("cabecalho")
    partes = {}
    for parte in assinatura.split(","):
        k, _, v = parte.strip().partition("=")
        if k not in ("ts", "v1") or k in partes:
            raise AssinaturaInvalida("partes")
        partes[k] = v
    ts = partes.get("ts", "")
    digest = partes.get("v1", "").lower()
    if not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", ts) or not re.fullmatch(
        "[0-9a-f]{64}", digest
    ):
        raise AssinaturaInvalida("formato")
    instante = int(ts) / (1000 if len(ts) == 13 else 1)
    if abs(time.time() - instante) > 300:
        raise AssinaturaInvalida("relogio")
    manifesto = f"id:{recurso.lower()};request-id:{pedido};ts:{ts};"
    esperado = hmac.new(segredo, manifesto.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, digest):
        raise AssinaturaInvalida("hmac")
    return hashlib.sha256(pedido.encode()).hexdigest()


def validar_entrega(request, segredo, *, simulador=False):
    ids = request.args.getlist("data.id")
    if len(ids) != 1:
        raise AssinaturaInvalida("query")
    recurso = ids[0].lower()
    chave = autenticar(
        segredo,
        request.headers.get("X-Signature"),
        request.headers.get("X-Request-Id"),
        recurso,
    )
    if request.content_length is None or request.content_length > 16384:
        raise OverflowError
    msg = request.get_json(silent=True)
    if not isinstance(msg, dict) or not isinstance(msg.get("data"), dict):
        raise ValueError  # noqa: TRY004 - mensagem HTTP malformada
    assunto = msg.get("type")
    # Somente o observador sem efeitos aceita a amostra v8 sem live_mode.
    amostra = (
        simulador
        and msg.get("live_mode", False) is False
        and recurso == "123456"
        and assunto == "subscription_preapproval"
        and msg.get("entity") == "preapproval"
        and msg.get("version") in (8, "8")
        and msg.get("action") == "updated"
    )
    # O simulador agrupa planos e assinaturas sob outro tópico na URL.
    topicos = request.args.getlist("type")
    divergencia_simulada = amostra and topicos == ["subscription_authorized_payment"]
    if (
        not isinstance(assunto, str)
        or assunto not in ASSUNTOS
        or (msg.get("live_mode") is not False and not amostra)
        or str(msg["data"].get("id") or "").lower() != recurso
        or (topicos not in ([], [assunto]) and not divergencia_simulada)
    ):
        raise ValueError
    return chave, ("simulacao_v8" if amostra else assunto), recurso
