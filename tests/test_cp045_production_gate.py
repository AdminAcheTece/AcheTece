"""CP045-PRD.5A production gate tests: least-privilege database adapter."""
import os
import unittest
from unittest.mock import patch
from cp045_admin import validate_production_config, create_campaign_engine


class FakeResult:
    def __init__(self, row=None, rows=None):
        self.row = row or {}
        self.rows = rows or []
    def mappings(self): return self
    def one(self): return self.row
    def all(self): return self.rows


class FakeConnection:
    def __init__(self, row, columns): self.row, self.columns = row, columns
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, statement):
        sql = str(statement)
        return FakeResult(self.row) if "current_database()" in sql else FakeResult(rows=self.columns)


class FakeEngine:
    class Dialect: name = "postgresql"
    dialect = Dialect()
    def __init__(self, row, columns): self.row, self.columns = row, columns
    def connect(self): return FakeConnection(self.row, self.columns)


class ProductionGateTests(unittest.TestCase):
    def setUp(self):
        true_fields = (
            "is_campaign_operator", "operator_role_safe", "owner_role_safe",
            "operator_not_owner_member", "operator_has_no_memberships", "operator_has_no_members", "owner_has_no_members",
            "owner_has_no_memberships", "owner_cannot_create_in_public_schema",
            "can_use_public_schema", "cannot_create_in_public_schema",
            "campaigns_table", "slots_table", "joins_table", "events_table", "notifications_table",
            "save_function", "transition_function", "terms_guard_function", "joins_guard_function",
            "expiry_function", "terms_guard_trigger", "joins_guard_trigger",
            "can_read_campaigns", "can_read_joins", "can_read_events", "can_read_companies",
            "cannot_write_campaigns_directly", "cannot_write_slots_directly",
            "cannot_write_joins_directly", "cannot_write_events_directly",
            "cannot_write_notifications_directly", "cannot_write_companies_directly",
            "owner_no_excess_campaign_privileges", "owner_no_excess_slots_privileges",
            "owner_no_write_joins", "owner_no_excess_events_privileges",
            "owner_no_notifications_privileges", "can_save", "can_transition",
            "cannot_expire_reservations", "cannot_execute_terms_guard", "cannot_execute_joins_guard",
            "save_owned_by_owner", "transition_owned_by_owner",
            "save_security_definer", "transition_security_definer",
            "terms_guard_invoker", "joins_guard_invoker", "expiry_invoker",
            "save_search_path_safe", "transition_search_path_safe", "terms_search_path_safe",
            "joins_search_path_safe", "expiry_search_path_safe",
            "owner_can_manage_campaigns", "owner_can_manage_slots", "owner_can_read_joins",
            "owner_can_insert_events", "owner_can_use_campaign_sequence", "owner_can_use_event_sequence",
            "operator_cannot_use_campaign_sequence", "operator_cannot_use_event_sequence",
            "operator_cannot_use_adhesion_sequence", "operator_cannot_use_notification_sequence",
            "owner_cannot_update_campaign_sequence", "owner_cannot_update_event_sequence",
            "owner_cannot_use_adhesion_sequence", "owner_cannot_use_notification_sequence",
            "cannot_write_companies_directly", "owner_no_excess_campaign_privileges",
            "owner_no_excess_slots_privileges", "owner_no_write_joins",
            "owner_no_excess_events_privileges", "owner_no_notifications_privileges",
        )
        self.row = {"database_name":"achetece_db", "database_user":"cp045_operador", "server_version_num":180007,
                    **{k: True for k in true_fields}}
        self.columns = [(t,c) for t,cs in {
            "campanhas_promocionais":{"id","nome","descricao","status","limite_vagas","meses_gratis","mensalidade_centavos","moeda","inicio_em","fim_adesoes_em","mp_plano_id","criado_em"},
            "campanhas_vagas":{"campanha_id","numero","limite_vagas"},
            "campanhas_adesoes":{"id","campanha_id","empresa_id","cnpj","status","reserva_expira_em","referencia_externa","liberacao_verificada_em","liberacao_motivo","confirmada_em","gratuidade_inicio_em","gratuidade_fim_em","mp_assinatura_id"},
            "campanhas_eventos":{"id","campanha_id","adesao_id","tipo","origem","chave_idempotencia","admin_actor","criado_em"},
            "campanhas_notificacoes":{"id","adesao_id","tipo","programada_em","status","tentativas","enviada_em"},
            "empresa":{"id","nome","apelido"},
        }.items() for c in cs]
        self.env = {"CP045_EXPECTED_DATABASE":"achetece_db"}

    def run_gate(self, row=None, **env):
        with patch.dict(os.environ, {**self.env, **env}, clear=True):
            return validate_production_config(FakeEngine(row or self.row, self.columns))

    def test_valid_database_identity_and_dedicated_role(self):
        result = self.run_gate()
        self.assertEqual(result["database"], "achetece_db")
        self.assertEqual(result["database_user"], "cp045_operador")

    def test_missing_expected_database_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(RuntimeError):
            validate_production_config(FakeEngine(self.row, self.columns))

    def test_wrong_database_fails_closed(self):
        with self.assertRaises(RuntimeError): self.run_gate({**self.row, "database_name":"other_db"})

    def test_wrong_database_user_fails_closed(self):
        with self.assertRaises(RuntimeError): self.run_gate({**self.row, "database_user":"achetece_app"})

    def test_old_postgres_fails_closed(self):
        with self.assertRaises(RuntimeError): self.run_gate({**self.row, "server_version_num":170000})

    def test_provider_flag_fails_closed(self):
        with self.assertRaises(RuntimeError): self.run_gate(CP045_PROVIDER_ENABLED="true")

    def test_public_signups_flag_fails_closed(self):
        with self.assertRaises(RuntimeError): self.run_gate(CP045_PUBLIC_SIGNUPS_ENABLED="true")

    def test_operator_role_must_be_restricted(self):
        for key in ("operator_role_safe", "operator_not_owner_member", "operator_has_no_memberships", "operator_has_no_members", "cannot_create_in_public_schema"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_owner_role_must_be_non_login_and_restricted(self):
        for key in ("owner_role_safe", "owner_has_no_members", "owner_has_no_memberships",
                    "owner_cannot_create_in_public_schema"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_direct_table_writes_must_be_blocked(self):
        for key in ("cannot_write_campaigns_directly", "cannot_write_slots_directly",
                    "cannot_write_joins_directly", "cannot_write_events_directly",
                    "cannot_write_notifications_directly"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_admin_functions_must_be_executable(self):
        for key in ("can_save", "can_transition"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_expiry_and_trigger_functions_must_not_be_executable_by_operator(self):
        for key in ("cannot_expire_reservations", "cannot_execute_terms_guard", "cannot_execute_joins_guard"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_admin_functions_must_be_security_definer_owned_by_owner(self):
        for key in ("save_owned_by_owner", "transition_owned_by_owner", "save_security_definer", "transition_security_definer"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_trigger_and_expiry_functions_must_remain_invoker(self):
        for key in ("terms_guard_invoker", "joins_guard_invoker", "expiry_invoker"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_all_functions_require_fixed_search_path(self):
        for key in ("save_search_path_safe", "transition_search_path_safe", "terms_search_path_safe", "joins_search_path_safe", "expiry_search_path_safe"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_owner_requires_minimum_table_and_sequence_rights(self):
        for key in ("owner_can_manage_campaigns", "owner_can_manage_slots", "owner_can_read_joins",
                    "owner_can_insert_events", "owner_can_use_campaign_sequence", "owner_can_use_event_sequence",
                    "owner_cannot_update_campaign_sequence", "owner_cannot_update_event_sequence",
                    "owner_cannot_use_adhesion_sequence", "owner_cannot_use_notification_sequence"):
            with self.subTest(key=key), self.assertRaises(RuntimeError): self.run_gate({**self.row, key:False})

    def test_company_table_must_be_read_only_to_operator(self):
        with self.assertRaises(RuntimeError):
            self.run_gate({**self.row, "cannot_write_companies_directly":False})

    def test_operator_must_not_access_campaign_sequences(self):
        for key in ("operator_cannot_use_campaign_sequence", "operator_cannot_use_event_sequence",
                    "operator_cannot_use_adhesion_sequence", "operator_cannot_use_notification_sequence"):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                self.run_gate({**self.row, key:False})

    def test_owner_must_have_only_minimum_table_rights(self):
        for key in ("owner_no_excess_campaign_privileges", "owner_no_excess_slots_privileges",
                    "owner_no_write_joins", "owner_no_excess_events_privileges",
                    "owner_no_notifications_privileges"):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                self.run_gate({**self.row, key:False})

    def test_missing_column_fails_closed(self):
        self.columns = [(t,c) for t,c in self.columns if not (t == "campanhas_eventos" and c == "admin_actor")]
        with self.assertRaises(RuntimeError): self.run_gate()

    def test_missing_notification_column_fails_closed(self):
        self.columns = [(t,c) for t,c in self.columns if not (t == "campanhas_notificacoes" and c == "programada_em")]
        with self.assertRaises(RuntimeError): self.run_gate()


class CampaignEngineTests(unittest.TestCase):
    def test_missing_url_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(RuntimeError):
            create_campaign_engine()

    def test_missing_connection_mode_fails_closed(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("postgresql://cp045_operador:secret@localhost:5432/achetece_db", "achetece_db")

    def test_non_postgres_url_fails_closed(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("sqlite:///x.db", "achetece_db", "render-internal")

    def test_wrong_database_fails_before_connect(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("postgresql://cp045_operador:secret@localhost:5432/other", "achetece_db", "render-internal")

    def test_wrong_login_fails_before_connect(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("postgresql://postgres:secret@localhost:5432/achetece_db", "achetece_db", "render-internal")

    def test_render_internal_requires_tls(self):
        import sqlalchemy
        marker = object()
        with patch.object(sqlalchemy, "create_engine", return_value=marker) as factory:
            result = create_campaign_engine("postgresql://cp045_operador:secret@dpg-test:5432/achetece_db", "achetece_db", "render-internal")
        self.assertIs(result, marker)
        self.assertEqual(factory.call_args.args[0].query["sslmode"], "require")
        self.assertTrue(factory.call_args.kwargs["pool_pre_ping"])
        self.assertEqual(factory.call_args.kwargs["connect_args"], {"connect_timeout":5})

    def test_render_internal_rejects_verify_full(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("postgresql://cp045_operador:secret@dpg-test:5432/achetece_db?sslmode=verify-full", "achetece_db", "render-internal")

    def test_external_mode_requires_verify_full_and_system_ca(self):
        import sqlalchemy, psycopg.pq
        marker = object()
        with patch.object(psycopg.pq, "version", return_value=160000):
            with patch.object(sqlalchemy, "create_engine", return_value=marker) as factory:
                result = create_campaign_engine("postgresql://cp045_operador:secret@db.example.com:5432/achetece_db", "achetece_db", "external-verify-full")
        self.assertIs(result, marker)
        self.assertEqual(factory.call_args.args[0].query["sslmode"], "verify-full")
        self.assertEqual(factory.call_args.args[0].query["sslrootcert"], "system")

    def test_external_mode_rejects_weaker_sslmode(self):
        with self.assertRaises(RuntimeError):
            create_campaign_engine("postgresql://cp045_operador:secret@db.example.com:5432/achetece_db?sslmode=require", "achetece_db", "external-verify-full")

    def test_external_mode_requires_libpq_16_for_system_ca(self):
        import sqlalchemy, psycopg.pq
        with patch.object(psycopg.pq, "version", return_value=150000):
            with patch.object(sqlalchemy, "create_engine") as factory:
                with self.assertRaises(RuntimeError):
                    create_campaign_engine("postgresql://cp045_operador:secret@db.example.com:5432/achetece_db", "achetece_db", "external-verify-full")
        factory.assert_not_called()

    def test_loopback_test_mode_is_restricted_to_disposable_homologation(self):
        import sqlalchemy
        marker = object()
        url = "postgresql://cp045_operador:secret@127.0.0.1:5432/achetece_cp045_prd5b?sslmode=disable"
        with patch.dict(os.environ, {"ED01_HOMOLOGACAO":"true"}, clear=True):
            with patch.object(sqlalchemy, "create_engine", return_value=marker) as factory:
                result = create_campaign_engine(url, "achetece_cp045_prd5b")
        self.assertIs(result, marker)
        self.assertEqual(factory.call_args.args[0].query["sslmode"], "disable")

    def test_loopback_test_mode_rejects_non_test_database(self):
        with patch.dict(os.environ, {"ED01_HOMOLOGACAO":"true"}, clear=True):
            with self.assertRaises(RuntimeError):
                create_campaign_engine("postgresql://cp045_operador:secret@127.0.0.1:5432/achetece_db", "achetece_db")


if __name__ == "__main__": unittest.main(verbosity=2)
