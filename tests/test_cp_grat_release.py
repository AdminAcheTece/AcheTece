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
            "ACHETECE_GRATUIDADE_90D_ENABLED",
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
                node = function("exportar_teares")
            elif route == "empresa_perfil":
                node = function("empresa_perfil")
            else:
                node = function("empresas_publicas")
            code = ast.get_source_segment(SOURCE, node)
            self.assertIn("Empresa.acesso_publicacao_ativo", code)
        self.assertIn("def acesso_publicacao_ativo", SOURCE)

    def test_paid_entitlement_is_not_redefined_as_trial(self):
        empresa = ast.get_source_segment(SOURCE, class_node("Empresa"))
        paid = empresa[empresa.index("def assinatura_ativa(self)"):]
        paid = paid[:paid.index("@assinatura_ativa.expression")]
        self.assertNotIn("gratuidade", paid.lower())
        self.assertIn("status_pagamento", paid)
        self.assertIn("assinatura_ate", paid)

    def test_schema_gate_fails_closed_if_migration_missing(self):
        node = function("_ensure_release_billing_schema")
        code = ast.get_source_segment(SOURCE, node)
        self.assertIn("ACHETECE_GRATUIDADE_90D_ENABLED", code)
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

    def test_no_provider_calls_or_payment_changes_in_trial_grant(self):
        code = ast.get_source_segment(SOURCE, function("_conceder_gratuidade_automatica"))
        self.assertNotIn("MercadoPago", code)
        self.assertNotIn("BillingIntent", code)
        self.assertNotIn("status_pagamento =", code)
        self.assertNotIn("data_pagamento =", code)


if __name__ == "__main__":
    unittest.main()
