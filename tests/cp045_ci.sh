#!/usr/bin/env bash
set -euo pipefail
# Only run against the disposable GitHub Actions service.
[[ "$PGHOST" == 127.0.0.1 && "$PGDATABASE" == achetece_cp045_ci ]]
export ED01_HOMOLOGACAO=true CP045_CONNECTION_MODE=loopback-test
export DATABASE_URL="postgresql://$PGUSER@$PGHOST:$PGPORT/$PGDATABASE"
export CP045_DATABASE_URL="postgresql://cp045_operador@$PGHOST:$PGPORT/$PGDATABASE"
export CP045_EXPECTED_DATABASE="$PGDATABASE" ADMIN_EMAIL=admin@example.test
export CP045_TEST_PASSWORD=testing
SECRET_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')
ADMIN_PASSWORD_HASH=$(python -c 'from werkzeug.security import generate_password_hash; print(generate_password_hash("testing"))')
export SECRET_KEY ADMIN_PASSWORD_HASH

for suite in cp043_integration_gate cp043_repository cp045_production_gate cp045_app_integration_contract; do
    python -m unittest discover -s tests -p "test_$suite.py" -v
done
python tests/test_cp043_login_csrf.py main.py templates/admin_login.html
CP_CAMPAIGNS_ADMIN_ENABLED=false python tests/test_cp045_real_app.py off
psql -X -v ON_ERROR_STOP=1 -c 'CREATE ROLE achetece_ci_app NOLOGIN'
for script in migrations/001_* tests/001_* migrations/002_* migrations/003_*; do
    psql -X -v ON_ERROR_STOP=1 -f "$script"
done
# Verify fresh permissions, then simulate upgrading a previous broad grant.
psql -X -v ON_ERROR_STOP=1 -f tests/004_cp045_empresa.sql \
    -c 'GRANT SELECT ON public.empresa TO cp045_operador'
for script in migrations/004_* tests/002_* tests/003_* tests/004_* tests/test_cp043_reservation_expiration.sql; do
    psql -X -v ON_ERROR_STOP=1 -f "$script"
done
# The service uses the same disposable password for both test logins.
psql -X -v ON_ERROR_STOP=1 -c "ALTER ROLE cp045_operador PASSWORD 'postgres'"
PYTHONPATH=".:${PYTHONPATH:-}" python tests/cp045_check_acl.py
CP_CAMPAIGNS_ADMIN_ENABLED=true python tests/test_cp045_real_app.py on
