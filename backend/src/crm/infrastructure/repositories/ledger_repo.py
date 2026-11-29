from __future__ import annotations

from typing import Any

import asyncpg

from crm.domain.models import LedgerEntry
from crm.infrastructure.mappers.db_mappers import record_to_ledger
from crm.infrastructure.repositories._sql import insert_clause, set_clause

_FIELDS = {"entry_on", "kind", "purchase_usd", "income_usd", "paid_usd", "weight_kg", "comment"}


class PgLedgerRepository:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    async def add(self, *, client_id: int, fields: dict[str, Any]) -> LedgerEntry:
        cols, params, values = insert_clause(fields, _FIELDS, start=2)
        row = await self._conn.fetchrow(
            f"INSERT INTO client_ledger (client_id, {cols}) VALUES ($1, {params}) RETURNING *",
            client_id,
            *values,
        )
        assert row is not None
        return record_to_ledger(row)

    async def get(self, entry_id: int) -> LedgerEntry | None:
        row = await self._conn.fetchrow("SELECT * FROM client_ledger WHERE id = $1", entry_id)
        return record_to_ledger(row) if row else None

    async def list_for_client(self, client_id: int) -> list[LedgerEntry]:
        rows = await self._conn.fetch(
            "SELECT * FROM client_ledger WHERE client_id = $1 ORDER BY entry_on, id", client_id
        )
        return [record_to_ledger(r) for r in rows]

    async def update(self, entry_id: int, fields: dict[str, Any]) -> LedgerEntry | None:
        if not fields:
            return await self.get(entry_id)
        clause, values = set_clause(fields, _FIELDS, start=2)
        row = await self._conn.fetchrow(
            f"UPDATE client_ledger SET {clause} WHERE id = $1 RETURNING *", entry_id, *values
        )
        return record_to_ledger(row) if row else None

    async def delete(self, entry_id: int) -> None:
        await self._conn.execute("DELETE FROM client_ledger WHERE id = $1", entry_id)
