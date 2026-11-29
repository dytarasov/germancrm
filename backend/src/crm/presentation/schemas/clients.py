from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from crm.presentation.schemas.orders import OrderListItemOut


class ClientCreate(BaseModel):
    name: str = Field(min_length=1)
    contacts: str | None = None
    telegram_url: str | None = None
    note: str | None = None


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    contacts: str | None = None
    telegram_url: str | None = None
    note: str | None = None


class ClientOut(BaseModel):
    id: int
    name: str
    contacts: str | None
    telegram_url: str | None
    note: str | None
    created_at: datetime


class ClientListItemOut(BaseModel):
    id: int
    name: str
    contacts: str | None
    telegram_url: str | None
    active_orders: int
    debt_usd: Decimal


class ClientDetailOut(BaseModel):
    client: ClientOut
    orders: list[OrderListItemOut]
    debt_usd: Decimal
    earned_usd: Decimal
    ledger: list[LedgerEntryOut]


class LedgerEntryIn(BaseModel):
    kind: Literal["purchase", "delivery", "payment"]
    entry_on: date | None = None
    purchase_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    income_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    paid_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    weight_kg: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)
    comment: str | None = None


class LedgerEntryUpdate(BaseModel):
    kind: Literal["purchase", "delivery", "payment"] | None = None
    entry_on: date | None = None
    purchase_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    income_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    paid_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    weight_kg: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)
    comment: str | None = None


class LedgerEntryOut(BaseModel):
    id: int
    client_id: int
    entry_on: date
    kind: str
    purchase_usd: Decimal
    income_usd: Decimal
    paid_usd: Decimal
    weight_kg: Decimal | None
    comment: str | None
