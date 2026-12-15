-- AcheTece CP045-PRD.5A | schema release 001
-- Consolidates the locally tested CP032 -> CP033 -> CP042A -> CP043 SQL chain.
-- This is a production candidate, not an instruction to apply it without PRD.6 backup/staging gates.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
CREATE TABLE IF NOT EXISTS public.cp045_schema_migrations (
    version text PRIMARY KEY,
    description text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.cp045_schema_migrations WHERE version='001_cp045_campaigns_schema') THEN
        RAISE EXCEPTION 'CP045 schema release 001 already recorded; refusing to run twice';
    END IF;
    IF to_regclass('public.campanhas_promocionais') IS NOT NULL
       OR to_regclass('public.campanhas_vagas') IS NOT NULL
       OR to_regclass('public.campanhas_adesoes') IS NOT NULL
       OR to_regclass('public.campanhas_eventos') IS NOT NULL
       OR to_regclass('public.campanhas_notificacoes') IS NOT NULL THEN
        RAISE EXCEPTION 'Partial or pre-existing CP045 schema detected; manual reconciliation required';
    END IF;
    IF to_regclass('public.empresa') IS NULL THEN
        RAISE EXCEPTION 'Required AcheTece table public.empresa is missing';
    END IF;
END $$;

-- Source preserved from 001_cp032_esquema_RASCUNHO_NAO_PUBLICAR.sql; content consolidated for CP045-PRD.5A.
-- CP-03.2: draft for isolated tests only. Do not deploy.
-- Nested transaction marker removed; release 001 is one atomic transaction.
CREATE TABLE public.campanhas_promocionais (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome text NOT NULL CHECK (length(btrim(nome)) BETWEEN 1 AND 160),
    status text NOT NULL DEFAULT 'rascunho' CHECK (status IN ('rascunho','programada','ativa','suspensa','esgotada','encerrada')),
    limite_vagas integer NOT NULL CHECK (limite_vagas > 0),
    meses_gratis integer NOT NULL CHECK (meses_gratis > 0),
    mensalidade_centavos integer NOT NULL CHECK (mensalidade_centavos > 0),
    moeda char(3) NOT NULL DEFAULT 'BRL' CHECK (moeda = 'BRL'),
    inicio_em timestamptz,
    fim_adesoes_em timestamptz,
    mp_plano_id text UNIQUE,
    criado_em timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, limite_vagas),
    CHECK (fim_adesoes_em IS NULL OR (inicio_em IS NOT NULL AND fim_adesoes_em > inicio_em))
);
CREATE TABLE public.campanhas_vagas (
    campanha_id bigint NOT NULL,
    numero integer NOT NULL,
    limite_vagas integer NOT NULL,
    PRIMARY KEY (campanha_id, numero),
    FOREIGN KEY (campanha_id, limite_vagas) REFERENCES campanhas_promocionais (id, limite_vagas),
    CHECK (numero BETWEEN 1 AND limite_vagas)
);
CREATE TABLE public.campanhas_adesoes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campanha_id bigint NOT NULL,
    vaga_numero integer NOT NULL,
    -- Empresa FK intentionally deferred until the production schema is verified.
    empresa_id integer NOT NULL CHECK (empresa_id > 0),
    cnpj varchar(14) NOT NULL CHECK (cnpj ~ '^[A-Z0-9]{12}[0-9]{2}$'),
    status text NOT NULL DEFAULT 'reservada' CHECK (status IN ('reservada','aguardando_provedor','reconciliacao','autorizada','paga','cancelada','expirada','rejeitada')),
    reserva_expira_em timestamptz NOT NULL,
    mp_assinatura_id text UNIQUE,
    referencia_externa text NOT NULL UNIQUE,
    confirmada_em timestamptz,
    gratuidade_inicio_em timestamptz,
    gratuidade_fim_em timestamptz,
    criado_em timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (campanha_id, vaga_numero) REFERENCES campanhas_vagas (campanha_id, numero),
    UNIQUE (campanha_id, id),
    UNIQUE (campanha_id, empresa_id),
    UNIQUE (campanha_id, cnpj),
    CHECK (reserva_expira_em > criado_em),
    CHECK (status NOT IN ('autorizada','paga') OR confirmada_em IS NOT NULL),
    CHECK (confirmada_em IS NULL OR status IN ('autorizada','paga','cancelada','expirada')),
    CHECK ((confirmada_em IS NULL AND gratuidade_inicio_em IS NULL AND gratuidade_fim_em IS NULL) OR
           (confirmada_em IS NOT NULL AND mp_assinatura_id IS NOT NULL AND gratuidade_inicio_em IS NOT NULL AND gratuidade_fim_em IS NOT NULL AND gratuidade_fim_em > gratuidade_inicio_em))
);
CREATE UNIQUE INDEX cp_vaga_ocupada_unica ON campanhas_adesoes (campanha_id, vaga_numero)
WHERE confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao');
CREATE TABLE public.campanhas_eventos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campanha_id bigint NOT NULL REFERENCES campanhas_promocionais(id),
    adesao_id bigint,
    tipo text NOT NULL CHECK (length(btrim(tipo)) > 0),
    origem text NOT NULL CHECK (origem IN ('admin','sistema','mercado_pago','malharia')),
    chave_idempotencia text UNIQUE,
    criado_em timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (campanha_id, adesao_id) REFERENCES campanhas_adesoes(campanha_id, id)
);
CREATE TABLE public.campanhas_notificacoes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    adesao_id bigint NOT NULL REFERENCES campanhas_adesoes(id),
    tipo text NOT NULL CHECK (tipo IN ('confirmacao','aviso_30_dias','aviso_7_dias','primeira_cobranca')),
    programada_em timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente','processando','enviada','falha','cancelada')),
    tentativas integer NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
    enviada_em timestamptz,
    UNIQUE (adesao_id, tipo),
    CHECK (status <> 'enviada' OR enviada_em IS NOT NULL)
);

-- Source preserved from 002_cp033_integridade_RASCUNHO_NAO_PUBLICAR.sql; content consolidated for CP045-PRD.5A.
-- CP-03.3: isolated draft, after cp032. Never deploy directly.
-- Nested transaction marker removed; release 001 is one atomic transaction.
ALTER TABLE public.campanhas_adesoes
    DROP CONSTRAINT campanhas_adesoes_campanha_id_empresa_id_key,
    DROP CONSTRAINT campanhas_adesoes_campanha_id_cnpj_key,
    ADD COLUMN liberacao_verificada_em timestamptz,
    ADD COLUMN liberacao_motivo text,
    ADD CONSTRAINT cp_liberacao_evidencia CHECK (
      (liberacao_verificada_em IS NULL AND liberacao_motivo IS NULL) OR
      (liberacao_verificada_em IS NOT NULL AND liberacao_motivo IS NOT NULL
       AND liberacao_motivo IN ('cancelada_no_provedor','rejeitada_no_provedor','nao_criada_confirmada')
       AND confirmada_em IS NULL AND status IN ('expirada','rejeitada'))
    );
CREATE UNIQUE INDEX cp_empresa_ocupada_unica ON campanhas_adesoes(campanha_id,empresa_id)
WHERE confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao');
CREATE UNIQUE INDEX cp_cnpj_ocupado_unico ON campanhas_adesoes(campanha_id,cnpj)
WHERE confirmada_em IS NOT NULL OR status IN ('reservada','aguardando_provedor','reconciliacao');

CREATE FUNCTION public.cp_proteger_termos() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  IF ROW(NEW.limite_vagas,NEW.meses_gratis,NEW.mensalidade_centavos,NEW.moeda,NEW.mp_plano_id)
     IS DISTINCT FROM ROW(OLD.limite_vagas,OLD.meses_gratis,OLD.mensalidade_centavos,OLD.moeda,OLD.mp_plano_id)
     AND EXISTS (SELECT 1 FROM campanhas_adesoes WHERE campanha_id=OLD.id) THEN
    RAISE EXCEPTION 'Termos de campanha com historico sao imutaveis' USING ERRCODE='23514';
  END IF;
  IF OLD.status='encerrada' AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'Campanha encerrada nao pode reabrir' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER cp_termos_guard BEFORE UPDATE ON public.campanhas_promocionais
FOR EACH ROW EXECUTE FUNCTION cp_proteger_termos();

CREATE FUNCTION public.cp_proteger_adesao() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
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
       OR c.mp_plano_id IS NULL OR btrim(c.mp_plano_id)='' THEN
      RAISE EXCEPTION 'Campanha indisponivel para nova reserva' USING ERRCODE='23514';
    END IF;
    IF NEW.status <> 'reservada' OR NEW.confirmada_em IS NOT NULL
       OR NEW.mp_assinatura_id IS NOT NULL OR NEW.liberacao_verificada_em IS NOT NULL
       OR NEW.liberacao_motivo IS NOT NULL OR NEW.reserva_expira_em <= clock_timestamp() THEN
      RAISE EXCEPTION 'Nova adesao deve iniciar como reserva valida' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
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
CREATE TRIGGER cp_adesao_guard BEFORE INSERT OR UPDATE OR DELETE ON public.campanhas_adesoes
FOR EACH ROW EXECUTE FUNCTION cp_proteger_adesao();

-- Source preserved from 003_cp042a_admin_RASCUNHO_NAO_PUBLICAR.sql; content consolidated for CP045-PRD.5A.
-- CP-04.2A: local draft, applied after CP032 and CP033. Never deploy directly.
-- Nested transaction marker removed; release 001 is one atomic transaction.
ALTER TABLE public.campanhas_promocionais ADD COLUMN descricao text NOT NULL DEFAULT ''
  CHECK (length(descricao) <= 2000);
ALTER TABLE public.campanhas_eventos ADD COLUMN admin_actor text
  CHECK (admin_actor IS NULL OR length(btrim(admin_actor)) BETWEEN 1 AND 160);

CREATE FUNCTION public.cp_admin_save(
  p_id bigint, p_nome text, p_descricao text, p_vagas integer,
  p_meses integer, p_centavos integer, p_inicio timestamptz,
  p_fim timestamptz, p_actor text
) RETURNS bigint LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE c campanhas_promocionais%ROWTYPE; cid bigint; ev text;
BEGIN
  IF p_nome IS NULL OR length(btrim(p_nome)) NOT BETWEEN 1 AND 160
     OR p_descricao IS NULL OR length(p_descricao)>2000
     OR p_vagas IS NULL OR p_vagas NOT BETWEEN 1 AND 10000
     OR p_meses IS NULL OR p_meses NOT BETWEEN 1 AND 60
     OR p_centavos IS NULL OR p_centavos NOT BETWEEN 1 AND 99999999
     OR p_actor IS NULL OR length(btrim(p_actor)) NOT BETWEEN 1 AND 160
     OR (p_inicio IS NOT NULL AND NOT isfinite(p_inicio))
     OR (p_fim IS NOT NULL AND NOT isfinite(p_fim))
     OR (p_fim IS NOT NULL AND (p_inicio IS NULL OR p_fim<=p_inicio)) THEN
    RAISE EXCEPTION 'Invalid campaign or actor' USING ERRCODE='22023';
  END IF;
  IF p_id IS NULL THEN
    INSERT INTO campanhas_promocionais(nome,descricao,limite_vagas,meses_gratis,mensalidade_centavos,inicio_em,fim_adesoes_em)
    VALUES(btrim(p_nome),p_descricao,p_vagas,p_meses,p_centavos,p_inicio,p_fim)
    RETURNING id INTO cid;
    INSERT INTO campanhas_vagas(campanha_id,numero,limite_vagas)
      SELECT cid,n,p_vagas FROM generate_series(1,p_vagas) AS g(n);
    ev := 'admin_campanha_criada';
  ELSE
    SELECT * INTO c FROM campanhas_promocionais WHERE id=p_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Campaign not found' USING ERRCODE='P0002'; END IF;
    IF c.status <> 'rascunho' OR c.mp_plano_id IS NOT NULL
       OR EXISTS (SELECT 1 FROM campanhas_adesoes WHERE campanha_id=p_id) THEN
      RAISE EXCEPTION 'Draft without provider or history required' USING ERRCODE='23514';
    END IF;
    cid := p_id;
    IF c.limite_vagas <> p_vagas THEN
      DELETE FROM campanhas_vagas WHERE campanha_id=cid;
    END IF;
    UPDATE campanhas_promocionais SET nome=btrim(p_nome),descricao=p_descricao,
      limite_vagas=p_vagas,meses_gratis=p_meses,mensalidade_centavos=p_centavos,
      inicio_em=p_inicio,fim_adesoes_em=p_fim WHERE id=cid;
    IF c.limite_vagas <> p_vagas THEN
      INSERT INTO campanhas_vagas(campanha_id,numero,limite_vagas)
        SELECT cid,n,p_vagas FROM generate_series(1,p_vagas) AS g(n);
    END IF;
    ev := 'admin_campanha_editada';
  END IF;
  INSERT INTO campanhas_eventos(campanha_id,tipo,origem,admin_actor)
    VALUES(cid,ev,'admin',btrim(p_actor));
  RETURN cid;
END;
$$;

CREATE FUNCTION public.cp_admin_transition(p_id bigint,p_action text,p_actor text,p_confirmed boolean)
RETURNS text LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE c campanhas_promocionais%ROWTYPE; target text;
BEGIN
  IF p_actor IS NULL OR length(btrim(p_actor)) NOT BETWEEN 1 AND 160
     OR p_confirmed IS DISTINCT FROM true OR p_action IS NULL
     OR p_action NOT IN ('suspender','encerrar') THEN
    RAISE EXCEPTION 'Invalid or unconfirmed action' USING ERRCODE='22023';
  END IF;
  SELECT * INTO c FROM campanhas_promocionais WHERE id=p_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Campaign not found' USING ERRCODE='P0002'; END IF;
  IF p_action='suspender' AND c.status IN ('ativa','programada') THEN target:='suspensa';
  ELSIF p_action='encerrar' AND c.status IN ('ativa','programada','suspensa','esgotada') THEN target:='encerrada';
  ELSE RAISE EXCEPTION 'Invalid transition' USING ERRCODE='23514'; END IF;
  UPDATE campanhas_promocionais SET status=target WHERE id=p_id;
  INSERT INTO campanhas_eventos(campanha_id,tipo,origem,admin_actor)
    VALUES(p_id,'admin_campanha_'||target,'admin',btrim(p_actor));
  RETURN target;
END;
$$;
REVOKE EXECUTE ON FUNCTION cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION cp_admin_transition(bigint,text,text,boolean) FROM PUBLIC;

-- Source preserved from 004_cp043_reservation_expiration.sql; content consolidated for CP045-PRD.5A.
-- CP-04.3A: controlled expiry of reservations that never reached the provider.
-- Additive migration. Do not apply to production without a separate release approval.
-- Nested transaction marker removed; release 001 is one atomic transaction.

CREATE INDEX IF NOT EXISTS cp043_reservas_vencimento_idx
    ON public.campanhas_adesoes (reserva_expira_em, id)
    WHERE status = 'reservada'
      AND confirmada_em IS NULL
      AND mp_assinatura_id IS NULL;

CREATE OR REPLACE FUNCTION public.cp043_expire_reservations(
    p_batch_size integer DEFAULT 500
)
RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $function$
DECLARE
    v_expired integer := 0;
BEGIN
    IF p_batch_size IS NULL OR p_batch_size NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'Invalid reservation expiry batch size'
            USING ERRCODE = '22023';
    END IF;

    WITH candidates AS MATERIALIZED (
        SELECT a.id
        FROM public.campanhas_adesoes AS a
        WHERE a.status = 'reservada'
          AND a.confirmada_em IS NULL
          AND a.mp_assinatura_id IS NULL
          AND a.reserva_expira_em <= pg_catalog.clock_timestamp()
        ORDER BY a.reserva_expira_em, a.id
        LIMIT p_batch_size
        FOR UPDATE SKIP LOCKED
    ), updated AS (
        UPDATE public.campanhas_adesoes AS a
        SET status = 'expirada'
        FROM candidates AS c
        WHERE a.id = c.id
          AND a.status = 'reservada'
          AND a.confirmada_em IS NULL
          AND a.mp_assinatura_id IS NULL
          AND a.reserva_expira_em <= pg_catalog.clock_timestamp()
        RETURNING a.id, a.campanha_id
    ), events AS (
        INSERT INTO public.campanhas_eventos (
            campanha_id, adesao_id, tipo, origem, chave_idempotencia
        )
        SELECT
            u.campanha_id,
            u.id,
            'reserva_expirada_prazo',
            'sistema',
            'cp043:reserva-expirada:' || u.id::text
        FROM updated AS u
        ON CONFLICT (chave_idempotencia) DO NOTHING
        RETURNING id
    )
    SELECT count(*)::integer INTO v_expired FROM updated;

    RETURN v_expired;
END;
$function$;

-- Fail closed: the application role must receive an explicit EXECUTE grant
-- after its exact production identity has been verified. Object owners retain
-- owner privileges in the isolated test cluster.
REVOKE ALL ON FUNCTION public.cp043_expire_reservations(integer) FROM PUBLIC;

COMMENT ON FUNCTION public.cp043_expire_reservations(integer) IS
'Expires only expired reservations in status reservada with no provider subscription id; never touches awaiting/reconciliation/confirmed records. CP-04.3 local draft.';

-- No CP045 function is callable by PUBLIC. The security release grants only
-- the two administrative entry points to the dedicated operator role.
REVOKE ALL ON FUNCTION public.cp_admin_save(bigint,text,text,integer,integer,integer,timestamptz,timestamptz,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.cp_admin_transition(bigint,text,text,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.cp_proteger_termos() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.cp_proteger_adesao() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.cp043_expire_reservations(integer) FROM PUBLIC;

INSERT INTO public.cp045_schema_migrations(version, description)
VALUES ('001_cp045_campaigns_schema', 'Consolidated CP032, CP033, CP042A and CP043 schema/functions');
COMMIT;
