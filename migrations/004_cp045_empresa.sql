-- Upgrade existing CP045 installations without changing shared ACLs.
BEGIN;
REVOKE ALL ON TABLE public.empresa FROM cp045_operador;
GRANT SELECT (id, nome, apelido) ON public.empresa TO cp045_operador;

DO $$
BEGIN
    IF has_table_privilege('cp045_operador', 'public.empresa', 'SELECT')
       OR has_any_column_privilege('cp045_operador', 'public.empresa', 'UPDATE,INSERT,REFERENCES')
       OR EXISTS (
           SELECT FROM pg_attribute
           WHERE attrelid = 'public.empresa'::regclass AND attnum > 0 AND NOT attisdropped
             AND has_column_privilege('cp045_operador', attrelid, attnum, 'SELECT')
                 <> (attname IN ('id','nome','apelido'))
       ) THEN
        RAISE EXCEPTION 'Unexpected effective privileges on empresa. Review shared grants.';
    END IF;
END $$;
COMMIT;
