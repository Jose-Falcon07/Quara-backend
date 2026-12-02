"""Rutas de deudas, reporte de saldos y abonos atómicos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Debt, User
from ..schemas import DebtCreate, DebtPaymentCreate, DebtUpdate
from ..security import get_current_user
from ..services import finance_service

router = APIRouter(prefix="/api/v1/debts", tags=["Deudas y Pagos"])


@router.get("")
def list_debts(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"debts": finance_service.list_debts(db, current_user.id)}


@router.get("/report")
def debt_report(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return finance_service.get_debts_report(db, current_user.id)


@router.post("", status_code=201)
def create_debt(
    payload: DebtCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.create_debt(db, current_user.id, payload)


@router.get("/{debt_id}")
def get_debt(
    debt_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    debt = db.scalar(
        select(Debt).where(Debt.id == debt_id, Debt.user_id == current_user.id, Debt.is_active.is_(True))
    )
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    return {
        "debt": finance_service.serialize_debt(db, debt),
        "payments": finance_service.list_debt_payments(db, current_user.id, debt_id),
    }


@router.put("/{debt_id}")
def update_debt(
    debt_id: int,
    payload: DebtUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.update_debt(db, current_user.id, debt_id, payload)


@router.post("/{debt_id}/payments", status_code=201)
def register_payment(
    debt_id: int,
    payload: DebtPaymentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.register_debt_payment(db, current_user.id, debt_id, payload)


@router.get("/{debt_id}/payments")
def get_payments(
    debt_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"payments": finance_service.list_debt_payments(db, current_user.id, debt_id)}
