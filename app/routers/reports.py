"""Rutas de estados financieros (mensual/trimestral/semestral), control y proyecciones."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..security import get_current_user
from ..services import report_service

router = APIRouter(prefix="/api/v1", tags=["Reportes y Proyecciones"])


@router.get("/reports/statements")
def financial_statements(
    period: Literal["monthly", "quarterly", "semiannual"] = "monthly",
    reference_month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return report_service.get_financial_statement(
        db=db,
        user_id=current_user.id,
        period=period,
        reference_month=reference_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/reports/by-category")
def by_category(
    tx_type: Literal["income", "expense"] = "expense",
    month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return report_service.get_by_category(db, current_user.id, tx_type, month, start_date, end_date)


@router.get("/reports/evolution")
def evolution(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"currency": current_user.currency, "months": report_service.get_monthly_evolution(db, current_user.id)}


@router.get("/reports/control-table")
def control_table(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return report_service.get_control_table(db, current_user.id)


@router.get("/projections/expenses")
def project_expenses(
    months_ahead: int = Query(default=3, ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return report_service.get_expense_projection(db, current_user.id, months_ahead)


@router.get("/projections/income")
def project_income(
    months_ahead: int = Query(default=3, ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return report_service.get_income_projection(db, current_user.id, months_ahead)
