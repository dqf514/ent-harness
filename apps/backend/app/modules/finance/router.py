from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.finance import service
from app.modules.finance.schemas import AccountCreate, AccountSetCreate, VoucherCreate
from app.modules.iam.deps import get_actor

router = APIRouter(prefix="/finance", tags=["finance"])


@router.get("/account-sets")
async def list_account_sets(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_account_sets(db, actor)


@router.post("/account-sets")
async def create_account_set(
    payload: AccountSetCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_account_set(db, actor, payload)


@router.post("/account-sets/{account_set_id}/activate")
async def activate_account_set(
    account_set_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.activate_account_set(db, actor, account_set_id)


@router.get("/accounts")
async def list_accounts(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_accounts(db, actor)


@router.post("/accounts")
async def create_account(
    payload: AccountCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_account(db, actor, payload)


@router.get("/vouchers")
async def list_vouchers(
    status: str = Query(default=""),
    start: str = Query(default=""),
    end: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_vouchers(db, actor, status=status, start=start, end=end)


@router.post("/vouchers")
async def create_voucher(
    payload: VoucherCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.create_voucher(db, actor, payload)


@router.get("/vouchers/{voucher_id}")
async def get_voucher(
    voucher_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.get_voucher(db, actor, voucher_id)


@router.post("/vouchers/{voucher_id}/post")
async def post_voucher(
    voucher_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.post_voucher(db, actor, voucher_id)


@router.delete("/vouchers/{voucher_id}")
async def delete_voucher(
    voucher_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.delete_voucher(db, actor, voucher_id)


@router.get("/reports/trial-balance")
async def trial_balance(
    start: str = Query(default=""),
    end: str = Query(default=""),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.trial_balance(db, actor, start=start, end=end)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.finance_stats(db, actor)
