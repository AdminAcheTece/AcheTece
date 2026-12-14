"""CP-04.3: explicit integration gate tests; no app or provider is contacted."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cp043_integration import register_campaign_admin


class FakeEngine:
    def __init__(self, dialect):
        self.dialect = type("Dialect", (), {"name": dialect})()


class FakeApp:
    def __init__(self, config=None):
        self.config = dict(config or {})
        self.blueprints = {}

    def register_blueprint(self, blueprint):
        name = getattr(blueprint, "name", "cp_admin_api")
        if name in self.blueprints:
            raise RuntimeError("duplicate blueprint")
        self.blueprints[name] = blueprint


def helpers():
    return dict(
        is_admin=lambda: False,
        csrf_token=lambda: "token",
        validate_csrf=lambda: None,
        actor=lambda: None,
    )


class IntegrationGateTests(unittest.TestCase):
    def test_01_disabled_by_default_has_no_side_effects(self):
        app = FakeApp()
        result = register_campaign_admin(app, FakeEngine("postgresql"), **helpers())
        self.assertIsNone(result)
        self.assertEqual(app.config, {})
        self.assertEqual(app.blueprints, {})

    def test_02_strong_secret_required(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "CP_ADMIN_LOGIN_CSRF_READY": True, "SECRET_KEY": "dev-key-unsafe"})
        with self.assertRaises(RuntimeError):
            register_campaign_admin(app, FakeEngine("postgresql"), **helpers())
        self.assertEqual(app.blueprints, {})

    def test_03_postgresql_required(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "CP_ADMIN_LOGIN_CSRF_READY": True, "SECRET_KEY": "x" * 64})
        with self.assertRaises(RuntimeError):
            register_campaign_admin(app, FakeEngine("sqlite"), **helpers())
        self.assertEqual(app.blueprints, {})

    def test_04_login_csrf_marker_is_required(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "SECRET_KEY": "x" * 64})
        with self.assertRaises(RuntimeError):
            register_campaign_admin(app, FakeEngine("postgresql"), **helpers())
        self.assertEqual(app.blueprints, {})

    def test_05_authentication_helpers_required(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "CP_ADMIN_LOGIN_CSRF_READY": True, "SECRET_KEY": "x" * 64})
        bad = helpers()
        bad["is_admin"] = None
        with self.assertRaises(RuntimeError):
            register_campaign_admin(app, FakeEngine("postgresql"), **bad)
        self.assertEqual(app.blueprints, {})

    def test_06_registration_is_explicit_and_sets_api_flag(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "CP_ADMIN_LOGIN_CSRF_READY": True, "SECRET_KEY": "x" * 64})
        repo = register_campaign_admin(app, FakeEngine("postgresql"), **helpers())
        self.assertIsNotNone(repo)
        self.assertIn("cp_admin_api", app.blueprints)
        self.assertIs(app.config["CP_ADMIN_API_ENABLED"], True)

    def test_07_duplicate_registration_is_rejected(self):
        app = FakeApp({"CP_CAMPAIGNS_ADMIN_ENABLED": True, "CP_ADMIN_LOGIN_CSRF_READY": True, "SECRET_KEY": "x" * 64})
        register_campaign_admin(app, FakeEngine("postgresql"), **helpers())
        with self.assertRaises(RuntimeError):
            register_campaign_admin(app, FakeEngine("postgresql"), **helpers())


if __name__ == "__main__":
    unittest.main(verbosity=2)
