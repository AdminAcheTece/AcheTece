"""CP-04.3: SQLAlchemy repository for promotional campaigns.

This module is additive and is not registered by main.py. It contains no
Mercado Pago SDK, HTTP client, psql subprocess, or automatic scheduler.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from typing import Any

try:
    from sqlalchemy import text as _sql_text
except ImportError:  # Allows isolated unit tests with a fake connection.
    def _sql_text(statement: str) -> str:
        return statement


_CAMPAIGN_FIELDS = {"id", "name", "description", "limit", "months", "cents", "start", "end"}
_ID_RE = re.compile(r"^[1-9][0-9]{0,17}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")

_LIST_SQL = r"""
SELECT
    c.id::text AS id,
    c.nome AS name,
    c.descricao AS description,
    c.limite_vagas AS "limit",
    c.meses_gratis AS months,
    c.mensalidade_centavos AS cents,
    c.status,
    COALESCE(to_char(c.inicio_em AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD"T"HH24:MI'), '') AS start,
    COALESCE(to_char(c.fim_adesoes_em AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD"T"HH24:MI'), '') AS "end",
    false AS linked, -- Provider activation is deliberately disabled in CP-04.3.
    (SELECT count(*) FROM public.campanhas_adesoes a
       WHERE a.campanha_id=c.id AND a.confirmada_em IS NOT NULL) AS confirmed,
    (SELECT count(*) FROM public.campanhas_adesoes a
       WHERE a.campanha_id=c.id AND a.confirmada_em IS NULL
         AND a.status IN ('reservada','aguardando_provedor','reconciliacao')) AS reserved,
    COALESCE((
      SELECT json_agg(json_build_object(
        'code', 'M-' || lpad(a.empresa_id::text, 6, '0'),
        'name', COALESCE(NULLIF(btrim(e.apelido), ''), NULLIF(btrim(e.nome), ''), 'Empresa ' || a.empresa_id::text),
        'status', CASE a.status
          WHEN 'autorizada' THEN 'Autorizada'
          WHEN 'paga' THEN 'Paga'
          WHEN 'reservada' THEN 'Reservada'
          WHEN 'cancelada' THEN 'Cancelada'
          WHEN 'expirada' THEN 'Expirada'
          WHEN 'rejeitada' THEN 'Rejeitada'
          WHEN 'reconciliacao' THEN 'Em reconciliação'
          ELSE 'Aguardando provedor' END,
        'auth', COALESCE(to_char(a.confirmada_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI'), '—'),
        'end', COALESCE(to_char(a.gratuidade_fim_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI'), '—'),
        'charge', 'Não consultada — integração financeira não habilitada',
        'mp', CASE WHEN a.mp_assinatura_id IS NULL THEN 'Integração não habilitada'
                   ELSE 'Identificador registrado — situação externa não consultada' END
      ) ORDER BY a.id)
      FROM public.campanhas_adesoes a
      LEFT JOIN public.empresa e ON e.id=a.empresa_id
      WHERE a.campanha_id=c.id
    ), '[]'::json) AS people,
    false AS accepting, -- New signups remain blocked until a separately approved provider integration.
    COALESCE((
      SELECT json_agg(
        to_char(ev.criado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI:SS')
        || ' - ' || CASE ev.tipo
          WHEN 'admin_campanha_criada' THEN 'Rascunho criado'
          WHEN 'admin_campanha_editada' THEN 'Rascunho editado'
          WHEN 'admin_campanha_suspensa' THEN 'Campanha suspensa'
          WHEN 'admin_campanha_encerrada' THEN 'Campanha encerrada'
          WHEN 'reserva_expirada_prazo' THEN 'Reserva expirada pelo prazo'
          ELSE ev.tipo END
        || ' - ' || COALESCE(ev.admin_actor, 'sistema')
        ORDER BY ev.id DESC)
      FROM public.campanhas_eventos ev WHERE ev.campanha_id=c.id
    ), '[]'::json) AS events
FROM public.campanhas_promocionais c
ORDER BY c.id::bigint;
"""


class CampaignRepository:
    """Persistence adapter using the application's SQLAlchemy engine."""

    def __init__(self, engine: Any):
        if engine is None:
            raise ValueError("Engine de banco de dados obrigatório.")
        self.engine = engine

    @staticmethod
    def _decode_json(value: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (ValueError, TypeError):
                return []
        return value if value is not None else []

    @staticmethod
    def _local_datetime(value: Any, field: str):
        if value == "":
            return None
        if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
            raise ValueError(f"Data inválida: {field}.")
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M")
        except ValueError as exc:
            raise ValueError(f"Data inválida: {field}.") from exc

    @staticmethod
    def _validate_actor(actor: Any) -> str:
        if not isinstance(actor, str) or not 1 <= len(actor.strip()) <= 160 or "\x00" in actor:
            raise ValueError("Identidade administrativa inválida.")
        return actor.strip()

    @classmethod
    def _validate_campaign(cls, data: Any, actor: Any) -> dict[str, Any]:
        if not isinstance(data, dict) or set(data) != _CAMPAIGN_FIELDS:
            raise ValueError("Campos da campanha inválidos.")
        ident = data["id"]
        if ident is not None and (not isinstance(ident, str) or not _ID_RE.fullmatch(ident)):
            raise ValueError("Identificador inválido.")
        for field, low, high in (("limit", 1, 10000), ("months", 1, 60), ("cents", 1, 9_999_999)):
            value = data[field]
            if type(value) is not int or not low <= value <= high:
                raise ValueError("Condições comerciais inválidas.")
        name = data["name"]
        description = data["description"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160:
            raise ValueError("Nome da campanha inválido.")
        if not isinstance(description, str) or len(description) > 2000:
            raise ValueError("Descrição da campanha inválida.")
        if "\x00" in name + description:
            raise ValueError("Texto contém caractere inválido.")
        start = cls._local_datetime(data["start"], "início")
        end = cls._local_datetime(data["end"], "encerramento")
        if end is not None and (start is None or end <= start):
            raise ValueError("Encerramento deve ser posterior ao início.")
        return {
            "id": int(ident) if ident is not None else None,
            "name": name.strip(),
            "description": description,
            "limit": data["limit"],
            "months": data["months"],
            "cents": data["cents"],
            "start": start,
            "end": end,
            "actor": cls._validate_actor(actor),
        }

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            result = connection.execute(_sql_text(_LIST_SQL))
            rows = result.mappings().all()
        campaigns = []
        for row in rows:
            item = dict(row)
            item["people"] = self._decode_json(item.get("people"))
            item["events"] = self._decode_json(item.get("events"))
            campaigns.append(item)
        return campaigns

    def save_campaign(self, data: dict[str, Any], actor: str) -> str:
        values = self._validate_campaign(data, actor)
        statement = _sql_text("""
            SELECT public.cp_admin_save(
                :id, :name, :description, :limit, :months, :cents,
                CAST(:start AS timestamp) AT TIME ZONE 'America/Sao_Paulo',
                CAST(:end AS timestamp) AT TIME ZONE 'America/Sao_Paulo',
                :actor
            )
        """)
        with self.engine.begin() as connection:
            result = connection.execute(statement, values)
            ident = result.scalar_one()
        return str(ident)

    def transition_campaign(self, data: dict[str, Any], actor: str) -> str:
        if not isinstance(data, dict) or set(data) != {"id", "action", "confirmed"}:
            raise ValueError("Campos da transição inválidos.")
        ident = data["id"]
        action = data["action"]
        if not isinstance(ident, str) or not _ID_RE.fullmatch(ident):
            raise ValueError("Identificador inválido.")
        if action not in ("suspender", "encerrar") or data["confirmed"] is not True:
            raise ValueError("Ação inválida ou não confirmada.")
        statement = _sql_text("SELECT public.cp_admin_transition(:id, :action, :actor, true)")
        with self.engine.begin() as connection:
            result = connection.execute(statement, {
                "id": int(ident), "action": action, "actor": self._validate_actor(actor)
            })
            status = result.scalar_one()
        return str(status)

    def expire_due_reservations(self, batch_size: int = 500) -> int:
        """Expire only untouched `reservada` rows; never query or mutate provider states.

        Intended for a separately configured trusted scheduler/worker. It is not
        called by page views, the admin API, or application startup.
        """
        if type(batch_size) is not int or not 1 <= batch_size <= 5000:
            raise ValueError("Tamanho do lote inválido.")
        with self.engine.begin() as connection:
            result = connection.execute(
                _sql_text("SELECT public.cp043_expire_reservations(:batch_size)"),
                {"batch_size": batch_size},
            )
            count = result.scalar_one()
        return int(count)

    @staticmethod
    def _safe_csv_cell(value: Any) -> str:
        cell = "" if value is None else str(value)
        if cell.lstrip(" \t\r\n").startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
            return "'" + cell
        return cell

    def export_csv(self, campaign_id: str) -> bytes:
        if not isinstance(campaign_id, str) or not _ID_RE.fullmatch(campaign_id):
            raise KeyError("Campanha não encontrada.")
        campaign = next((row for row in self.list_campaigns() if row["id"] == campaign_id), None)
        if campaign is None:
            raise KeyError("Campanha não encontrada.")
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_ALL)
        writer.writerow(("Código", "Malharia", "Situação", "Autorização", "Fim da gratuidade", "Primeira cobrança prevista", "Mercado Pago"))
        for person in campaign.get("people", []):
            writer.writerow([
                self._safe_csv_cell(person.get("code")),
                self._safe_csv_cell(person.get("name")),
                self._safe_csv_cell(person.get("status")),
                self._safe_csv_cell(person.get("auth")),
                self._safe_csv_cell(person.get("end")),
                self._safe_csv_cell(person.get("charge")),
                self._safe_csv_cell(person.get("mp")),
            ])
        return buffer.getvalue().encode("utf-8-sig")
