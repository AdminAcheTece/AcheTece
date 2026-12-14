SELECT current_database()='achetece_db' AS target_ok,
current_setting('server_version_num')::int>=180000 AS pg18,
(SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()) AS tls,
r.oid=d.datdba AND r.rolcreaterole AND NOT r.rolsuper AS migrator_ok,
has_schema_privilege('public','CREATE') AND has_schema_privilege('public','USAGE') AS schema_ok,
(SELECT relowner=r.oid FROM pg_class WHERE oid='public.empresa'::regclass) AS owns_empresa,
(SELECT count(*)=3 FROM pg_attribute WHERE attrelid='public.empresa'::regclass AND attname IN ('id','nome','apelido') AND NOT attisdropped) AS columns_ok,
NOT EXISTS(SELECT FROM pg_roles WHERE rolname IN ('cp045_owner','cp045_operador')) AS roles_free,
NOT EXISTS(SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND relname ~ '^(campanhas_|cp045_|cp043_|cp_)') AS names_free,
NOT EXISTS(SELECT FROM pg_proc WHERE pronamespace='public'::regnamespace AND proname ~ '^(cp043_|cp_)') AS functions_free,
NOT EXISTS(SELECT FROM pg_locks WHERE relation='public.empresa'::regclass AND NOT granted) AS no_waiters,
NOT EXISTS(SELECT FROM information_schema.column_privileges WHERE table_schema='public' AND table_name='empresa' AND grantee='PUBLIC') AS no_shared_columns,
NOT EXISTS(SELECT FROM pg_namespace n,LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a WHERE nspname='public' AND grantee=0 AND privilege_type='CREATE') AS no_public_create
FROM pg_roles r,pg_database d WHERE rolname=current_user AND datname=current_database();
