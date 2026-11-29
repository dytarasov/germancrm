from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import Any

from crm.application.interfaces.repositories import ClientRepository, LedgerRepository
from crm.application.interfaces.uow import UnitOfWork
from crm.domain.clock import business_today
from crm.domain.enums import LedgerKind
from crm.domain.exceptions import DomainValidationError, NotFoundError
from crm.domain.models import LedgerEntry

_ZERO = Decimal("0")
_MONEY = ("purchase_usd", "income_usd", "paid_usd")


def _normalize(fields: dict[str, Any]) -> dict[str, Any]:
    """Оставляет у строки только суммы, осмысленные для её вида, и проверяет обязательную."""
    kind = LedgerKind(fields["kind"])
    out = {**fields, "kind": kind.value}
    for key in _MONEY:
        out[key] = out.get(key) or _ZERO
    if kind is LedgerKind.PAYMENT:
        out.update(purchase_usd=_ZERO, income_usd=_ZERO, weight_kg=None)
        if out["paid_usd"] <= 0:
            raise DomainValidationError("Сумма оплаты должна быть больше нуля")
    elif kind is LedgerKind.PURCHASE:
        out.update(paid_usd=_ZERO, weight_kg=None)
        if out["purchase_usd"] <= 0:
            raise DomainValidationError("Сумма закупки должна быть больше нуля")
    else:
        out.update(purchase_usd=_ZERO, paid_usd=_ZERO)
        if out["income_usd"] <= 0:
            raise DomainValidationError("Цена доставки должна быть больше нуля")
    return out


class LedgerService:
    def __init__(self, ledger: LedgerRepository, clients: ClientRepository, uow: UnitOfWork) -> None:
        self._ledger = ledger
        self._clients = clients
        self._uow = uow

    async def add(self, client_id: int, fields: dict[str, Any]) -> LedgerEntry:
        fields = _normalize({**fields, "entry_on": fields.get("entry_on") or business_today()})
        async with self._uow:
            if await self._clients.get(client_id) is None:
                raise NotFoundError.entity("Клиент", client_id)
            return await self._ledger.add(client_id=client_id, fields=fields)

    async def update(self, entry_id: int, fields: dict[str, Any]) -> LedgerEntry:
        async with self._uow:
            current = await self._ledger.get(entry_id)
            if current is None:
                raise NotFoundError.entity("Строка ленты", entry_id)
            if fields.get("entry_on", current.entry_on) is None:
                raise DomainValidationError("Дата обязательна")
            base = {k: v for k, v in asdict(current).items() if k not in ("id", "client_id", "created_at")}
            merged = _normalize({**base, **fields})
            entry = await self._ledger.update(entry_id, merged)
        assert entry is not None
        return entry

    async def delete(self, entry_id: int) -> None:
        async with self._uow:
            if await self._ledger.get(entry_id) is None:
                raise NotFoundError.entity("Строка ленты", entry_id)
            await self._ledger.delete(entry_id)
