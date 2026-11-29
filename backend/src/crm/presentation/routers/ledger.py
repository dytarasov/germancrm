from __future__ import annotations

from dishka import FromDishka
from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends

from crm.application.services.ledger_service import LedgerService
from crm.presentation.auth import require_auth
from crm.presentation.mappers.api_mappers import ledger_to_out
from crm.presentation.schemas.clients import LedgerEntryOut, LedgerEntryUpdate

router = APIRouter(
    prefix="/api/ledger",
    tags=["ledger"],
    route_class=DishkaRoute,
    dependencies=[Depends(require_auth)],
)


@router.patch("/{entry_id}", response_model=LedgerEntryOut)
async def update_ledger_entry(
    entry_id: int, payload: LedgerEntryUpdate, svc: FromDishka[LedgerService]
) -> LedgerEntryOut:
    return ledger_to_out(await svc.update(entry_id, payload.model_dump(exclude_unset=True)))


@router.delete("/{entry_id}", status_code=204)
async def delete_ledger_entry(entry_id: int, svc: FromDishka[LedgerService]) -> None:
    await svc.delete(entry_id)
