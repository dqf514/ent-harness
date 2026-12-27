from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.finance import service
from app.modules.finance.schemas import (
    AccountCreate,
    AccountSetCreate,
    AccountSetUpdate,
    AccountUpdate,
    CashAccountCreate,
    CashAccountUpdate,
    CashTransactionCreate,
    PeriodAction,
    VoucherCreate,
    VoucherReview,
)
from app.modules.iam.deps import get_actor

router = APIRouter(prefix="/finance", tags=["finance"])


@router.get("/account-sets")
async def list_account_sets(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_account_sets(db, actor)


@router.post("/account-sets")
async def create_account_set(payload: AccountSetCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_account_set(db, actor, payload)


@router.patch("/account-sets/{account_set_id}")
async def update_account_set(account_set_id: str, payload: AccountSetUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_account_set(db, actor, account_set_id, payload)


@router.post("/account-sets/{account_set_id}/activate")
async def activate_account_set(account_set_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.activate_account_set(db, actor, account_set_id)


@router.get("/accounts")
async def list_accounts(
    include_inactive: bool = Query(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_accounts(db, actor, include_inactive=include_inactive)


@router.post("/accounts")
async def create_account(payload: AccountCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_account(db, actor, payload)


@router.patch("/accounts/{account_id}")
async def update_account(account_id: str, payload: AccountUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_account(db, actor, account_id, payload)


@router.get("/vouchers")
async def list_vouchers(
    status: str = Query(default=""), start: str = Query(default=""), end: str = Query(default=""),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_vouchers(db, actor, status=status, start=start, end=end)


@router.post("/vouchers")
async def create_voucher(payload: VoucherCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_voucher(db, actor, payload)


@router.get("/vouchers/{voucher_id}")
async def get_voucher(voucher_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.get_voucher(db, actor, voucher_id)


@router.put("/vouchers/{voucher_id}")
async def update_voucher(voucher_id: str, payload: VoucherCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_voucher(db, actor, voucher_id, payload)


@router.post("/vouchers/{voucher_id}/submit")
async def submit_voucher(voucher_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.submit_voucher(db, actor, voucher_id)


@router.post("/vouchers/{voucher_id}/review")
async def review_voucher(voucher_id: str, payload: VoucherReview, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.review_voucher(db, actor, voucher_id, payload)


@router.post("/vouchers/{voucher_id}/post")
async def post_voucher(voucher_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.post_voucher(db, actor, voucher_id)


@router.delete("/vouchers/{voucher_id}")
async def delete_voucher(voucher_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_voucher(db, actor, voucher_id)


@router.get("/periods")
async def list_periods(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_periods(db, actor)


@router.post("/periods/close")
async def close_period(payload: PeriodAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.close_period(db, actor, payload)


@router.post("/periods/reopen")
async def reopen_period(payload: PeriodAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.reopen_period(db, actor, payload)


@router.get("/cash/accounts")
async def list_cash_accounts(
    include_inactive: bool = Query(default=False),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_cash_accounts(db, actor, include_inactive=include_inactive)


@router.post("/cash/accounts")
async def create_cash_account(payload: CashAccountCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_cash_account(db, actor, payload)


@router.patch("/cash/accounts/{cash_account_id}")
async def update_cash_account(cash_account_id: str, payload: CashAccountUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_cash_account(db, actor, cash_account_id, payload)


@router.get("/cash/transactions")
async def list_cash_transactions(
    cash_account_id: str = Query(default=""), start: str = Query(default=""), end: str = Query(default=""),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_cash_transactions(db, actor, cash_account_id=cash_account_id, start=start, end=end)


@router.post("/cash/transactions")
async def create_cash_transaction(payload: CashTransactionCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_cash_transaction(db, actor, payload)


@router.get("/reports/trial-balance")
async def trial_balance(
    start: str = Query(default=""), end: str = Query(default=""),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.trial_balance(db, actor, start=start, end=end)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.finance_stats(db, actor)
