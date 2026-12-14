"""Check the startup gate against committed grants in the disposable CI database."""
import os
from sqlalchemy import create_engine, text
from cp045_admin import create_campaign_engine, validate_production_config

if os.environ["PGDATABASE"] != "achetece_cp045_ci" or os.environ["PGHOST"] != "127.0.0.1":
    raise RuntimeError("Disposable CI database required")

admin = create_engine(os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://"))
operator = create_campaign_engine()
validate_production_config(operator)
for privilege in ("SELECT (email)", "SELECT", "UPDATE (nome)"):
    with admin.begin() as conn:
        conn.execute(text(f"GRANT {privilege} ON public.empresa TO cp045_operador"))
    try:
        validate_production_config(operator)
    except RuntimeError as exc:
        if "can_read_companies" not in str(exc):
            raise
    else:
        raise AssertionError(f"Startup accepted {privilege}")
    finally:
        with admin.begin() as conn:
            conn.execute(text(f"REVOKE {privilege} ON public.empresa FROM cp045_operador"))
            conn.execute(text("GRANT SELECT (id, nome, apelido) ON public.empresa TO cp045_operador"))
    validate_production_config(operator)
