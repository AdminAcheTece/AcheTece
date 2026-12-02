-- GA-01B: migration PostgreSQL. Executar somente apos homologacao e autorizacao.
-- Adicao compativel com a versao anterior; registros existentes continuam NULL.
BEGIN;
ALTER TABLE tear ADD COLUMN IF NOT EXISTS codigo_interno VARCHAR(60);
CREATE UNIQUE INDEX IF NOT EXISTS uq_tear_empresa_codigo_interno
    ON tear (empresa_id, lower(codigo_interno));
COMMIT;
