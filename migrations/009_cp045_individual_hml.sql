-- CP045 7.37E — experimental; NEVER run outside disposable CI.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog,public,pg_temp;
DO $$ BEGIN
 IF current_database()<>'achetece_cp045_737c'
    OR inet_server_addr() IS NULL
    OR NOT EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version='008_cp045_access')
    OR EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version LIKE '009_%')
 THEN RAISE EXCEPTION '009 restrita ao banco descartavel e versao 008'; END IF;
END $$;
ALTER TABLE public.campanhas_promocionais
 ADD COLUMN modalidade text NOT NULL DEFAULT 'compartilhada'
 CHECK (modalidade IN ('compartilhada','individual')),
 ADD CONSTRAINT cp045_individual_sem_plano CHECK (modalidade<>'individual' OR mp_plano_id IS NULL);

CREATE OR REPLACE FUNCTION public.cp_proteger_termos() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  IF ROW(NEW.limite_vagas,NEW.meses_gratis,NEW.mensalidade_centavos,NEW.moeda,NEW.mp_plano_id,NEW.modalidade)
     IS DISTINCT FROM ROW(OLD.limite_vagas,OLD.meses_gratis,OLD.mensalidade_centavos,OLD.moeda,OLD.mp_plano_id,OLD.modalidade)
     AND EXISTS (SELECT 1 FROM campanhas_adesoes WHERE campanha_id=OLD.id) THEN
    RAISE EXCEPTION 'Termos de campanha com historico sao imutaveis' USING ERRCODE='23514';
  END IF;
  IF OLD.status='encerrada' AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'Campanha encerrada nao pode reabrir' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE OR REPLACE FUNCTION public.cp_proteger_adesao() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE c campanhas_promocionais%ROWTYPE;
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'Historico de adesao protegido' USING ERRCODE='23514';
  END IF;
  IF TG_OP='INSERT' THEN
    SELECT * INTO c FROM campanhas_promocionais WHERE id=NEW.campanha_id FOR UPDATE;
    IF NOT FOUND OR c.status <> 'ativa' OR c.inicio_em IS NULL
       OR c.inicio_em > clock_timestamp()
       OR (c.fim_adesoes_em IS NOT NULL AND c.fim_adesoes_em <= clock_timestamp())
       OR (c.modalidade='compartilhada' AND (c.mp_plano_id IS NULL OR btrim(c.mp_plano_id)='')) THEN
      RAISE EXCEPTION 'Campanha indisponivel para nova reserva' USING ERRCODE='23514';
    END IF;
    IF c.modalidade='individual' AND NEW.reserva_expira_em-NEW.criado_em > interval '30 minutes' THEN
      RAISE EXCEPTION 'Janela individual excedida' USING ERRCODE='23514';
    END IF;
    IF NEW.status <> 'reservada' OR NEW.confirmada_em IS NOT NULL
       OR NEW.mp_assinatura_id IS NOT NULL OR NEW.liberacao_verificada_em IS NOT NULL
       OR NEW.liberacao_motivo IS NOT NULL OR NEW.reserva_expira_em <= clock_timestamp() THEN
      RAISE EXCEPTION 'Nova adesao deve iniciar como reserva valida' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  SELECT * INTO c FROM public.campanhas_promocionais WHERE id=OLD.campanha_id;
  IF c.modalidade='individual' AND (NEW.status NOT IN ('reservada','expirada','rejeitada')
      OR NEW.mp_assinatura_id IS NOT NULL OR NEW.confirmada_em IS NOT NULL) THEN
    RAISE EXCEPTION 'Checkout individual bloqueado nesta homologacao' USING ERRCODE='23514';
  END IF;
  IF ROW(NEW.id,NEW.campanha_id,NEW.vaga_numero,NEW.empresa_id,NEW.cnpj,NEW.referencia_externa,NEW.criado_em,NEW.reserva_expira_em)
     IS DISTINCT FROM ROW(OLD.id,OLD.campanha_id,OLD.vaga_numero,OLD.empresa_id,OLD.cnpj,OLD.referencia_externa,OLD.criado_em,OLD.reserva_expira_em) THEN
    RAISE EXCEPTION 'Identidade da adesao imutavel' USING ERRCODE='23514';
  END IF;
  IF OLD.mp_assinatura_id IS NOT NULL AND NEW.mp_assinatura_id IS DISTINCT FROM OLD.mp_assinatura_id THEN
    RAISE EXCEPTION 'Identidade do provedor imutavel' USING ERRCODE='23514';
  END IF;
  IF OLD.confirmada_em IS NOT NULL AND ROW(NEW.confirmada_em,NEW.gratuidade_inicio_em,NEW.gratuidade_fim_em)
    IS DISTINCT FROM ROW(OLD.confirmada_em,OLD.gratuidade_inicio_em,OLD.gratuidade_fim_em) THEN
    RAISE EXCEPTION 'Beneficio confirmado imutavel' USING ERRCODE='23514';
  END IF;
  IF OLD.liberacao_verificada_em IS NOT NULL AND ROW(NEW.liberacao_verificada_em,NEW.liberacao_motivo)
    IS DISTINCT FROM ROW(OLD.liberacao_verificada_em,OLD.liberacao_motivo) THEN
    RAISE EXCEPTION 'Evidencia de liberacao imutavel' USING ERRCODE='23514';
  END IF;
  IF OLD.status IN ('cancelada','expirada','rejeitada') AND NEW IS DISTINCT FROM OLD THEN
    RAISE EXCEPTION 'Adesao terminal imutavel; use nova tentativa' USING ERRCODE='23514';
  END IF;
  IF NEW.status <> OLD.status AND NOT (
     (OLD.status='reservada' AND NEW.status IN ('aguardando_provedor','expirada','rejeitada')) OR
     (OLD.status='aguardando_provedor' AND NEW.status IN ('reconciliacao','autorizada')) OR
     (OLD.status='reconciliacao' AND NEW.status IN ('autorizada','expirada','rejeitada')) OR
     (OLD.status='autorizada' AND NEW.status IN ('paga','cancelada','expirada')) OR
     (OLD.status='paga' AND NEW.status IN ('cancelada','expirada'))
  ) THEN
    RAISE EXCEPTION 'Transicao de adesao invalida' USING ERRCODE='23514';
  END IF;
  IF OLD.status='reservada' AND NEW.status IN ('expirada','rejeitada') THEN
    IF NEW.mp_assinatura_id IS NOT NULL OR NEW.liberacao_verificada_em IS NOT NULL THEN
      RAISE EXCEPTION 'Reserva com contato de provedor exige reconciliacao' USING ERRCODE='23514';
    END IF;
    IF NEW.status='expirada' AND OLD.reserva_expira_em > clock_timestamp() THEN
      RAISE EXCEPTION 'Reserva ainda vigente' USING ERRCODE='23514';
    END IF;
  END IF;
  IF OLD.status='reconciliacao' AND NEW.status IN ('expirada','rejeitada') THEN
    IF NEW.liberacao_verificada_em IS NULL OR NEW.liberacao_motivo IS NULL
       OR NEW.liberacao_verificada_em < OLD.criado_em
       OR NEW.liberacao_verificada_em > clock_timestamp() THEN
      RAISE EXCEPTION 'Liberacao requer evidencia de encerramento do provedor' USING ERRCODE='23514';
    END IF;
    IF NEW.liberacao_motivo='nao_criada_confirmada' AND NEW.mp_assinatura_id IS NOT NULL THEN
      RAISE EXCEPTION 'Assinatura identificada exige encerramento no provedor' USING ERRCODE='23514';
    END IF;
  END IF;
  IF NEW.mp_assinatura_id IS NOT NULL AND (btrim(NEW.mp_assinatura_id)='' OR NEW.status='reservada') THEN
    RAISE EXCEPTION 'Identidade de provedor invalida para o estado' USING ERRCODE='23514';
  END IF;
  IF OLD.confirmada_em IS NULL AND NEW.confirmada_em IS NOT NULL AND NEW.status <> 'autorizada' THEN
    RAISE EXCEPTION 'Confirmacao exige estado autorizado' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;

-- Independent immutable record. Does not create a financial contract or authorization.
CREATE TABLE cp045_fin.individual_termos (
 adesao bigint PRIMARY KEY REFERENCES public.campanhas_adesoes(id),
 versao text NOT NULL CHECK(length(btrim(versao)) BETWEEN 1 AND 200),
 aceite text NOT NULL CHECK(length(btrim(aceite)) BETWEEN 1 AND 200),
 conta bigint NOT NULL CHECK(conta>0),
 aplicativo bigint NOT NULL CHECK(aplicativo>0),
 pagador bigint NOT NULL UNIQUE CHECK(pagador>0 AND pagador<>conta),
 meses integer NOT NULL CHECK(meses BETWEEN 1 AND 60),
 centavos integer NOT NULL CHECK(centavos BETWEEN 1 AND 9999999),
 dias integer NOT NULL CHECK(dias BETWEEN 1 AND 730),
 minimo timestamptz NOT NULL,
 aceito_em timestamptz NOT NULL
);
-- Conservative: accepted synthetic payer cannot be reused. Legacy writer remains unchanged.
CREATE FUNCTION cp045_fin.validar_individual_termos() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE a public.campanhas_adesoes%ROWTYPE; c public.campanhas_promocionais%ROWTYPE;
 e cp045_fin.elegibilidade%ROWTYPE; m timestamptz; meia timestamptz;
BEGIN
 SELECT * INTO a FROM public.campanhas_adesoes WHERE id=NEW.adesao FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'reserva ausente' USING ERRCODE='23514'; END IF;
 SELECT * INTO c FROM public.campanhas_promocionais WHERE id=a.campanha_id FOR UPDATE;
 IF c.modalidade<>'individual' OR c.status<>'ativa' OR c.inicio_em IS NULL
    OR c.inicio_em>clock_timestamp() OR (c.fim_adesoes_em IS NOT NULL AND c.fim_adesoes_em<=clock_timestamp())
    OR a.status<>'reservada' OR NOT (a.criado_em<=NEW.aceito_em AND NEW.aceito_em<=clock_timestamp()
    AND clock_timestamp()<a.reserva_expira_em) OR NEW.meses<>c.meses_gratis
    OR NEW.centavos<>c.mensalidade_centavos
 THEN RAISE EXCEPTION 'termos ou reserva divergentes' USING ERRCODE='23514'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended(NEW.pagador::text,450732));
 SELECT * INTO e FROM cp045_fin.elegibilidade WHERE cnpj=a.cnpj AND empresa_id=a.empresa_id FOR UPDATE;
 IF NOT FOUND OR e.ja_pagou OR e.ja_usou OR e.verificada_em>clock_timestamp() OR e.valida_ate<=clock_timestamp()
 THEN RAISE EXCEPTION 'historico local impeditivo' USING ERRCODE='23514'; END IF;
 IF EXISTS (SELECT 1 FROM cp045_fin.intencao i JOIN public.campanhas_adesoes b ON b.id=i.adesao
    WHERE i.pagador=NEW.pagador AND (b.confirmada_em IS NOT NULL OR b.status IN ('reservada','aguardando_provedor','reconciliacao')))
    OR EXISTS (SELECT 1 FROM public.campanhas_adesoes b WHERE b.id<>a.id AND b.empresa_id=a.empresa_id
    AND (b.confirmada_em IS NOT NULL OR b.status IN ('reservada','aguardando_provedor','reconciliacao')))
    OR EXISTS (SELECT 1 FROM cp045_fin.elegibilidade h WHERE h.empresa_id=a.empresa_id AND h.cnpj<>a.cnpj AND (h.ja_pagou OR h.ja_usou))
 THEN RAISE EXCEPTION 'conflito de historico' USING ERRCODE='23514'; END IF;
 m=greatest(
   ((a.criado_em AT TIME ZONE 'America/Sao_Paulo')+make_interval(months=>NEW.meses)) AT TIME ZONE 'America/Sao_Paulo',
   ((a.reserva_expira_em AT TIME ZONE 'America/Sao_Paulo')+make_interval(months=>NEW.meses)) AT TIME ZONE 'America/Sao_Paulo');
 meia=(date_trunc('day',a.reserva_expira_em AT TIME ZONE 'America/Sao_Paulo')) AT TIME ZONE 'America/Sao_Paulo';
 IF meia>a.criado_em AND meia<=a.reserva_expira_em THEN
   m=greatest(m, (((meia-interval '1 microsecond') AT TIME ZONE 'America/Sao_Paulo')+make_interval(months=>NEW.meses)) AT TIME ZONE 'America/Sao_Paulo');
 END IF;
 IF NEW.minimo<>m OR NEW.dias<>ceil(extract(epoch FROM m-a.criado_em)/86400)
 THEN RAISE EXCEPTION 'calendario divergente' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER validar_individual_termos BEFORE INSERT ON cp045_fin.individual_termos
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.validar_individual_termos();
CREATE TRIGGER preservar_individual_termos BEFORE UPDATE OR DELETE ON cp045_fin.individual_termos
 FOR EACH ROW EXECUTE FUNCTION cp045_fin.imutavel();
CREATE TRIGGER truncar_individual_termos BEFORE TRUNCATE ON cp045_fin.individual_termos
 EXECUTE FUNCTION cp045_fin.imutavel();
REVOKE ALL ON TABLE cp045_fin.individual_termos FROM PUBLIC,cp045_operador;
REVOKE ALL ON FUNCTION cp045_fin.validar_individual_termos() FROM PUBLIC,cp045_operador;
INSERT INTO public.cp045_schema_migrations(version,description)
 VALUES ('009_cp045_individual_hml','Modalidade individual experimental e termos imutaveis; checkout bloqueado');
COMMIT;
