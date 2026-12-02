"""Rutas de cargos recurrentes y recordatorios de gastos agendados."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import RecurringCreate, RecurringPayRequest, RecurringUpdate
from ..security import get_current_user
from ..services import finance_service

router = APIRouter(prefix="/api/v1", tags=["Cargos Recurrentes y Recordatorios"])


@router.get("/recurring")
def list_recurring(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = finance_service.list_recurring(db, current_user.id)
    return {"count": len(items), "recurring_charges": items}


@router.post("/recurring", status_code=201)
def create_recurring(
    payload: RecurringCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.create_recurring(db, current_user.id, payload)


@router.put("/recurring/{rec_id}")
def update_recurring(
    rec_id: int,
    payload: RecurringUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.update_recurring(db, current_user.id, rec_id, payload)


@router.delete("/recurring/{rec_id}")
def delete_recurring(
    rec_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.delete_recurring(db, current_user.id, rec_id)


@router.post("/recurring/{rec_id}/pay")
def pay_recurring(
    rec_id: int,
    payload: RecurringPayRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.pay_recurring_charge(db, current_user.id, rec_id, payload)


@router.get("/reminders")
def get_reminders(
    days_ahead: int = Query(default=35, ge=1, le=180),
    reference_date: Optional[date] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return finance_service.list_reminders(db, current_user.id, days_ahead, reference_date)
