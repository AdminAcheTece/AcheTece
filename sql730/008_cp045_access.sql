-- Projeção somente de leitura. Não altera empresa nem o histórico financeiro.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM public.cp045_schema_migrations WHERE version='007_cp045_webhooks')
 THEN RAISE EXCEPTION '007 obrigatoria'; END IF;
END $$;

CREATE FUNCTION cp045_fin.acessos(relogio timestamptz)
RETURNS TABLE (empresa_id integer, estado text, liberado boolean, ate timestamptz)
LANGUAGE sql STABLE STRICT SECURITY INVOKER
SET search_path=pg_catalog
SET timezone='America/Sao_Paulo'
AS $$
 WITH base AS (
    SELECT a.empresa_id, c.adesao, c.inicio, c.fim_gratis, p.meses_gratis, i.calendario,
           count(*) OVER (PARTITION BY a.empresa_id) AS contratos
    FROM cp045_fin.contrato c
    JOIN public.campanhas_adesoes a ON a.id=c.adesao AND a.mp_assinatura_id=c.assinatura
    JOIN public.campanhas_promocionais p ON p.id=a.campanha_id
    JOIN cp045_fin.intencao i ON i.adesao=c.adesao AND i.aceite=c.aceite
    WHERE a.confirmada_em=c.inicio AND a.gratuidade_fim_em=c.fim_gratis
 ), historico AS (
    SELECT b.*, x.* FROM base b
    CROSS JOIN LATERAL (
       SELECT count(*) FILTER (WHERE e.tipo='aprovada')::int AS pagos,
              bool_or(e.tipo IN ('estornada','contestada')) AS revisar,
              bool_or(e.tipo='cancelada') AS cancelada,
              bool_or(e.tipo='autorizada') AS autorizada
       FROM cp045_fin.evento e WHERE e.adesao=b.adesao AND e.instante<=relogio
    ) x
 ), prazos AS (
    SELECT h.*,
      CASE WHEN pagos=0 THEN fim_gratis
           WHEN calendario='dias180' THEN fim_gratis + make_interval(months=>pagos)
           ELSE inicio + make_interval(months=>meses_gratis+pagos) END AS fim,
      (SELECT min(e.instante) FROM cp045_fin.evento e WHERE e.adesao=h.adesao
        AND e.ciclo=h.pagos+1 AND e.tipo='recusada' AND e.instante<=relogio) AS falha
    FROM historico h
 ), resultado AS (
    SELECT p.empresa_id,
      CASE WHEN contratos<>1 OR revisar OR autorizada IS NOT TRUE THEN 'conciliar'
           WHEN cancelada THEN 'cancelada'
           WHEN relogio>=falha+interval '30 days' THEN 'cancelar'
           WHEN relogio>=falha+interval '5 days' THEN 'suspensa'
           WHEN falha IS NOT NULL THEN 'tolerancia'
           WHEN relogio>=fim THEN 'aguardando'
           WHEN pagos>0 THEN 'paga' ELSE 'gratuita' END AS situacao,
      CASE WHEN cancelada OR falha IS NULL THEN fim ELSE falha+interval '5 days' END AS limite
    FROM prazos p
 )
 SELECT DISTINCT r.empresa_id,r.situacao,
     r.situacao IN ('paga','gratuita','tolerancia','cancelada') AND relogio<r.limite,
     CASE WHEN r.situacao='conciliar' THEN NULL ELSE r.limite END
 FROM resultado r
$$;
REVOKE ALL ON FUNCTION cp045_fin.acessos(timestamptz) FROM PUBLIC,cp045_operador;
INSERT INTO public.cp045_schema_migrations(version,description)
 VALUES ('008_cp045_access','Consulta da vigencia promocional por empresa');
COMMIT;
