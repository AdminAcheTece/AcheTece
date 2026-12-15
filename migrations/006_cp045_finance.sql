-- Estrutura isolada. Nenhuma permissão de operação financeira para o painel.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog;
LOCK TABLE public.campanhas_adesoes IN SHARE ROW EXCLUSIVE MODE;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM public.cp045_schema_migrations WHERE version='005_cp045_commercial_limits')
 OR EXISTS (SELECT FROM public.campanhas_adesoes WHERE confirmada_em IS NOT NULL
            OR status IN ('reservada','aguardando_provedor','reconciliacao'))
 THEN RAISE EXCEPTION 'Revisar versao, reservas e historico antes da migracao financeira'; END IF;
END $$;
CREATE UNIQUE INDEX cp045_cnpj_global ON public.campanhas_adesoes(cnpj)
 WHERE confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao');
CREATE SCHEMA cp045_fin;
REVOKE ALL ON SCHEMA cp045_fin FROM PUBLIC, cp045_operador;
SET LOCAL search_path=cp045_fin,pg_catalog;
-- Ausência de histórico validado não comprova elegibilidade.
CREATE TABLE elegibilidade (
 cnpj text PRIMARY KEY CHECK(cnpj ~ '^[A-Z0-9]{12}[0-9]{2}$'),
 empresa_id integer NOT NULL CHECK(empresa_id>0),
 ja_pagou boolean NOT NULL, ja_usou boolean NOT NULL,
 verificada_em timestamptz NOT NULL, valida_ate timestamptz NOT NULL,
 CHECK(valida_ate>verificada_em)
);
CREATE TABLE contrato (
 adesao bigint PRIMARY KEY REFERENCES public.campanhas_adesoes(id),
 assinatura text NOT NULL UNIQUE CHECK(btrim(assinatura)<>''),
 inicio timestamptz NOT NULL, fim_gratis timestamptz NOT NULL CHECK(fim_gratis>inicio),
 centavos integer NOT NULL CHECK(centavos BETWEEN 1 AND 9999999),
 aceite text NOT NULL CHECK(btrim(aceite)<>'')
);
CREATE TABLE evento (
 chave text PRIMARY KEY CHECK(btrim(chave)<>''),
 adesao bigint NOT NULL REFERENCES contrato,
 ciclo integer NOT NULL CHECK(ciclo>=0),
 tipo text NOT NULL CHECK(tipo IN ('autorizada','recusada','aprovada','cancelada','estornada','contestada')),
 instante timestamptz NOT NULL, registrado_em timestamptz NOT NULL DEFAULT clock_timestamp(),
 pagamento text CHECK(btrim(pagamento)<>''), centavos integer CHECK(centavos>0),
 CHECK((tipo IN ('autorizada','cancelada') AND pagamento IS NULL AND centavos IS NULL AND ciclo=0)
 OR (tipo NOT IN ('autorizada','cancelada') AND pagamento IS NOT NULL AND centavos IS NOT NULL AND ciclo>0))
);
CREATE UNIQUE INDEX cp045_unica_aprovacao ON evento(adesao,ciclo) WHERE tipo='aprovada';
CREATE UNIQUE INDEX cp045_unica_transicao ON evento(pagamento,tipo) WHERE pagamento IS NOT NULL;
CREATE UNIQUE INDEX cp045_unico_marco ON evento(adesao,tipo) WHERE ciclo=0;
CREATE TABLE tentativa (
 pagamento text PRIMARY KEY, adesao bigint NOT NULL REFERENCES contrato,
 ciclo integer NOT NULL CHECK(ciclo>0), UNIQUE(pagamento,adesao,ciclo)
);
ALTER TABLE evento ADD FOREIGN KEY(pagamento,adesao,ciclo) REFERENCES tentativa(pagamento,adesao,ciclo);
-- Cada reentrega com identificador diferente aponta para o fato original.
CREATE TABLE entrega (
 chave text PRIMARY KEY CHECK(btrim(chave)<>''),
 evento text NOT NULL REFERENCES evento(chave),
 recebido_em timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE aviso (
 adesao bigint NOT NULL REFERENCES contrato, ciclo integer NOT NULL CHECK(ciclo>=0),
 tipo text NOT NULL CHECK(tipo IN ('adesao','fim_15','fim_7','primeira_1','aprovacao','recusa',
 'suspensao_1','suspensao','regularizacao','cancelamento_5','cancelamento')),
 programado timestamptz NOT NULL,
 estado text NOT NULL DEFAULT 'pendente' CHECK(estado IN ('pendente','cancelado','enviado')),
 enviado_em timestamptz, CHECK((estado='enviado')=(enviado_em IS NOT NULL)),
 PRIMARY KEY(adesao,ciclo,tipo)
);
CREATE INDEX cp045_avisos_pendentes ON aviso(programado) WHERE estado='pendente';
-- Pendências derivadas do histórico, sem presumir êxito no provedor.
CREATE VIEW cancelamentos AS
SELECT r.adesao,r.ciclo,
       ((min(r.instante) AT TIME ZONE 'America/Sao_Paulo') + interval '30 days')
         AT TIME ZONE 'America/Sao_Paulo' AS solicitar_em
FROM evento r WHERE r.tipo='recusada'
 AND NOT EXISTS (SELECT FROM evento e WHERE e.adesao=r.adesao AND
       (e.tipo IN ('cancelada','estornada','contestada') OR
        (e.tipo='aprovada' AND e.ciclo=r.ciclo)))
GROUP BY r.adesao,r.ciclo;
CREATE FUNCTION imutavel() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN RAISE EXCEPTION 'Registro financeiro imutavel'; END $$;
CREATE TRIGGER preservar_evento BEFORE UPDATE OR DELETE ON evento FOR EACH ROW EXECUTE FUNCTION imutavel();
CREATE TRIGGER preservar_contrato BEFORE UPDATE OR DELETE ON contrato FOR EACH ROW EXECUTE FUNCTION imutavel();
CREATE TRIGGER preservar_tentativa BEFORE UPDATE OR DELETE ON tentativa FOR EACH ROW EXECUTE FUNCTION imutavel();
CREATE TRIGGER preservar_entrega BEFORE UPDATE OR DELETE ON entrega FOR EACH ROW EXECUTE FUNCTION imutavel();
CREATE TRIGGER truncar_entrega BEFORE TRUNCATE ON entrega EXECUTE FUNCTION imutavel();
CREATE TRIGGER truncar_evento BEFORE TRUNCATE ON evento EXECUTE FUNCTION imutavel();
CREATE TRIGGER truncar_contrato BEFORE TRUNCATE ON contrato EXECUTE FUNCTION imutavel();
CREATE TRIGGER truncar_tentativa BEFORE TRUNCATE ON tentativa EXECUTE FUNCTION imutavel();
REVOKE ALL ON FUNCTION imutavel() FROM PUBLIC, cp045_operador;
REVOKE ALL ON ALL TABLES IN SCHEMA cp045_fin FROM PUBLIC, cp045_operador;
DO $$ BEGIN
 IF has_schema_privilege('cp045_operador','cp045_fin','USAGE,CREATE')
 OR EXISTS (SELECT FROM pg_class WHERE relnamespace='cp045_fin'::regnamespace
    AND relkind IN ('r','v') AND (has_table_privilege('cp045_operador',oid,
       'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
       OR has_any_column_privilege('cp045_operador',oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 THEN RAISE EXCEPTION 'Privilegios financeiros indevidos para cp045_operador'; END IF;
END $$;
INSERT INTO public.cp045_schema_migrations(version,description)
 VALUES ('006_cp045_finance','Contrato, eventos financeiros e avisos CP045');
COMMIT;
