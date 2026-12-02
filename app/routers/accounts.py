"""Rutas de cuentas, saldos, transferencias y categorías."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Account, User
from ..schemas import AccountCreate, CategoryCreate, TransferCreate
from ..security import get_current_user
from ..services import finance_service

router = APIRouter(prefix="/api/v1", tags=["Cuentas y Categorías"])


@router.get("/accounts")
def list_accounts(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = finance_service.list_accounts(db, current_user.id)
    total = sum(a["current_balance_num"] for a in items)
    return {"currency": current_user.currency, "total_balance": f"{total:.2f}", "accounts": items}


@router.post("/accounts", status_code=201)
def create_account(
    payload: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.create_account(db, current_user.id, payload)


@router.get("/accounts/{account_id}")
def get_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = db.scalar(
        select(Account).where(
            Account.id == account_id, Account.user_id == current_user.id, Account.is_active.is_(True)
        )
    )
    if acc is None:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada.")
    return finance_service.serialize_account(db, current_user.id, acc)


@router.post("/accounts/transfer", status_code=201)
def create_transfer(
    payload: TransferCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.transfer_between_accounts(db, current_user.id, payload)


@router.get("/categories")
def list_categories(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"categories": finance_service.list_categories(db, current_user.id)}


@router.post("/categories", status_code=201)
def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.create_category(db, current_user.id, payload)
