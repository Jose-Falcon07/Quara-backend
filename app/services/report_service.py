"""Servicio de reportes, estados financieros (mensual/trimestral/semestral) y proyecciones."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Category, Debt, RecurringCharge, Transaction
from ..utils import cents_to_float, cents_to_str, month_key


def _month_bounds(ym: str) -> Tuple[date, date]:
    y, m = map(int, ym.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _shift_month(y: int, m: int, delta: int) -> Tuple[int, int]:
    total = (y * 12 + (m - 1)) + delta
    return total // 12, (total % 12) + 1


def _resolve_period_range(
    db: Session,
    user_id: int,
    period: str,
    reference_month: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[date, date, str]:
    if start_date and end_date:
        return start_date, end_date, f"{start_date.isoformat()} a {end_date.isoformat()}"

    if reference_month is None:
        latest_tx = db.scalar(
            select(Transaction.tx_date)
            .where(Transaction.user_id == user_id, Transaction.is_voided.is_(False))
            .order_by(Transaction.tx_date.desc())
            .limit(1)
        )
        ref = latest_tx or date.today()
        reference_month = month_key(ref)

    y, m = map(int, reference_month.split("-"))
    span = {"monthly": 1, "quarterly": 3, "semiannual": 6}.get(period, 1)
    sy, sm = _shift_month(y, m, -(span - 1))
    s_date = date(sy, sm, 1)
    e_date = date(y, m, calendar.monthrange(y, m)[1])
    label_map = {
        "monthly": f"Mensual ({reference_month})",
        "quarterly": f"Trimestral ({sy:04d}-{sm:02d} a {reference_month})",
        "semiannual": f"Semestral ({sy:04d}-{sm:02d} a {reference_month})",
    }
    return s_date, e_date, label_map.get(period, f"{s_date} a {e_date}")


def get_financial_statement(
    db: Session,
    user_id: int,
    period: str = "monthly",
    reference_month: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    s_date, e_date, label = _resolve_period_range(
        db, user_id, period, reference_month, start_date, end_date
    )

    txs = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.is_voided.is_(False),
            Transaction.tx_date >= s_date,
            Transaction.tx_date <= e_date,
        )
    ).all()

    cats = {
        c.id: c.name
        for c in db.scalars(select(Category).where(Category.user_id == user_id)).all()
    }

    income_total = 0
    income_by_subtype = defaultdict(int)
    expense_total = 0
    expense_by_subtype = defaultdict(int)
    debt_payments_total = 0
    expense_by_cat = defaultdict(int)
    income_by_cat = defaultdict(int)

    for t in txs:
        if t.tx_type == "income":
            income_total += t.amount_cents
            income_by_subtype[t.subtype] += t.amount_cents
            income_by_cat[cats.get(t.category_id or -1, "Otros Ingresos")] += t.amount_cents
        elif t.tx_type == "expense":
            expense_total += t.amount_cents
            expense_by_subtype[t.subtype] += t.amount_cents
            expense_by_cat[cats.get(t.category_id or -1, "Otros Gastos")] += t.amount_cents
        elif t.tx_type == "debt_payment":
            debt_payments_total += t.amount_cents

    operating_result = income_total - expense_total
    net_cash_flow = income_total - expense_total - debt_payments_total
    savings_rate = round((net_cash_flow / income_total) * 100, 2) if income_total > 0 else 0.0

    return {
        "period": period,
        "period_label": label,
        "start_date": s_date.isoformat(),
        "end_date": e_date.isoformat(),
        "currency": "USD",
        "transactions_count": len(txs),
        "total_income": cents_to_str(income_total),
        "total_income_num": cents_to_float(income_total),
        "total_expenses": cents_to_str(expense_total),
        "total_expenses_num": cents_to_float(expense_total),
        "total_debt_payments": cents_to_str(debt_payments_total),
        "total_debt_payments_num": cents_to_float(debt_payments_total),
        "operating_result": cents_to_str(operating_result),
        "operating_result_num": cents_to_float(operating_result),
        "net_cash_flow": cents_to_str(net_cash_flow),
        "net_cash_flow_num": cents_to_float(net_cash_flow),
        "savings_rate_pct": savings_rate,
        "income_breakdown": {
            "fijo": cents_to_str(income_by_subtype["fijo"]),
            "variable": cents_to_str(income_by_subtype["variable"]),
            "inversion": cents_to_str(income_by_subtype["inversion"]),
        },
        "expense_breakdown": {
            "fijo": cents_to_str(expense_by_subtype["fijo"]),
            "variable": cents_to_str(expense_by_subtype["variable"]),
        },
        "expenses_by_category": [
            {"category": k, "total": cents_to_str(v), "total_num": cents_to_float(v)}
            for k, v in sorted(expense_by_cat.items(), key=lambda x: x[1], reverse=True)
        ],
        "income_by_category": [
            {"category": k, "total": cents_to_str(v), "total_num": cents_to_float(v)}
            for k, v in sorted(income_by_cat.items(), key=lambda x: x[1], reverse=True)
        ],
        "policy_note": (
            "Resultado operativo = Ingresos - Gastos (sin duplicar abonos de deuda). "
            "Flujo neto de caja = Ingresos - Gastos - Abonos de deuda. "
            "Las transferencias entre cuentas y los cargos recurrentes pendientes no alteran el resultado."
        ),
    }


def get_by_category(
    db: Session,
    user_id: int,
    tx_type: str = "expense",
    month: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    stmt = select(Transaction).where(
        Transaction.user_id == user_id,
        Transaction.is_voided.is_(False),
        Transaction.tx_type == tx_type,
    )
    if month:
        s_d, e_d = _month_bounds(month)
        stmt = stmt.where(Transaction.tx_date >= s_d, Transaction.tx_date <= e_d)
    if start_date:
        stmt = stmt.where(Transaction.tx_date >= start_date)
    if end_date:
        stmt = stmt.where(Transaction.tx_date <= end_date)

    txs = db.scalars(stmt).all()
    cats = {
        c.id: c.name
        for c in db.scalars(select(Category).where(Category.user_id == user_id)).all()
    }
    totals = defaultdict(int)
    for t in txs:
        totals[cats.get(t.category_id or -1, "Sin categoría")] += t.amount_cents

    grand = sum(totals.values())
    items = [
        {
            "category": k,
            "total": cents_to_str(v),
            "total_num": cents_to_float(v),
            "pct": round(v / grand * 100, 2) if grand > 0 else 0.0,
        }
        for k, v in sorted(totals.items(), key=lambda x: x[1], reverse=True)
    ]
    return {
        "tx_type": tx_type,
        "month": month,
        "currency": "USD",
        "grand_total": cents_to_str(grand),
        "items": items,
    }


def get_monthly_evolution(db: Session, user_id: int) -> List[Dict[str, Any]]:
    txs = db.scalars(
        select(Transaction)
        .where(Transaction.user_id == user_id, Transaction.is_voided.is_(False))
        .order_by(Transaction.tx_date.asc())
    ).all()

    buckets: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {
            "income": 0,
            "income_fijo": 0,
            "income_variable": 0,
            "income_inversion": 0,
            "expense": 0,
            "expense_fijo": 0,
            "expense_variable": 0,
            "debt_payment": 0,
        }
    )
    for t in txs:
        mk = month_key(t.tx_date)
        if t.tx_type == "income":
            buckets[mk]["income"] += t.amount_cents
            buckets[mk][f"income_{t.subtype}"] += t.amount_cents
        elif t.tx_type == "expense":
            buckets[mk]["expense"] += t.amount_cents
            buckets[mk][f"expense_{t.subtype}"] += t.amount_cents
        elif t.tx_type == "debt_payment":
            buckets[mk]["debt_payment"] += t.amount_cents

    evolution: List[Dict[str, Any]] = []
    for mk in sorted(buckets.keys()):
        b = buckets[mk]
        op_res = b["income"] - b["expense"]
        net_cf = op_res - b["debt_payment"]
        evolution.append(
            {
                "month": mk,
                "income": cents_to_str(b["income"]),
                "income_num": cents_to_float(b["income"]),
                "income_fijo": cents_to_str(b["income_fijo"]),
                "income_variable": cents_to_str(b["income_variable"]),
                "income_inversion": cents_to_str(b["income_inversion"]),
                "expenses": cents_to_str(b["expense"]),
                "expenses_num": cents_to_float(b["expense"]),
                "expense_fijo": cents_to_str(b["expense_fijo"]),
                "expense_variable": cents_to_str(b["expense_variable"]),
                "debt_payments": cents_to_str(b["debt_payment"]),
                "debt_payments_num": cents_to_float(b["debt_payment"]),
                "operating_result": cents_to_str(op_res),
                "operating_result_num": cents_to_float(op_res),
                "net_cash_flow": cents_to_str(net_cf),
                "net_cash_flow_num": cents_to_float(net_cf),
            }
        )
    return evolution


def get_control_table(db: Session, user_id: int) -> Dict[str, Any]:
    """Genera la tabla resumen mensual de control para contrastar dashboard e IA."""
    evolution = get_monthly_evolution(db, user_id)
    debts = db.scalars(
        select(Debt).where(Debt.user_id == user_id, Debt.is_active.is_(True), Debt.status == "activa")
    ).all()
    active_debt_total = sum(d.remaining_balance_cents for d in debts)

    tot_inc = sum(int(round(row["income_num"] * 100)) for row in evolution)
    tot_exp = sum(int(round(row["expenses_num"] * 100)) for row in evolution)
    tot_debt = sum(int(round(row["debt_payments_num"] * 100)) for row in evolution)

    return {
        "currency": "USD",
        "months_count": len(evolution),
        "rows": evolution,
        "totals": {
            "income": cents_to_str(tot_inc),
            "expenses": cents_to_str(tot_exp),
            "debt_payments": cents_to_str(tot_debt),
            "operating_result": cents_to_str(tot_inc - tot_exp),
            "net_cash_flow": cents_to_str(tot_inc - tot_exp - tot_debt),
            "current_pending_debt_balance": cents_to_str(active_debt_total),
        },
    }


def get_expense_projection(db: Session, user_id: int, months_ahead: int = 3) -> Dict[str, Any]:
    """Proyección determinística de gastos futuros (estimación no confirmada)."""
    months_ahead = max(1, min(months_ahead, 12))
    evolution = get_monthly_evolution(db, user_id)
    last_month = evolution[-1]["month"] if evolution else month_key(date.today())
    ly, lm = map(int, last_month.split("-"))

    recs = db.scalars(
        select(RecurringCharge).where(
            RecurringCharge.user_id == user_id, RecurringCharge.is_active.is_(True)
        )
    ).all()
    debts = db.scalars(
        select(Debt).where(
            Debt.user_id == user_id, Debt.is_active.is_(True), Debt.status == "activa"
        )
    ).all()

    scheduled_fixed = sum(r.expected_amount_cents for r in recs if r.subtype == "fijo")
    scheduled_var = sum(r.expected_amount_cents for r in recs if r.subtype == "variable")
    scheduled_debts = sum(d.monthly_payment_cents for d in debts)

    recent = evolution[-3:] if len(evolution) >= 3 else evolution
    avg_hist_fixed = (
        int(round(sum(float(r["expense_fijo"]) for r in recent) / len(recent) * 100))
        if recent
        else 0
    )
    avg_hist_var = (
        int(round(sum(float(r["expense_variable"]) for r in recent) / len(recent) * 100))
        if recent
        else 0
    )

    projected_fixed = max(scheduled_fixed, avg_hist_fixed)
    projected_var = max(scheduled_var, avg_hist_var)

    projections: List[Dict[str, Any]] = []
    for step in range(1, months_ahead + 1):
        py, pm = _shift_month(ly, lm, step)
        total_exp = projected_fixed + projected_var
        total_out = total_exp + scheduled_debts
        projections.append(
            {
                "month": f"{py:04d}-{pm:02d}",
                "projected_fixed_expenses": cents_to_str(projected_fixed),
                "projected_variable_expenses": cents_to_str(projected_var),
                "projected_expenses_total": cents_to_str(total_exp),
                "projected_expenses_num": cents_to_float(total_exp),
                "projected_debt_installments": cents_to_str(scheduled_debts),
                "projected_total_outflow": cents_to_str(total_out),
                "projected_total_outflow_num": cents_to_float(total_out),
            }
        )

    return {
        "currency": "USD",
        "is_estimate": True,
        "method": "Regla determinística: máximo entre compromisos agendados y promedio móvil de los últimos 3 meses + cuotas de deudas activas.",
        "disclaimer": "Proyección estimada (no confirmada). Corresponde a cálculo estadístico determinístico, no a un resultado contable ni a predicción de IA.",
        "base_months_used": [r["month"] for r in recent],
        "projections": projections,
    }


def get_income_projection(db: Session, user_id: int, months_ahead: int = 3) -> Dict[str, Any]:
    """Proyección determinística de ingresos futuros (estimación no confirmada)."""
    months_ahead = max(1, min(months_ahead, 12))
    evolution = get_monthly_evolution(db, user_id)
    last_month = evolution[-1]["month"] if evolution else month_key(date.today())
    ly, lm = map(int, last_month.split("-"))

    recent = evolution[-3:] if len(evolution) >= 3 else evolution
    if recent:
        avg_fixed = int(round(sum(float(r["income_fijo"]) for r in recent) / len(recent) * 100))
        avg_var = int(round(sum(float(r["income_variable"]) for r in recent) / len(recent) * 100))
        avg_inv = int(round(sum(float(r["income_inversion"]) for r in recent) / len(recent) * 100))
    else:
        avg_fixed = avg_var = avg_inv = 0

    projections: List[Dict[str, Any]] = []
    for step in range(1, months_ahead + 1):
        py, pm = _shift_month(ly, lm, step)
        total = avg_fixed + avg_var + avg_inv
        projections.append(
            {
                "month": f"{py:04d}-{pm:02d}",
                "projected_fixed_income": cents_to_str(avg_fixed),
                "projected_variable_income": cents_to_str(avg_var),
                "projected_investment_income": cents_to_str(avg_inv),
                "projected_income_total": cents_to_str(total),
                "projected_income_num": cents_to_float(total),
            }
        )

    return {
        "currency": "USD",
        "is_estimate": True,
        "method": "Regla determinística: promedio móvil de ingresos fijos, variables e inversiones de los últimos 3 meses.",
        "disclaimer": "Proyección estimada (no confirmada). Los ingresos variables e inversiones pueden variar y no representan garantía financiera.",
        "base_months_used": [r["month"] for r in recent],
        "projections": projections,
    }
