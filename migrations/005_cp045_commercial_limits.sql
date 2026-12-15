-- CP045-PRD.7.21. Enforce limits on all writers, including cp_admin_save.
-- A conflicting row aborts the transaction. Never truncate existing terms.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = pg_catalog;
ALTER TABLE public.campanhas_promocionais
    ADD CONSTRAINT cp045_mensalidade CHECK (mensalidade_centavos BETWEEN 1 AND 9999999),
    ADD CONSTRAINT cp045_vagas CHECK (limite_vagas BETWEEN 1 AND 10000),
    ADD CONSTRAINT cp045_meses CHECK (meses_gratis BETWEEN 1 AND 60);
INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('005_cp045_commercial_limits', 'CP045 - limites de mensalidade, vagas e gratuidade');
COMMIT;
