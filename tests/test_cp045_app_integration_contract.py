"""Static integration contract for the CP045 production hook and UI assets."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CP045ApplicationIntegrationContract(unittest.TestCase):
    def test_main_uses_a_separate_campaign_engine(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        matches = []
        for node in tree.body:
            if not isinstance(node, ast.If):
                continue
            segment = ast.get_source_segment(source, node) or ""
            if 'CP_CAMPAIGNS_ADMIN_ENABLED' in segment and 'install_campaign_admin' in segment:
                matches.append(segment)
        self.assertEqual(len(matches), 1)
        block = matches[0]
        self.assertIn("create_campaign_engine", block)
        self.assertIn('os.getenv("CP045_DATABASE_URL")', block)
        self.assertIn('os.getenv("CP045_CONNECTION_MODE")', block)
        self.assertIn("install_campaign_admin(\n                app, _cp045_engine", block)
        self.assertNotIn("app, db.engine", block)
        self.assertIn('_cp045_engine.dispose()', block)
        self.assertIn('app.extensions["cp045_campaign_engine"]', block)

    def test_feature_is_hidden_until_gate_and_blueprint_registration(self):
        admin_base = (ROOT / "templates" / "admin_base.html").read_text(encoding="utf-8-sig")
        self.assertIn("config.get('CP_CAMPAIGNS_ADMIN_ENABLED')", admin_base)
        self.assertIn("'cp045_pages' in config.get('CP045_REGISTERED_BLUEPRINTS', ())", admin_base)
        self.assertIn("url_for('cp045_pages.index')", admin_base)
        self.assertIn("icone('megafone')", admin_base)

    def test_login_csrf_and_campaign_assets_are_present(self):
        login = (ROOT / "templates" / "admin_login.html").read_text(encoding="utf-8-sig")
        page = (ROOT / "templates" / "cp_admin_campanhas.html").read_text(encoding="utf-8-sig")
        icons = (ROOT / "templates" / "_portal_icones.html").read_text(encoding="utf-8-sig")
        self.assertIn('name="csrf_token" value="{{ csrf_token }}"', login)
        self.assertIn("cp045_campaigns.css", page)
        self.assertIn("cp045_campaigns.js", page)
        self.assertIn("'megafone':", icons)
        self.assertTrue((ROOT / "static" / "cp045_campaigns.css").is_file())
        self.assertTrue((ROOT / "static" / "cp045_campaigns.js").is_file())

    def test_tls_modes_are_explicit_and_fail_closed(self):
        adapter = (ROOT / "cp045_admin.py").read_text(encoding="utf-8-sig")
        self.assertIn("CP045_CONNECTION_MODE", adapter)
        self.assertIn("render-internal", adapter)
        self.assertIn("external-verify-full", adapter)
        self.assertIn('query["sslmode"] = "require"', adapter)
        self.assertIn('query["sslmode"] = "verify-full"', adapter)
        self.assertIn("sslrootcert", adapter)
        self.assertIn("loopback-test", adapter)

    def test_migrations_are_versioned_and_atomic(self):
        schema = (ROOT / "migrations" / "001_cp045_campaigns_schema.sql").read_text(encoding="utf-8-sig")
        security = (ROOT / "migrations" / "002_cp045_security_roles.sql").read_text(encoding="utf-8-sig")
        self.assertEqual(sum(line.strip().upper() == "BEGIN;" for line in schema.splitlines()), 1)
        self.assertEqual(sum(line.strip().upper() == "COMMIT;" for line in schema.splitlines()), 1)
        self.assertIn("001_cp045_campaigns_schema", security)
        self.assertIn("REVOKE TEMPORARY ON DATABASE", security)
        self.assertIn("must run as the database owner or superuser", security)
        self.assertIn("GRANT cp045_owner TO CURRENT_USER WITH ADMIN TRUE, INHERIT FALSE, SET TRUE", security)
        self.assertIn("REVOKE cp045_owner FROM CURRENT_USER", security)
        self.assertIn("REVOKE CREATE ON SCHEMA public FROM cp045_owner", security)
        security003 = (ROOT / "migrations" / "003_cp045_privilege_hardening.sql").read_text(encoding="utf-8-sig")
        self.assertEqual(sum(line.strip().upper() == "BEGIN;" for line in security003.splitlines()), 1)
        self.assertEqual(sum(line.strip().upper() == "COMMIT;" for line in security003.splitlines()), 1)
        self.assertIn("002_cp045_least_privilege_security", security003)
        self.assertIn("REVOKE CREATE ON SCHEMA public FROM PUBLIC, cp045_operador, cp045_owner", security003)
        self.assertIn("REVOKE TEMPORARY ON DATABASE", security003)
        self.assertIn("REVOKE ALL ON TABLE", security003)


if __name__ == "__main__":
    unittest.main(verbosity=2)
