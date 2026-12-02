"""Rutas CRUD de ingresos y gastos con soporte de Idempotency-Key y Pila LIFO."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Transaction, User
from ..schemas import TransactionCreate, TransactionUpdate
from ..security import get_current_user
from ..services import finance_service

router = APIRouter(prefix="/api/v1/transactions", tags=["Ingresos y Gastos"])


@router.get("")
def list_transactions(
    month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    tx_type: Optional[str] = None,
    subtype: Optional[str] = None,
    account_id: Optional[int] = None,
    category_id: Optional[int] = None,
    include_voided: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = finance_service.list_transactions(
        db=db,
        user_id=current_user.id,
        month=month,
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        subtype=subtype,
        account_id=account_id,
        category_id=category_id,
        include_voided=include_voided,
    )
    return {"count": len(items), "transactions": items}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data, is_replay = finance_service.create_transaction(
        db=db,
        user_id=current_user.id,
        payload=payload,
        idempotency_key=idempotency_key,
        source="manual",
        record_in_stack=True,
    )
    if is_replay:
        response.status_code = status.HTTP_200_OK
    return {"idempotent_replay": is_replay, "transaction": data}


@router.get("/{tx_id}")
def get_transaction(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.scalar(
        select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == current_user.id)
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado.")
    return finance_service.serialize_transaction(db, tx)


@router.put("/{tx_id}")
def update_transaction(
    tx_id: int,
    payload: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"transaction": finance_service.update_transaction(db, current_user.id, tx_id, payload)}


@router.delete("/{tx_id}")
def delete_transaction(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.void_transaction(db, current_user.id, tx_id)
