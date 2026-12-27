from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.sales import service
from app.modules.sales.schemas import (
    ContractCreate,
    ContractUpdate,
    InvoiceCreate,
    MilestoneComplete,
    MilestoneCreate,
    MilestoneUpdate,
    ReasonAction,
    ReceiptCreate,
)

router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/contracts")
async def contracts(status: str = Query(default=""), customer_id: str = Query(default=""), actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_contracts(db, actor, status=status, customer_id=customer_id)


@router.post("/contracts")
async def create_contract(payload: ContractCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_contract(db, actor, payload)


@router.get("/contracts/{contract_id}")
async def get_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.get_contract(db, actor, contract_id)


@router.patch("/contracts/{contract_id}")
async def update_contract(contract_id: str, payload: ContractUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_contract(db, actor, contract_id, payload)


@router.delete("/contracts/{contract_id}")
async def delete_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_contract(db, actor, contract_id)


@router.post("/contracts/{contract_id}/withdraw")
async def withdraw_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.withdraw_contract(db, actor, contract_id)


@router.post("/contracts/{contract_id}/submit")
async def submit_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.submit_contract(db, actor, contract_id)


@router.post("/contracts/{contract_id}/approve")
async def approve_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.approve_contract(db, actor, contract_id)


@router.post("/contracts/{contract_id}/complete")
async def complete_contract(contract_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.complete_contract(db, actor, contract_id)


@router.post("/contracts/{contract_id}/terminate")
async def terminate_contract(contract_id: str, payload: ReasonAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.terminate_contract(db, actor, contract_id, payload)


@router.post("/contracts/{contract_id}/milestones")
async def add_milestone(contract_id: str, payload: MilestoneCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.add_milestone(db, actor, contract_id, payload)


@router.patch("/milestones/{milestone_id}")
async def update_milestone(milestone_id: str, payload: MilestoneUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_milestone(db, actor, milestone_id, payload)


@router.delete("/milestones/{milestone_id}")
async def delete_milestone(milestone_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.delete_milestone(db, actor, milestone_id)


@router.post("/milestones/{milestone_id}/complete")
async def complete_milestone(milestone_id: str, payload: MilestoneComplete, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.complete_milestone(db, actor, milestone_id, payload)


@router.post("/contracts/{contract_id}/invoices")
async def create_invoice(contract_id: str, payload: InvoiceCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_invoice(db, actor, contract_id, payload)


@router.get("/invoices")
async def invoices(contract_id: str = Query(default=""), overdue_only: bool = Query(default=False), actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_invoices(db, actor, contract_id=contract_id, overdue_only=overdue_only)


@router.post("/invoices/{invoice_id}/void")
async def void_invoice(invoice_id: str, payload: ReasonAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.void_invoice(db, actor, invoice_id, payload)


@router.post("/contracts/{contract_id}/receipts")
async def create_receipt(contract_id: str, payload: ReceiptCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_receipt(db, actor, contract_id, payload)


@router.get("/receipts")
async def receipts(contract_id: str = Query(default=""), actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.list_receipts(db, actor, contract_id=contract_id)


@router.post("/receipts/{receipt_id}/reverse")
async def reverse_receipt(receipt_id: str, payload: ReasonAction, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.reverse_receipt(db, actor, receipt_id, payload)


@router.get("/summary")
async def summary(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.sales_summary(db, actor)
