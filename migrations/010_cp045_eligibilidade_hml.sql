-- Experimental only; preserves 001-009. No financial calls.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog,public,pg_temp;
DO $$ BEGIN
 IF current_database()<>'achetece_cp045_737c'
 OR NOT EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version='009_cp045_individual_hml')
 OR EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version LIKE '010_%')
 THEN RAISE EXCEPTION '010 restrita ao banco descartavel e versao 009'; END IF;
END $$;
LOCK TABLE public.campanhas_adesoes,cp045_fin.intencao,cp045_fin.individual_termos IN SHARE ROW EXCLUSIVE MODE;
-- CNPJ global already protected by migration 006. Never silently resolve duplicates.
CREATE UNIQUE INDEX cp045_empresa_global ON public.campanhas_adesoes(empresa_id)
 WHERE confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao');
CREATE TABLE cp045_fin.pagador_guard (
 pagador bigint PRIMARY KEY CHECK(pagador>0),
 adesao bigint NOT NULL UNIQUE REFERENCES public.campanhas_adesoes(id),
 modalidade text NOT NULL CHECK(modalidade IN ('compartilhada','individual'))
);
-- Individual accepted terms remain permanently reserved (conservative policy 009).
INSERT INTO cp045_fin.pagador_guard
 SELECT t.pagador,t.adesao,'individual' FROM cp045_fin.individual_termos t;
INSERT INTO cp045_fin.pagador_guard
 SELECT i.pagador,i.adesao,'compartilhada' FROM cp045_fin.intencao i
 JOIN public.campanhas_adesoes a ON a.id=i.adesao
 WHERE a.confirmada_em IS NOT NULL OR a.status IN ('reservada','aguardando_provedor','reconciliacao');

CREATE FUNCTION cp045_fin.validar_reserva_738() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE e cp045_fin.elegibilidade%ROWTYPE;
BEGIN
 PERFORM pg_advisory_xact_lock(450732,NEW.empresa_id);
 SELECT * INTO e FROM cp045_fin.elegibilidade WHERE cnpj=NEW.cnpj AND empresa_id=NEW.empresa_id FOR UPDATE;
 IF NOT FOUND OR e.ja_pagou OR e.ja_usou OR e.verificada_em>clock_timestamp()
 OR e.valida_ate<=clock_timestamp() OR EXISTS(
   SELECT 1 FROM cp045_fin.elegibilidade h WHERE h.empresa_id=NEW.empresa_id AND h.cnpj<>NEW.cnpj AND (h.ja_pagou OR h.ja_usou))
 THEN RAISE EXCEPTION 'historico local impeditivo' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER cp_eligibilidade_738 BEFORE INSERT ON public.campanhas_adesoes
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.validar_reserva_738();

CREATE FUNCTION cp045_fin.claim_pagador_738() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE a public.campanhas_adesoes%ROWTYPE; modo text; e cp045_fin.elegibilidade%ROWTYPE;
BEGIN
 SELECT * INTO a FROM public.campanhas_adesoes WHERE id=NEW.adesao FOR UPDATE;
 SELECT modalidade INTO modo FROM public.campanhas_promocionais WHERE id=a.campanha_id;
 IF (TG_TABLE_NAME='intencao' AND (modo IS DISTINCT FROM 'compartilhada' OR a.status<>'aguardando_provedor'))
 OR (TG_TABLE_NAME='individual_termos' AND (modo IS DISTINCT FROM 'individual' OR a.status<>'reservada'))
 OR a.reserva_expira_em<=clock_timestamp()
 THEN RAISE EXCEPTION 'intencao ou aceite fora da modalidade ou prazo' USING ERRCODE='23514'; END IF;
 SELECT * INTO e FROM cp045_fin.elegibilidade WHERE cnpj=a.cnpj AND empresa_id=a.empresa_id FOR UPDATE;
 IF NOT FOUND OR e.ja_pagou OR e.ja_usou OR e.verificada_em>clock_timestamp()
 OR e.valida_ate<=clock_timestamp() OR EXISTS(
 SELECT 1 FROM cp045_fin.elegibilidade h WHERE h.empresa_id=a.empresa_id AND h.cnpj<>a.cnpj AND (h.ja_pagou OR h.ja_usou))
 THEN RAISE EXCEPTION 'historico local impeditivo' USING ERRCODE='23514'; END IF;
 -- Unique key is the final cross-mode arbitration, even with concurrent snapshots.
 INSERT INTO cp045_fin.pagador_guard(pagador,adesao,modalidade) VALUES(NEW.pagador,NEW.adesao,modo);
 RETURN NEW;
END $$;
CREATE TRIGGER claim_pagador_738 AFTER INSERT ON cp045_fin.intencao
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.claim_pagador_738();
CREATE TRIGGER claim_pagador_738 AFTER INSERT ON cp045_fin.individual_termos
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.claim_pagador_738();

CREATE FUNCTION cp045_fin.release_pagador_738() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 -- Existing adhesion trigger already requires provider closure evidence for reconciliation.
 IF NEW.status IN ('expirada','rejeitada') AND NEW.confirmada_em IS NULL
 THEN DELETE FROM cp045_fin.pagador_guard WHERE adesao=NEW.id AND modalidade='compartilhada'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER release_pagador_738 AFTER UPDATE OF status ON public.campanhas_adesoes
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.release_pagador_738();
REVOKE ALL ON cp045_fin.pagador_guard FROM PUBLIC,cp045_operador;
REVOKE ALL ON FUNCTION cp045_fin.validar_reserva_738(),cp045_fin.claim_pagador_738(),cp045_fin.release_pagador_738() FROM PUBLIC,cp045_operador;
INSERT INTO public.cp045_schema_migrations(version,description)
 VALUES ('010_cp045_eligibilidade_hml','Unicidade global de empresa e pagador entre modalidades; CI');
COMMIT;
