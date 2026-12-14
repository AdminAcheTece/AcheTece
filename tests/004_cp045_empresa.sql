BEGIN;
ALTER TABLE public.empresa ADD COLUMN cp045_future_private text;
SET LOCAL ROLE cp045_operador;
SELECT id, nome, apelido FROM public.empresa LIMIT 0;
DO $$
DECLARE col text;
BEGIN
    FOREACH col IN ARRAY ARRAY['senha','email','cp045_future_private'] LOOP
        BEGIN
            EXECUTE format('SELECT %I FROM public.empresa LIMIT 0', col);
            RAISE EXCEPTION 'Unexpected access to empresa.%', col;
        EXCEPTION WHEN insufficient_privilege THEN NULL;
        END;
    END LOOP;
END $$;
ROLLBACK;
