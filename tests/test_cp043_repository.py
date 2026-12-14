"""CP-04.3: repository contract tests with a fake SQLAlchemy-compatible engine."""
import csv
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cp043_campaign_repository import CampaignRepository, _LIST_SQL


class FakeResult:
    def __init__(self, scalar=None, rows=None):
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one(self):
        return self._scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows


class FakeConnection:
    def __init__(self, engine):
        self.engine = engine

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, params=None):
        sql = str(statement)
        self.engine.calls.append((sql, params or {}))
        if "cp_admin_save" in sql:
            return FakeResult(scalar=41)
        if "cp_admin_transition" in sql:
            return FakeResult(scalar="suspensa")
        if "cp043_expire_reservations" in sql:
            return FakeResult(scalar=2)
        if "FROM public.campanhas_promocionais" in sql:
            return FakeResult(rows=self.engine.rows)
        raise AssertionError("SQL inesperado: " + sql[:100])


class FakeEngine:
    def __init__(self):
        self.calls = []
        self.rows = []

    def begin(self):
        return FakeConnection(self)

    def connect(self):
        return FakeConnection(self)


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.repo = CampaignRepository(self.engine)
        self.data = {
            "id": None,
            "name": "Campanha CP043",
            "description": "Teste local",
            "limit": 10,
            "months": 6,
            "cents": 3700,
            "start": "2027-01-10T10:00",
            "end": "",
        }

    def test_01_save_uses_parameterized_stored_function(self):
        hostile = "Promo'); DROP TABLE empresa; --"
        data = {**self.data, "name": hostile}
        self.assertEqual(self.repo.save_campaign(data, "admin@example.invalid"), "41")
        sql, params = self.engine.calls[-1]
        self.assertIn("cp_admin_save", sql)
        self.assertNotIn(hostile, sql)
        self.assertEqual(params["name"], hostile)
        self.assertEqual(params["actor"], "admin@example.invalid")
        self.assertEqual(params["start"].isoformat(), "2027-01-10T10:00:00")

    def test_02_invalid_commercial_terms_never_reach_database(self):
        with self.assertRaises(ValueError):
            self.repo.save_campaign({**self.data, "limit": 0}, "admin@example.invalid")
        self.assertEqual(self.engine.calls, [])

    def test_03_invalid_date_range_never_reaches_database(self):
        data = {**self.data, "start": "2027-01-10T10:00", "end": "2027-01-09T10:00"}
        with self.assertRaises(ValueError):
            self.repo.save_campaign(data, "admin@example.invalid")
        self.assertEqual(self.engine.calls, [])

    def test_04_actor_length_is_bounded(self):
        with self.assertRaises(ValueError):
            self.repo.save_campaign(self.data, "x" * 161)
        self.assertEqual(self.engine.calls, [])

    def test_05_transition_requires_confirmation_and_valid_action(self):
        with self.assertRaises(ValueError):
            self.repo.transition_campaign({"id": "1", "action": "suspender", "confirmed": False}, "admin@example.invalid")
        self.assertEqual(self.engine.calls, [])
        result = self.repo.transition_campaign({"id": "1", "action": "suspender", "confirmed": True}, "admin@example.invalid")
        self.assertEqual(result, "suspensa")
        self.assertEqual(self.engine.calls[-1][1]["id"], 1)

    def test_06_expiration_batch_is_bounded(self):
        with self.assertRaises(ValueError):
            self.repo.expire_due_reservations(0)
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.repo.expire_due_reservations(50), 2)
        self.assertEqual(self.engine.calls[-1][1], {"batch_size": 50})

    def test_07_list_campaigns_decodes_json_fields(self):
        self.engine.rows = [{
            "id": "1", "name": "Teste", "description": "",
            "limit": 10, "months": 6, "cents": 3700,
            "status": "rascunho", "start": "", "end": "",
            "linked": False, "confirmed": 0, "reserved": 0,
            "people": '[{"code":"M-000001","name":"Malharia teste"}]',
            "events": '["Rascunho criado"]', "accepting": False,
        }]
        rows = self.repo.list_campaigns()
        self.assertEqual(rows[0]["people"][0]["code"], "M-000001")
        self.assertEqual(rows[0]["events"], ["Rascunho criado"])

    def test_08_csv_has_bom_and_formula_injection_protection(self):
        self.engine.rows = [{
            "id": "1", "name": "Teste", "description": "",
            "limit": 10, "months": 6, "cents": 3700,
            "status": "ativa", "start": "", "end": "",
            "linked": True, "confirmed": 1, "reserved": 0,
            "people": [{"code": "M-000001", "name": "=HYPERLINK('x')", "status": "Autorizada",
                        "auth": "01/01/2027", "end": "01/07/2027", "charge": "Não confirmada", "mp": "Não consultado"}],
            "events": [], "accepting": True,
        }]
        data = self.repo.export_csv("1")
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "'=HYPERLINK('x')")

    def test_09_invalid_campaign_identifier_not_found(self):
        with self.assertRaises(KeyError):
            self.repo.export_csv("1;DROP TABLE")
        self.assertEqual(self.engine.calls, [])

    def test_10_provider_activation_is_fail_closed(self):
        self.assertIn("false AS linked", _LIST_SQL)
        self.assertIn("false AS accepting", _LIST_SQL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
