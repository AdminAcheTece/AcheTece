"""Static safety contract for the CP045 HML 7.41 individual integration."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CP045HML741Contract(unittest.TestCase):
    def test_individual_path_does_not_use_shared_webhook_transition(self):
        source = (ROOT / "cp045_individual.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
        self.assertFalse(any(
            isinstance(n, ast.Import) and any(a.name == "cp045_webhooks" for a in n.names)
            or isinstance(n, ast.ImportFrom) and n.module == "cp045_webhooks"
            for n in imports
        ))
        self.assertIn("registrar_termos_transacional", source)
        self.assertNotIn("wh.preparar(", source)
        self.assertNotIn("fin.encaminhar(", source)

    def test_individual_path_is_strictly_disposable_and_rollback_only(self):
        source = (ROOT / "cp045_individual.py").read_text(encoding="utf-8-sig")
        self.assertIn('os.environ.get("CP045_DISPOSABLE") == "741"', source)
        self.assertIn('db.info.dbname == "achetece_cp045_737c"', source)
        self.assertIn('db.info.host == "127.0.0.1"', source)
        self.assertIn("transaction(force_rollback=True)", source)

    def test_individual_acceptance_uses_immutable_terms_and_payer_guard(self):
        writer = (ROOT / "cp045_individual_737e.py").read_text(encoding="utf-8-sig")
        self.assertIn("INSERT INTO cp045_fin.individual_termos", writer)
        self.assertIn("registrar_termos_transacional", writer)
        migration009 = (ROOT / "migrations" / "009_cp045_individual_hml.sql").read_text(encoding="utf-8-sig")
        migration010 = (ROOT / "migrations" / "010_cp045_eligibilidade_hml.sql").read_text(encoding="utf-8-sig")
        self.assertIn("Checkout individual bloqueado nesta homologacao", migration009)
        self.assertIn("NEW.status NOT IN ('reservada','expirada','rejeitada')", migration009)
        self.assertIn("TG_TABLE_NAME='individual_termos'", migration010)
        self.assertIn("a.status<>'reservada'", migration010)
        self.assertIn("INSERT INTO cp045_fin.pagador_guard", migration010)

    def test_shared_webhook_guard_is_not_weakened(self):
        webhook = (ROOT / "cp045_webhooks.py").read_text(encoding="utf-8-sig")
        self.assertIn('db.info.dbname == "achetece_cp045_ci"', webhook)
        self.assertIn("fin.encaminhar(db, adesao)", webhook)

    def test_integrated_postgres_test_is_present(self):
        test = (ROOT / "tests" / "postgres_cp045_741.py").read_text(encoding="utf-8-sig")
        self.assertIn("ensaiar(self.db,self.pedido,self.simulator())", test)
        self.assertIn("CP045_741_INDIVIDUAL_INTEGRATION_OK", test)
        self.assertIn("CP045_741_ROLLBACK_NO_FINANCIAL_EFFECT_OK", test)


if __name__ == "__main__":
    unittest.main(verbosity=2)
