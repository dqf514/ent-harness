from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import get_db
from app.modules.iam.deps import get_actor
from app.modules.people import service
from app.modules.people.schemas import (
    ContractTerminate,
    EmployeeContractCreate,
    EmployeeCreate,
    EmployeeOffboard,
    EmployeeProbationPass,
    EmployeeTransfer,
    EmployeeUpdate,
)

router = APIRouter(prefix="/people", tags=["people"])


@router.get("/employees")
async def employees(
    q: str = Query(default=""), status: str = Query(default=""), department_id: str = Query(default=""),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_employees(db, actor, q=q, status=status, department_id=department_id)


@router.post("/employees")
async def create_employee(payload: EmployeeCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_employee(db, actor, payload)


@router.get("/employees/{employee_id}")
async def get_employee(employee_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.get_employee(db, actor, employee_id)


@router.patch("/employees/{employee_id}")
async def update_employee(employee_id: str, payload: EmployeeUpdate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.update_employee(db, actor, employee_id, payload)


@router.post("/employees/{employee_id}/transfer")
async def transfer_employee(employee_id: str, payload: EmployeeTransfer, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.transfer_employee(db, actor, employee_id, payload)


@router.post("/employees/{employee_id}/probation-pass")
async def pass_probation(employee_id: str, payload: EmployeeProbationPass, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.pass_probation(db, actor, employee_id, payload)


@router.post("/employees/{employee_id}/offboard")
async def offboard_employee(employee_id: str, payload: EmployeeOffboard, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.offboard_employee(db, actor, employee_id, payload)


@router.post("/employees/{employee_id}/rehire")
async def rehire_employee(employee_id: str, payload: EmployeeOffboard, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.rehire_employee(db, actor, employee_id, payload)


@router.get("/contracts")
async def contracts(
    expiring_days: int = Query(default=0, ge=0, le=365),
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db),
) -> dict:
    return await service.list_contracts(db, actor, expiring_days=expiring_days)


@router.post("/employees/{employee_id}/contracts")
async def create_contract(employee_id: str, payload: EmployeeContractCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.create_contract(db, actor, employee_id, payload)


@router.post("/contracts/{contract_id}/terminate")
async def terminate_contract(contract_id: str, payload: ContractTerminate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.terminate_contract(db, actor, contract_id, payload)


@router.get("/stats")
async def stats(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)) -> dict:
    return await service.people_stats(db, actor)
