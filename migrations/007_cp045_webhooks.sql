-- Homologação isolada. Nenhum privilégio adicional para o painel.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM public.cp045_schema_migrations WHERE version='006_cp045_finance')
 THEN RAISE EXCEPTION '006 obrigatoria'; END IF;
END $$;

CREATE TABLE cp045_fin.intencao (
 adesao bigint PRIMARY KEY REFERENCES public.campanhas_adesoes(id),
 conta bigint NOT NULL CHECK(conta>0),
 aplicativo bigint NOT NULL CHECK(aplicativo>0),
 pagador bigint NOT NULL CHECK(pagador>0 AND pagador<>conta),
 aceite text NOT NULL CHECK(length(btrim(aceite)) BETWEEN 1 AND 200),
 calendario text NOT NULL CHECK(calendario IN ('meses','dias180')),
 criado_em timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER proteger_intencao BEFORE UPDATE OR DELETE ON cp045_fin.intencao
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.imutavel();
CREATE TRIGGER proteger_intencao_trunc BEFORE TRUNCATE ON cp045_fin.intencao
 EXECUTE FUNCTION cp045_fin.imutavel();

CREATE TABLE cp045_fin.caixa (
 chave text PRIMARY KEY CHECK(chave ~ '^[0-9a-f]{64}$'),
 assunto text NOT NULL CHECK(assunto IN ('subscription_preapproval','subscription_authorized_payment','payment')),
 recurso text NOT NULL CHECK(recurso ~ '^[a-zA-Z0-9_-]{1,100}$'),
 origem text NOT NULL DEFAULT 'webhook' CHECK(origem IN ('webhook','consulta')),
 assinatura_esperada text REFERENCES cp045_fin.contrato(assinatura),
 CHECK((origem='consulta')=(assinatura_esperada IS NOT NULL)),
 recebido_em timestamptz NOT NULL DEFAULT clock_timestamp(),
 proxima timestamptz NOT NULL DEFAULT clock_timestamp(),
 tentativas integer NOT NULL DEFAULT 0 CHECK(tentativas>=0),
 estado text NOT NULL DEFAULT 'pendente' CHECK(estado IN ('pendente','aplicado','repetido','revisar')),
 motivo text
);
CREATE INDEX cp045_caixa_pendente ON cp045_fin.caixa(proxima,chave) WHERE estado='pendente';
CREATE TABLE cp045_fin.processamento (
 chave text NOT NULL REFERENCES cp045_fin.caixa,
 tentativa integer NOT NULL CHECK(tentativa>0),
 resultado text NOT NULL CHECK(resultado IN ('pendente','aplicado','repetido','revisar')),
 motivo text,
 criado_em timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(chave,tentativa)
);
CREATE TRIGGER proteger_processamento BEFORE UPDATE OR DELETE ON cp045_fin.processamento
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.imutavel();
CREATE TRIGGER proteger_processamento_trunc BEFORE TRUNCATE ON cp045_fin.processamento
 EXECUTE FUNCTION cp045_fin.imutavel();
REVOKE ALL ON cp045_fin.intencao,cp045_fin.caixa,cp045_fin.processamento FROM PUBLIC,cp045_operador;
DO $$ BEGIN
 IF has_schema_privilege('cp045_operador','cp045_fin','USAGE,CREATE')
 OR EXISTS (SELECT FROM pg_class WHERE relnamespace='cp045_fin'::regnamespace AND relkind='r'
 AND (has_table_privilege('cp045_operador',oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
 OR has_any_column_privilege('cp045_operador',oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 THEN RAISE EXCEPTION 'Revisar permissoes'; END IF;
END $$;
INSERT INTO public.cp045_schema_migrations(version,description)
 VALUES ('007_cp045_webhooks','Intencao, notificacoes e historico de processamento CP045');
COMMIT;
