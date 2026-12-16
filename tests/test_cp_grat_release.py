"""Static release-port invariants for CP-GRAT.01; no provider or DB access."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
MIGRATION = (ROOT / "sql730/009_cp_gratuidade_90d.sql").read_text(encoding="utf-8")


def function(name):
    return next(
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )


def class_node(name):
    return next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == name)


class TestCPGratRelease01(unittest.TestCase):
    def test_main_compiles_and_trial_columns_exist(self):
        empresa = class_node("Empresa")
        attrs = {n.targets[0].id for n in empresa.body
                 if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        self.assertTrue({
            "acesso_gratuito_inicio_em", "acesso_gratuito_ate",
            "acesso_gratuito_concedido_por", "acesso_gratuito_origem",
        }.issubset(attrs))

    def test_campaign_is_explicit_and_90_days(self):
        self.assertIn('CAMPANHA_GRATUIDADE_LANCAMENTO = "LANCAMENTO90"', SOURCE)
        self.assertIn("DIAS_GRATUIDADE_LANCAMENTO = 90", SOURCE)
        self.assertIn('ENV_GRATUIDADE_90D = "ACHETECE_GRATUIDADE_90D_ENABLED"', SOURCE)
        self.assertIn('request.args.get("campanha")', SOURCE)

    def test_grant_is_scoped_to_new_company_in_campaign_session(self):
        node = function("_conceder_gratuidade_automatica")
        code = ast.get_source_segment(SOURCE, node)
        for guard in (
            "_cp_gratuidade_habilitada()",
            "SESSION_CAMPANHA_GRATUIDADE",
            "SESSION_CAMPANHA_EMPRESA_PENDENTE",
            "empresa.assinatura_ativa",
            "DIAS_GRATUIDADE_LANCAMENTO",
        ):
            self.assertIn(guard, code)
        self.assertIn("empresa.acesso_gratuito_ate = inicio + timedelta(days=DIAS_GRATUIDADE_LANCAMENTO)", code)

    def test_campaign_granted_only_after_completed_registration_paths(self):
        edit = ast.get_source_segment(SOURCE, function("editar_empresa"))
        direct = ast.get_source_segment(SOURCE, function("cadastrar_empresa"))
        self.assertIn("_conceder_gratuidade_automatica(empresa)", edit)
        self.assertIn("_conceder_gratuidade_automatica(nova_empresa)", direct)
        self.assertNotIn("_conceder_gratuidade_automatica(nova)", ast.get_source_segment(SOURCE, function("cadastro_post")))

    def test_public_visibility_includes_paid_or_active_trial(self):
        for route in ("index", "exportar_teares", "admin_empresas_publicas", "empresa_perfil"):
            if route == "index":
                node = function("index")
            elif route == "exportar_teares":
                node = function("exportar")
            elif route == "empresa_perfil":
                node = function("empresa_perfil")
            else:
                node = function("utils_empresas_json")
            code = ast.get_source_segment(SOURCE, node)
            self.assertIn("Empresa.acesso_publicacao_ativo", code)
        self.assertIn("def acesso_publicacao_ativo", SOURCE)

    def test_paid_entitlement_is_not_redefined_as_trial(self):
        empresa = ast.get_source_segment(SOURCE, class_node("Empresa"))
        paid = empresa[empresa.index("def assinatura_ativa(self)"):]
        paid = paid[:paid.index("@assinatura_ativa.expression")]
        self.assertNotIn("acesso_gratuito", paid.lower())
        self.assertIn("status_pagamento", paid)
        self.assertIn("assinatura_ate", paid)

    def test_schema_gate_fails_closed_if_migration_missing(self):
        node = function("_ensure_release_billing_schema")
        code = ast.get_source_segment(SOURCE, node)
        self.assertIn("_ensure_cp_gratuidade_schema", SOURCE)
        self.assertIn("missing_trial_cols", code)
        self.assertIn("Migração CP-GRAT.01 não aplicada", code)

    def test_migration_is_additive_and_idempotent(self):
        for col in ("acesso_gratuito_inicio_em", "acesso_gratuito_ate",
                    "acesso_gratuito_concedido_por", "acesso_gratuito_origem"):
            self.assertIn(f"ADD COLUMN IF NOT EXISTS {col}", MIGRATION)
        self.assertIn("CREATE INDEX IF NOT EXISTS", MIGRATION)
        self.assertIn("ON CONFLICT (version) DO NOTHING", MIGRATION)
        self.assertNotRegex(MIGRATION, r"\b(DROP|TRUNCATE|DELETE FROM)\b")
        self.assertIn("008_cp045_access", MIGRATION)
        self.assertIn("009_cp_gratuidade_90d", MIGRATION)


    def test_admin_gratuities_panel_is_read_only_and_protected(self):
        node = function("admin_gratuidades")
        code = ast.get_source_segment(SOURCE, node)
        decorators = " ".join(ast.get_source_segment(SOURCE, d) for d in node.decorator_list)
        self.assertIn("login_admin_requerido", decorators)
        self.assertIn("_cp_gratuidade_habilitada()", code)
        self.assertIn("indicadores", code)
        self.assertIn("vencendo_q", code)
        self.assertNotIn("db.session.commit()", code)
        template = (ROOT / "templates/admin_gratuidades.html").read_text(encoding="utf-8")
        self.assertIn("Acompanhamento de gratuidades", template)
        self.assertIn("Vencendo em até 7 dias", template)
        self.assertIn("url_for('admin_gratuidades')", template)


    def test_notification_cli_is_idempotent_and_uses_portal_records(self):
        code = ast.get_source_segment(SOURCE, function("enviar_lembretes_gratuidade"))
        self.assertIn("_cp_gratuidade_habilitada()", code)
        self.assertIn("GratuidadeLembrete.query.filter_by", code)
        self.assertIn("email_status='pendente'", code)
        self.assertIn("email_status = 'enviado'", code)
        self.assertIn("send_email(", code)
        portal = ast.get_source_segment(SOURCE, function("_get_notificacoes"))
        self.assertIn("GratuidadeLembrete.query", portal)
        self.assertIn("return len(items), items", portal)

    def test_notification_model_and_migration_are_idempotent(self):
        model = ast.get_source_segment(SOURCE, class_node("GratuidadeLembrete"))
        self.assertIn("UniqueConstraint('empresa_id', 'chave'", model)
        self.assertIn("email_status", model)
        self.assertIn("cp_gratuidade_lembrete", model)
        sql = (ROOT / "sql730/010_cp_gratuidade_notificacoes.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS", sql)
        self.assertIn("UNIQUE (empresa_id, chave)", sql)
        self.assertIn("ON CONFLICT (version) DO NOTHING", sql)
        self.assertNotRegex(sql, r"\b(DROP|TRUNCATE|DELETE FROM)\b")


    def test_paid_subscription_start_is_separate_from_payment_date(self):
        empresa = ast.get_source_segment(SOURCE, class_node("Empresa"))
        intent = ast.get_source_segment(SOURCE, class_node("BillingIntent"))
        self.assertIn("assinatura_inicio_em", empresa)
        self.assertIn("scheduled_start_at", intent)
        paid = ast.get_source_segment(SOURCE, function("_processar_pagamento"))
        self.assertIn("inicio_programado", paid)
        self.assertIn("Fatura mensal anterior ao início contratado", paid)
        self.assertIn("empresa.assinatura_inicio_em = origem", paid)
        checkout = ast.get_source_segment(SOURCE, function("checkout"))
        self.assertIn("_release_paid_start(empresa)", checkout)
        self.assertIn("_mp_start_date_iso(intent.scheduled_start_at)", checkout)
        self.assertIn("start_date", (ROOT / "billing_release.py").read_text(encoding="utf-8"))

    def test_future_paid_start_does_not_preempt_active_trial(self):
        empresa = ast.get_source_segment(SOURCE, class_node("Empresa"))
        self.assertIn("inicio_programado > agora", empresa)
        template = (ROOT / "templates/painel_malharia.html").read_text(encoding="utf-8")
        self.assertIn("_gratuidade_ativa", template)
        self.assertIn("a vigência paga começa após o encerramento da gratuidade", template)

    def test_paid_start_migration_is_additive(self):
        sql = (ROOT / "sql730/011_cp_gratuidade_inicio_pago.sql").read_text(encoding="utf-8")
        self.assertIn("ADD COLUMN IF NOT EXISTS assinatura_inicio_em", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS scheduled_start_at", sql)
        self.assertIn("ON CONFLICT (version) DO NOTHING", sql)
        self.assertNotRegex(sql, r"\b(DROP|TRUNCATE|DELETE FROM)\b")
        self.assertIn("010_cp_gratuidade_notificacoes", sql)


    def test_migrations_are_locked_to_the_hml_database(self):
        for name in (
            "009_cp_gratuidade_90d.sql",
            "010_cp_gratuidade_notificacoes.sql",
            "011_cp_gratuidade_inicio_pago.sql",
        ):
            sql = (ROOT / "sql730" / name).read_text(encoding="utf-8")
            self.assertIn("current_database() <> 'achetece_release_v1_test'", sql)
            self.assertIn("RAISE EXCEPTION 'CP-GRAT HML: banco incorreto", sql)
        bundle = (ROOT / "sql730/CP-GRAT-HML-APLICAR.sql").read_text(encoding="utf-8")
        self.assertLess(bundle.index("009_cp_gratuidade_90d"), bundle.index("010_cp_gratuidade_notificacoes"))
        self.assertLess(bundle.index("010_cp_gratuidade_notificacoes"), bundle.index("011_cp_gratuidade_inicio_pago"))
        self.assertIn("achetece_release_v1_test", bundle)

    def test_hml_release_uses_existing_billing_contract_and_sandbox_identity_gates(self):
        # A release V1 has a different billing contract from the main-branch prototype.
        # Keep CP-GRAT attached to BillingIntent/MercadoPagoClient and fail closed.
        self.assertIn("def _release_mp_client", SOURCE)
        self.assertIn("return MercadoPagoClient", SOURCE)
        self.assertIn("def check_verified_payment", (ROOT / "billing_release.py").read_text(encoding="utf-8"))
        payment = ast.get_source_segment(SOURCE, function("_processar_pagamento"))
        for guard in (
            "check_verified_payment(",
            "expected_collector=os.environ['MP_COLLECTOR_ID']",
            "expected_live_mode=(os.getenv('ACHETECE_BILLING_ENV') == 'production')",
            "expected_hml_test_buyer_id=hml_test_buyer",
            "ACHETECE_HML_EXPECTED_DB_NAME",
            "ACHETECE_MP_TEST_TOKEN_CONFIRMED",
        ):
            self.assertIn(guard, payment)
        checkout = ast.get_source_segment(SOURCE, function("checkout"))
        self.assertIn("_release_paid_start(empresa)", checkout)
        self.assertIn("scheduled_start_at", checkout)
        self.assertIn("client.create_monthly_subscription(", checkout)
        self.assertIn("sdk_local.preference().create(", checkout)

    def test_gratuity_feature_remains_fail_closed_until_schema_and_flag_are_ready(self):
        self.assertIn('ENV_GRATUIDADE_90D = "ACHETECE_GRATUIDADE_90D_ENABLED"', SOURCE)
        gate = ast.get_source_segment(SOURCE, function("_cp_gratuidade_habilitada"))
        self.assertIn("_env_bool(ENV_GRATUIDADE_90D, False)", gate)
        self.assertIn("_CP_GRAT_SCHEMA_READY", gate)
        schema = ast.get_source_segment(SOURCE, function("_ensure_cp_gratuidade_schema"))
        for requirement in (
            "acesso_gratuito_inicio_em",
            "acesso_gratuito_ate",
            "assinatura_inicio_em",
            "scheduled_start_at",
            "cp_gratuidade_lembrete",
        ):
            self.assertIn(requirement, schema)

    def test_migration_sql_uses_valid_dollar_quoted_do_blocks(self):
        do_tag = "DO " + "$$"
        end_tag = "END " + "$$" + ";"
        names = (
            "009_cp_gratuidade_90d.sql",
            "010_cp_gratuidade_notificacoes.sql",
            "011_cp_gratuidade_inicio_pago.sql",
        )
        for name in names:
            sql = (ROOT / "sql730" / name).read_text(encoding="utf-8")
            self.assertIn(do_tag, sql)
            self.assertIn(end_tag, sql)
            self.assertFalse(any(line.strip() == "DO $" for line in sql.splitlines()))
        bundle = (ROOT / "sql730/CP-GRAT-HML-APLICAR.sql").read_text(encoding="utf-8")
        self.assertEqual(bundle.count(do_tag), 3)
        self.assertEqual(bundle.count(end_tag), 3)

    def test_hml_migration_runner_is_explicitly_gated_and_idempotent(self):
        node = function("_apply_cp_grat_hml_migrations")
        code = ast.get_source_segment(SOURCE, node)
        for guard in (
            "ACHETECE_CP_GRAT_HML_MIGRATIONS_APPLY",
            "achetece_release_v1_test",
            "ACHETECE_BILLING_ENV",
            "sandbox",
            "ACHETECE_HML_EXPECTED_DB_NAME",
            "ACHETECE_BILLING_CALLBACK_BASE_URL",
            "ACHETECE_MP_TEST_TOKEN_CONFIRMED",
            "SELECT current_database()",
            "pg_advisory_lock",
            "009_cp_gratuidade_90d",
            "010_cp_gratuidade_notificacoes",
            "011_cp_gratuidade_inicio_pago",
            "prepare=False",
            "dollar_tag = 'DO ' + '
        ):
            self.assertIn(guard, code)
        self.assertIn("if version in applied", code)
        self.assertIn("final_versions != expected_versions", code)

    def test_no_provider_calls_or_payment_changes_in_trial_grant(self):
        code = ast.get_source_segment(SOURCE, function("_conceder_gratuidade_automatica"))
        self.assertNotIn("MercadoPago", code)
        self.assertNotIn("BillingIntent", code)
        self.assertNotIn("status_pagamento =", code)
        self.assertNotIn("data_pagamento =", code)


if __name__ == "__main__":
    unittest.main()
 + '
        ):
            self.assertIn(guard, code)
        self.assertIn("if version in applied", code)
        self.assertIn("final_versions != expected_versions", code)

    def test_no_provider_calls_or_payment_changes_in_trial_grant(self):
        code = ast.get_source_segment(SOURCE, function("_conceder_gratuidade_automatica"))
        self.assertNotIn("MercadoPago", code)
        self.assertNotIn("BillingIntent", code)
        self.assertNotIn("status_pagamento =", code)
        self.assertNotIn("data_pagamento =", code)


if __name__ == "__main__":
    unittest.main()
",
        ):
            self.assertIn(guard, code)
        self.assertIn("if version in applied", code)
        self.assertIn("final_versions != expected_versions", code)

    def test_no_provider_calls_or_payment_changes_in_trial_grant(self):
        code = ast.get_source_segment(SOURCE, function("_conceder_gratuidade_automatica"))
        self.assertNotIn("MercadoPago", code)
        self.assertNotIn("BillingIntent", code)
        self.assertNotIn("status_pagamento =", code)
        self.assertNotIn("data_pagamento =", code)


if __name__ == "__main__":
    unittest.main()
