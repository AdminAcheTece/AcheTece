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
migrator=$PGUSER
if [[ ${CP045_PROFILE:-super} != super ]]; then
    migrator=cp045_ci_migrator
    psql -X -v ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE cp045_ci_migrator LOGIN NOSUPERUSER CREATEROLE PASSWORD 'postgres';
ALTER DATABASE achetece_cp045_ci OWNER TO cp045_ci_migrator;
ALTER TABLE public.empresa OWNER TO cp045_ci_migrator;
SQL
fi
migrate() {
    psql -X -v ON_ERROR_STOP=1 -U "$migrator" -f "$1"
}
migrate migrations/001_*
psql -X -v ON_ERROR_STOP=1 -f tests/001_*
if [[ ${CP045_PROFILE:-super} == recovery ]]; then
    # Force a genuine unexpected membership, verify atomic rollback, then resume at 002.
    psql -X -v ON_ERROR_STOP=1 -c 'CREATE ROLE cp045_owner NOLOGIN NOINHERIT; GRANT cp045_owner TO achetece_ci_app'
    if failure=$(migrate migrations/002_* 2>&1); then exit 1; fi
    grep -F 'memberships require manual reconciliation' <<<"$failure"
    psql -X -v ON_ERROR_STOP=1 <<'SQL'
DO $$ BEGIN
    IF to_regrole('cp045_operador') IS NOT NULL
       OR (SELECT count(*) FROM public.cp045_schema_migrations) <> 1
       OR NOT pg_has_role('achetece_ci_app','cp045_owner','MEMBER') THEN
        RAISE EXCEPTION 'Unexpected state after failed 002';
    END IF;
END $$;
-- Remove only the synthetic conflict introduced by this test.
DROP ROLE cp045_owner;
SQL
fi
migrate migrations/002_*
migrate migrations/003_*
# Verify fresh permissions, then simulate upgrading a previous broad grant.
psql -X -v ON_ERROR_STOP=1 -f tests/004_cp045_empresa.sql \
    -c 'GRANT SELECT ON public.empresa TO cp045_operador'
migrate migrations/004_*
migrate migrations/005_*
migrate migrations/006_*
migrate migrations/007_*
migrate migrations/008_*
PYTHONPATH=".:${PYTHONPATH:-}" PGUSER="$migrator" python tests/finance_cp045.py
psql -X -v ON_ERROR_STOP=1 -f tests/005_cp045_commercial_limits.sql
for script in tests/002_* tests/003_* tests/004_* tests/test_cp043_reservation_expiration.sql; do
    psql -X -v ON_ERROR_STOP=1 -f "$script"
done
# The service uses the same disposable password for both test logins.
psql -X -v ON_ERROR_STOP=1 -c "ALTER ROLE cp045_operador PASSWORD 'postgres'"
PYTHONPATH=".:${PYTHONPATH:-}" python tests/cp045_check_acl.py
CP_CAMPAIGNS_ADMIN_ENABLED=true python tests/test_cp045_real_app.py on
PYTHONPATH=".:${PYTHONPATH:-}" PGUSER="$migrator" python tests/finance_concurrency.py
PYTHONPATH=".:${PYTHONPATH:-}" CP045_ACCESS_HML=true python tests/access_cp045.py
