from __future__ import annotations

from datetime import date
from decimal import Decimal

import asyncpg

from crm.domain.models import MoneyReportOrderRow, MonthMoneyRow

# Заказ попадает в прибыль периода по дате закрытия (или возврата — с уже скорректированной
# комиссией). Календарная дата — по Москве (см. crm.domain.clock), не по UTC сервера.
_PERIOD_COND = """
o.commission_usd IS NOT NULL AND (
    (o.closed_at IS NOT NULL
        AND (o.closed_at AT TIME ZONE 'Europe/Moscow')::date BETWEEN $1 AND $2)
    OR (o.refunded_at IS NOT NULL
        AND (o.refunded_at AT TIME ZONE 'Europe/Moscow')::date BETWEEN $1 AND $2)
)
"""


class PgReportRepository:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    async def totals(self, date_from: date, date_to: date) -> tuple[Decimal, Decimal]:
        commissions = await self._conn.fetchval(
            f"SELECT COALESCE(SUM(o.commission_usd), 0) FROM orders o WHERE {_PERIOD_COND}",
            date_from,
            date_to,
        )
        ledger = await self._conn.fetchval(
            "SELECT COALESCE(SUM(income_usd), 0) FROM client_ledger "
            "WHERE entry_on BETWEEN $1 AND $2",
            date_from,
            date_to,
        )
        flights = await self._conn.fetchval(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM flights "
            "WHERE departed_on BETWEEN $1 AND $2",
            date_from,
            date_to,
        )
        return (commissions or Decimal("0")) + (ledger or Decimal("0")), flights or Decimal("0")

    async def money_orders(self, date_from: date, date_to: date) -> list[MoneyReportOrderRow]:
        rows = await self._conn.fetch(
            f"""
            SELECT o.id, o.client_id, c.name AS client_name, o.store, o.items,
                   o.commission_usd, o.closed_at, COALESCE(o.closed_at, o.refunded_at) AS sort_at
            FROM orders o JOIN clients c ON c.id = o.client_id
            WHERE {_PERIOD_COND}
            UNION ALL
            SELECT NULL, l.client_id, c.name, 'лента клиента',
                   COALESCE(l.comment, CASE l.kind WHEN 'delivery' THEN 'Доставка' ELSE 'Закупка' END),
                   l.income_usd, l.entry_on::timestamp AT TIME ZONE 'Europe/Moscow',
                   l.entry_on::timestamp AT TIME ZONE 'Europe/Moscow'
            FROM client_ledger l JOIN clients c ON c.id = l.client_id
            WHERE l.income_usd > 0 AND l.entry_on BETWEEN $1 AND $2
            ORDER BY sort_at DESC
            """,
            date_from,
            date_to,
        )
        return [
            MoneyReportOrderRow(
                id=r["id"],
                client_id=r["client_id"],
                client_name=r["client_name"],
                store=r["store"],
                items=r["items"],
                commission_usd=r["commission_usd"],
                closed_at=r["closed_at"],
            )
            for r in rows
        ]

    async def months(self, date_from: date, date_to: date) -> list[MonthMoneyRow]:
        commission_rows = await self._conn.fetch(
            f"""
            SELECT to_char(
                       date_trunc(
                           'month',
                           COALESCE(o.closed_at, o.refunded_at) AT TIME ZONE 'Europe/Moscow'
                       ),
                       'YYYY-MM'
                   ) AS month,
                   SUM(o.commission_usd) AS total
            FROM orders o WHERE {_PERIOD_COND}
            GROUP BY 1
            """,
            date_from,
            date_to,
        )
        ledger_rows = await self._conn.fetch(
            """
            SELECT to_char(date_trunc('month', entry_on), 'YYYY-MM') AS month,
                   SUM(income_usd) AS total
            FROM client_ledger WHERE entry_on BETWEEN $1 AND $2
            GROUP BY 1
            """,
            date_from,
            date_to,
        )
        flight_rows = await self._conn.fetch(
            """
            SELECT to_char(date_trunc('month', departed_on), 'YYYY-MM') AS month,
                   SUM(cost_usd) AS total
            FROM flights WHERE departed_on BETWEEN $1 AND $2
            GROUP BY 1
            """,
            date_from,
            date_to,
        )
        months: dict[str, dict[str, Decimal]] = {}
        for r in commission_rows:
            months.setdefault(r["month"], {})["commissions"] = r["total"] or Decimal("0")
        for r in ledger_rows:
            bucket = months.setdefault(r["month"], {})
            bucket["commissions"] = bucket.get("commissions", Decimal("0")) + (
                r["total"] or Decimal("0")
            )
        for r in flight_rows:
            months.setdefault(r["month"], {})["flights"] = r["total"] or Decimal("0")
        return [
            MonthMoneyRow(
                month=month,
                commissions_usd=data.get("commissions", Decimal("0")),
                flights_cost_usd=data.get("flights", Decimal("0")),
            )
            for month, data in sorted(months.items())
        ]
