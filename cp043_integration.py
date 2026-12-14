"""Explicit, fail-closed integration hook for CP-04.3.

Nothing in main.py imports or calls this module. Registration occurs only when
CP_CAMPAIGNS_ADMIN_ENABLED is explicitly True and the supplied app/engine pass
all checks. No payment-provider integration is included.
"""
from __future__ import annotations

from typing import Any

from cp043_campaign_repository import CampaignRepository


def register_campaign_admin(
    app: Any,
    engine: Any,
    *,
    is_admin,
    csrf_token,
    validate_csrf,
    actor,
):
    """Register the campaign API only after explicit opt-in and safety checks.

    Returns None without side effects by default. This function is a prepared
    integration seam; it is intentionally not invoked by the current app.
    """
    if app.config.get("CP_CAMPAIGNS_ADMIN_ENABLED") is not True:
        return None

    if app.config.get("CP_ADMIN_LOGIN_CSRF_READY") is not True:
        raise RuntimeError("Login administrativo ainda não possui proteção CSRF homologada.")

    secret = app.config.get("SECRET_KEY")
    if not isinstance(secret, str) or len(secret) < 32 or secret == "dev-key-unsafe":
        raise RuntimeError("Chave de sessão forte obrigatória para habilitar campanhas.")

    dialect = getattr(getattr(engine, "dialect", None), "name", None)
    if dialect != "postgresql":
        raise RuntimeError("Campanhas administrativas exigem PostgreSQL.")

    if not all(callable(fn) for fn in (is_admin, csrf_token, validate_csrf, actor)):
        raise RuntimeError("Helpers de autenticação administrativa incompletos.")

    if "cp_admin_api" in getattr(app, "blueprints", {}):
        raise RuntimeError("Blueprint administrativo já registrado.")

    from cp042c_security.cp_admin_security import make_campaign_admin_api

    repository = CampaignRepository(engine)
    blueprint = make_campaign_admin_api(
        is_admin=is_admin,
        csrf_token=csrf_token,
        validate_csrf=validate_csrf,
        actor=actor,
        list_campaigns=repository.list_campaigns,
        save_campaign=repository.save_campaign,
        transition_campaign=repository.transition_campaign,
        export_csv=repository.export_csv,
    )

    previous_api_flag = app.config.get("CP_ADMIN_API_ENABLED")
    app.config["CP_ADMIN_API_ENABLED"] = True
    try:
        app.register_blueprint(blueprint)
    except Exception:
        if previous_api_flag is None:
            app.config.pop("CP_ADMIN_API_ENABLED", None)
        else:
            app.config["CP_ADMIN_API_ENABLED"] = previous_api_flag
        raise
    return repository
