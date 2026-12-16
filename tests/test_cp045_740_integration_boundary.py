"""CP045-HML.7.40: static boundary checks for the integration rehearsal.

These tests deliberately keep public signup and provider execution disabled.
They document which parts are only simulated until a dedicated integration
adapter and a compatible disposable PostgreSQL contract are implemented.
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CP045HML740Boundary(unittest.TestCase):
    def test_public_campaign_acceptance_remains_closed(self):
        source = (ROOT / "cp043_campaign_repository.py").read_text(encoding="utf-8-sig")
        self.assertIn("false AS accepting", source)
        self.assertIn("New signups remain blocked until a separately approved provider integration", source)

    def test_campaign_admin_is_not_a_public_signup_or_provider_adapter(self):
        source = (ROOT / "cp045_admin.py").read_text(encoding="utf-8-sig")
        self.assertIn("never applies migrations", source)
        self.assertIn("creates public sign-up routes", source)
        self.assertIn("never calls payment providers", source)
        self.assertIn("never starts background jobs", source)

    def test_individual_ensaiar_is_rollback_only(self):
        source = (ROOT / "cp045_individual.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "ensaiar")
        segment = ast.get_source_segment(source, fn)
        self.assertIn("transaction(force_rollback=True)", segment)
        self.assertIn("simular(proposta)", segment)
        self.assertIn("wh.preparar(", segment)
        self.assertNotIn("requests.post(", segment)
        self.assertNotIn("mercadopago.SDK", segment)

    def test_737e_fixture_is_separate_from_740_orchestration(self):
        webhook = (ROOT / "cp045_webhooks.py").read_text(encoding="utf-8-sig")
        migration = (ROOT / "migrations" / "009_cp045_individual_hml.sql").read_text(encoding="utf-8-sig")
        self.assertIn('db.info.dbname == "achetece_cp045_ci"', webhook)
        self.assertIn('db.info.dbname == "achetece_cp045_737c"', webhook)
        self.assertIn('CP045_DISPOSABLE', webhook)
        self.assertIn('CP045_CONNECTION_MODE', webhook)
        self.assertIn("Checkout individual bloqueado nesta homologacao", migration)
        self.assertIn("NEW.status NOT IN ('reservada','expirada','rejeitada')", migration)

    def test_individual_740_uses_terms_path_not_shared_provider_transition(self):
        source = (ROOT / "cp045_individual_740.py").read_text(encoding="utf-8")
        self.assertIn("registrar_termos_fixture", source)
        self.assertIn("fin.reservar", source)
        self.assertIn("with db.transaction()", source)
        self.assertIn("pagador_guard", source)
        self.assertNotIn("wh.preparar(", source)
        self.assertNotIn("requests.post(", source)
        self.assertNotIn("mercadopago.SDK", source)

    def test_migrations_001_to_010_are_present_and_unchanged_in_this_stage(self):
        paths = sorted((ROOT / "migrations").glob("[0-9][0-9][0-9]_cp045_*.sql"))
        versions = {p.name for p in paths}
        expected = {f"{n:03d}_cp045_" for n in range(1, 11)}
        for prefix in expected:
            self.assertEqual(sum(name.startswith(prefix) for name in versions), 1, prefix)
        self.assertTrue((ROOT / "migrations" / "009_cp045_individual_hml.sql").is_file())
        self.assertTrue((ROOT / "migrations" / "010_cp045_eligibilidade_hml.sql").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
