"""Servicios financieros nucleares: cuentas, transacciones, recurrentes y deudas.

Aplica aritmética monetaria exacta en centavos (Decimal ROUND_HALF_UP),
transacciones atómicas ACID, idempotencia y registro automático en la Pila LIFO.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Account,
    AuditLog,
    Category,
    Debt,
    DebtPayment,
    RecurringCharge,
    Transaction,
    User,
)
from ..schemas import (
    AccountCreate,
    CategoryCreate,
    DebtCreate,
    DebtPaymentCreate,
    DebtUpdate,
    RecurringCreate,
    RecurringPayRequest,
    RecurringUpdate,
    TransactionCreate,
    TransactionUpdate,
    TransferCreate,
)
from ..utils import cents_to_float, cents_to_str, decimal_to_cents, json_dumps_safe
from .stack_service import stack_service


def log_audit(
    db: Session,
    user_id: Optional[int],
    action: str,
    entity: str,
    entity_id: Optional[Any],
    result: str = "ok",
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            result=result,
            detail_json=json_dumps_safe(detail or {}),
        )
    )


def _add_one_month(d: date, preferred_day: int) -> date:
    year = d.year + (1 if d.month == 12 else 0)
    month = 1 if d.month == 12 else d.month + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(preferred_day, last_day))


def compute_account_balance_cents(db: Session, user_id: int, account: Account) -> int:
    """Calcula el saldo exacto de una cuenta a partir del saldo inicial y movimientos activos."""
    rows = db.execute(
        select(Transaction.tx_type, func.coalesce(func.sum(Transaction.amount_cents), 0))
        .where(
            Transaction.user_id == user_id,
            Transaction.account_id == account.id,
            Transaction.is_voided.is_(False),
        )
        .group_by(Transaction.tx_type)
    ).all()

    balance = int(account.initial_balance_cents)
    for tx_type, total in rows:
        total_int = int(total or 0)
        if tx_type in ("income", "transfer_in"):
            balance += total_int
        elif tx_type in ("expense", "debt_payment", "transfer_out"):
            balance -= total_int
    return balance


def serialize_account(db: Session, user_id: int, account: Account) -> Dict[str, Any]:
    bal_cents = compute_account_balance_cents(db, user_id, account)
    return {
        "id": account.id,
        "name": account.name,
        "account_type": account.account_type,
        "initial_balance": cents_to_str(account.initial_balance_cents),
        "current_balance": cents_to_str(bal_cents),
        "current_balance_num": cents_to_float(bal_cents),
        "is_active": account.is_active,
    }


def serialize_transaction(
    db: Session, tx: Transaction, account_map: Optional[Dict[int, str]] = None, cat_map: Optional[Dict[int, str]] = None
) -> Dict[str, Any]:
    if account_map is None:
        acc = db.get(Account, tx.account_id)
        acc_name = acc.name if acc else ""
    else:
        acc_name = account_map.get(tx.account_id, "")

    if tx.category_id is None:
        cat_name = "Transferencia" if "transfer" in tx.tx_type else "Pago de deuda"
    elif cat_map is None:
        cat = db.get(Category, tx.category_id)
        cat_name = cat.name if cat else ""
    else:
        cat_name = cat_map.get(tx.category_id, "")

    return {
        "id": tx.id,
        "tx_date": tx.tx_date.isoformat(),
        "tx_type": tx.tx_type,
        "subtype": tx.subtype,
        "amount": cents_to_str(tx.amount_cents),
        "amount_num": cents_to_float(tx.amount_cents),
        "account_id": tx.account_id,
        "account_name": acc_name,
        "category_id": tx.category_id,
        "category_name": cat_name,
        "debt_id": tx.debt_id,
        "description": tx.description,
        "source": tx.source,
        "external_id": tx.external_id,
        "idempotency_key": tx.idempotency_key,
        "is_voided": tx.is_voided,
        "created_at": tx.created_at.isoformat() if tx.created_at else None,
    }


def list_accounts(db: Session, user_id: int) -> List[Dict[str, Any]]:
    accounts = db.scalars(
        select(Account)
        .where(Account.user_id == user_id, Account.is_active.is_(True))
        .order_by(Account.id.asc())
    ).all()
    return [serialize_account(db, user_id, acc) for acc in accounts]


def create_account(db: Session, user_id: int, payload: AccountCreate) -> Dict[str, Any]:
    exists = db.scalar(
        select(Account).where(
            Account.user_id == user_id,
            func.lower(Account.name) == payload.name.strip().lower(),
            Account.is_active.is_(True),
        )
    )
    if exists is not None:
        raise HTTPException(
            status_code=400, detail=f"Ya existe una cuenta activa con el nombre '{payload.name}'."
        )

    cents = decimal_to_cents(payload.initial_balance)
    account = Account(
        user_id=user_id,
        name=payload.name.strip(),
        account_type=payload.account_type,
        initial_balance_cents=cents,
    )
    db.add(account)
    db.flush()

    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="CREAR_CUENTA",
        entity_type="account",
        entity_id=account.id,
        description=f"Crear cuenta '{account.name}'",
        amount_display=cents_to_str(cents),
        new_state={"account_id": account.id, "name": account.name, "initial_balance_cents": cents},
    )
    log_audit(db, user_id, "CREATE_ACCOUNT", "account", account.id, "ok", {"name": account.name})
    db.commit()
    db.refresh(account)
    return serialize_account(db, user_id, account)


def transfer_between_accounts(db: Session, user_id: int, payload: TransferCreate) -> Dict[str, Any]:
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(status_code=400, detail="Las cuentas de origen y destino deben ser distintas.")

    acc_from = db.scalar(
        select(Account).where(
            Account.id == payload.from_account_id, Account.user_id == user_id, Account.is_active.is_(True)
        )
    )
    acc_to = db.scalar(
        select(Account).where(
            Account.id == payload.to_account_id, Account.user_id == user_id, Account.is_active.is_(True)
        )
    )
    if acc_from is None or acc_to is None:
        raise HTTPException(status_code=404, detail="Cuenta de origen o destino no encontrada.")

    amount_cents = decimal_to_cents(payload.amount)
    group_id = f"TRF-{uuid.uuid4().hex[:10].upper()}"

    tx_out = Transaction(
        user_id=user_id,
        account_id=acc_from.id,
        category_id=None,
        transfer_group_id=group_id,
        tx_date=payload.tx_date,
        tx_type="transfer_out",
        subtype="transferencia",
        amount_cents=amount_cents,
        description=f"{payload.description} (hacia {acc_to.name})",
        source="manual",
    )
    tx_in = Transaction(
        user_id=user_id,
        account_id=acc_to.id,
        category_id=None,
        transfer_group_id=group_id,
        tx_date=payload.tx_date,
        tx_type="transfer_in",
        subtype="transferencia",
        amount_cents=amount_cents,
        description=f"{payload.description} (desde {acc_from.name})",
        source="manual",
    )
    db.add_all([tx_out, tx_in])
    db.flush()

    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="TRANSFERENCIA",
        entity_type="transfer",
        entity_id=tx_out.id,
        description=f"Transferencia USD {cents_to_str(amount_cents)} ({acc_from.name} -> {acc_to.name})",
        amount_display=cents_to_str(amount_cents),
        new_state={"transfer_group_id": group_id, "amount_cents": amount_cents},
    )
    log_audit(
        db,
        user_id,
        "TRANSFER",
        "transfer",
        group_id,
        "ok",
        {"from": acc_from.id, "to": acc_to.id, "amount": cents_to_str(amount_cents)},
    )
    db.commit()
    return {
        "transfer_group_id": group_id,
        "amount": cents_to_str(amount_cents),
        "from_account": serialize_account(db, user_id, acc_from),
        "to_account": serialize_account(db, user_id, acc_to),
    }


def list_categories(db: Session, user_id: int) -> List[Dict[str, Any]]:
    cats = db.scalars(
        select(Category)
        .where(Category.user_id == user_id)
        .order_by(Category.tx_type.asc(), Category.name.asc())
    ).all()
    return [
        {"id": c.id, "name": c.name, "tx_type": c.tx_type, "subtype": c.subtype}
        for c in cats
    ]


def create_category(db: Session, user_id: int, payload: CategoryCreate) -> Dict[str, Any]:
    if payload.tx_type == "expense" and payload.subtype == "inversion":
        raise HTTPException(
            status_code=400,
            detail="Los gastos solo pueden clasificarse como 'fijo' o 'variable'.",
        )
    exists = db.scalar(
        select(Category).where(
            Category.user_id == user_id,
            func.lower(Category.name) == payload.name.strip().lower(),
            Category.tx_type == payload.tx_type,
        )
    )
    if exists:
        raise HTTPException(status_code=400, detail="La categoría ya existe para ese tipo.")
    cat = Category(
        user_id=user_id,
        name=payload.name.strip(),
        tx_type=payload.tx_type,
        subtype=payload.subtype,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "tx_type": cat.tx_type, "subtype": cat.subtype}


def _validate_account_and_category(
    db: Session, user_id: int, account_id: int, category_id: int, tx_type: str, subtype: str
) -> Tuple[Account, Category]:
    account = db.scalar(
        select(Account).where(
            Account.id == account_id, Account.user_id == user_id, Account.is_active.is_(True)
        )
    )
    if account is None:
        raise HTTPException(status_code=400, detail=f"La cuenta #{account_id} no existe o está inactiva.")

    category = db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user_id)
    )
    if category is None:
        raise HTTPException(status_code=400, detail=f"La categoría #{category_id} no existe.")

    if category.tx_type != tx_type:
        raise HTTPException(
            status_code=400,
            detail=f"La categoría '{category.name}' corresponde a '{category.tx_type}', no a '{tx_type}'.",
        )
    if tx_type == "expense" and subtype == "inversion":
        raise HTTPException(
            status_code=400,
            detail="Un gasto debe clasificarse como 'fijo' o 'variable'.",
        )
    return account, category


def create_transaction(
    db: Session,
    user_id: int,
    payload: TransactionCreate,
    idempotency_key: Optional[str] = None,
    source: str = "manual",
    record_in_stack: bool = True,
) -> Tuple[Dict[str, Any], bool]:
    """Crea un ingreso o gasto validado con soporte de idempotencia y PUSH en la Pila.

    Retorna `(data, is_idempotent_replay)`.
    """
    clean_idem = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    clean_ext = payload.external_id.strip() if payload.external_id and payload.external_id.strip() else None

    if clean_idem:
        existing = db.scalar(
            select(Transaction).where(
                Transaction.user_id == user_id, Transaction.idempotency_key == clean_idem
            )
        )
        if existing is not None:
            log_audit(
                db,
                user_id,
                "IDEMPOTENT_REPLAY",
                "transaction",
                existing.id,
                "ok",
                {"idempotency_key": clean_idem},
            )
            db.commit()
            return serialize_transaction(db, existing), True

    if clean_ext:
        existing_ext = db.scalar(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.external_id == clean_ext,
                Transaction.is_voided.is_(False),
            )
        )
        if existing_ext is not None:
            log_audit(
                db,
                user_id,
                "DUPLICATE_EXTERNAL_ID",
                "transaction",
                existing_ext.id,
                "ok",
                {"external_id": clean_ext},
            )
            db.commit()
            return serialize_transaction(db, existing_ext), True

    account, category = _validate_account_and_category(
        db, user_id, payload.account_id, payload.category_id, payload.tx_type, payload.subtype
    )
    amount_cents = decimal_to_cents(payload.amount)

    tx = Transaction(
        user_id=user_id,
        account_id=account.id,
        category_id=category.id,
        tx_date=payload.tx_date,
        tx_type=payload.tx_type,
        subtype=payload.subtype,
        amount_cents=amount_cents,
        description=payload.description.strip(),
        source=source,
        idempotency_key=clean_idem,
        external_id=clean_ext,
    )
    db.add(tx)
    db.flush()

    label = "ingreso" if tx.tx_type == "income" else "gasto"
    if record_in_stack:
        stack_service.push_action(
            db=db,
            user_id=user_id,
            action_type="CREAR_MOVIMIENTO",
            entity_type="transaction",
            entity_id=tx.id,
            description=f"Registrar {label} ({tx.subtype}): {tx.description} - USD {cents_to_str(amount_cents)}",
            amount_display=cents_to_str(amount_cents),
            new_state={
                "id": tx.id,
                "tx_type": tx.tx_type,
                "subtype": tx.subtype,
                "amount_cents": tx.amount_cents,
                "account_id": tx.account_id,
                "category_id": tx.category_id,
                "tx_date": tx.tx_date.isoformat(),
                "description": tx.description,
            },
        )
    log_audit(
        db,
        user_id,
        "CREATE_TRANSACTION",
        "transaction",
        tx.id,
        "ok",
        {"tx_type": tx.tx_type, "amount": cents_to_str(amount_cents), "source": source},
    )
    db.commit()
    db.refresh(tx)
    return serialize_transaction(db, tx), False


def list_transactions(
    db: Session,
    user_id: int,
    month: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    tx_type: Optional[str] = None,
    subtype: Optional[str] = None,
    account_id: Optional[int] = None,
    category_id: Optional[int] = None,
    include_voided: bool = False,
) -> List[Dict[str, Any]]:
    stmt = select(Transaction).where(Transaction.user_id == user_id)
    if not include_voided:
        stmt = stmt.where(Transaction.is_voided.is_(False))
    if month:
        y, m = map(int, month.split("-"))
        first_day = date(y, m, 1)
        last_day = date(y, m, calendar.monthrange(y, m)[1])
        stmt = stmt.where(Transaction.tx_date >= first_day, Transaction.tx_date <= last_day)
    if start_date:
        stmt = stmt.where(Transaction.tx_date >= start_date)
    if end_date:
        stmt = stmt.where(Transaction.tx_date <= end_date)
    if tx_type:
        stmt = stmt.where(Transaction.tx_type == tx_type)
    if subtype:
        stmt = stmt.where(Transaction.subtype == subtype)
    if account_id:
        stmt = stmt.where(Transaction.account_id == account_id)
    if category_id:
        stmt = stmt.where(Transaction.category_id == category_id)

    stmt = stmt.order_by(Transaction.tx_date.desc(), Transaction.id.desc())
    txs = db.scalars(stmt).all()

    accounts = db.scalars(select(Account).where(Account.user_id == user_id)).all()
    cats = db.scalars(select(Category).where(Category.user_id == user_id)).all()
    acc_map = {a.id: a.name for a in accounts}
    cat_map = {c.id: c.name for c in cats}
    return [serialize_transaction(db, t, acc_map, cat_map) for t in txs]


def update_transaction(
    db: Session, user_id: int, tx_id: int, payload: TransactionUpdate
) -> Dict[str, Any]:
    tx = db.scalar(
        select(Transaction).where(
            Transaction.id == tx_id, Transaction.user_id == user_id, Transaction.is_voided.is_(False)
        )
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado.")
    if tx.tx_type not in ("income", "expense"):
        raise HTTPException(
            status_code=400,
            detail="Solo los ingresos y gastos directos pueden editarse aquí; use Deshacer para pagos/transferencias.",
        )

    previous_state = {
        "tx_date": tx.tx_date.isoformat(),
        "tx_type": tx.tx_type,
        "subtype": tx.subtype,
        "amount_cents": tx.amount_cents,
        "account_id": tx.account_id,
        "category_id": tx.category_id,
        "description": tx.description,
        "is_voided": tx.is_voided,
    }
    old_amount_str = cents_to_str(tx.amount_cents)

    new_type = payload.tx_type or tx.tx_type
    new_subtype = payload.subtype or tx.subtype
    new_acc_id = payload.account_id or tx.account_id
    new_cat_id = payload.category_id or tx.category_id
    if new_cat_id is None:
        raise HTTPException(status_code=400, detail="Categoría obligatoria.")
    _validate_account_and_category(db, user_id, new_acc_id, new_cat_id, new_type, new_subtype)

    if payload.tx_date is not None:
        tx.tx_date = payload.tx_date
    tx.tx_type = new_type
    tx.subtype = new_subtype
    tx.account_id = new_acc_id
    tx.category_id = new_cat_id
    if payload.amount is not None:
        tx.amount_cents = decimal_to_cents(payload.amount)
    if payload.description is not None:
        tx.description = payload.description.strip()

    new_amount_str = cents_to_str(tx.amount_cents)
    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="EDITAR_MOVIMIENTO",
        entity_type="transaction",
        entity_id=tx.id,
        description=f"Modificar movimiento #{tx.id} ({tx.description}): USD {old_amount_str} -> USD {new_amount_str}",
        amount_display=new_amount_str,
        previous_state=previous_state,
        new_state={
            "tx_date": tx.tx_date.isoformat(),
            "tx_type": tx.tx_type,
            "subtype": tx.subtype,
            "amount_cents": tx.amount_cents,
            "account_id": tx.account_id,
            "category_id": tx.category_id,
            "description": tx.description,
        },
    )
    log_audit(
        db,
        user_id,
        "UPDATE_TRANSACTION",
        "transaction",
        tx.id,
        "ok",
        {"old_amount": old_amount_str, "new_amount": new_amount_str},
    )
    db.commit()
    db.refresh(tx)
    return serialize_transaction(db, tx)


def void_transaction(db: Session, user_id: int, tx_id: int) -> Dict[str, Any]:
    tx = db.scalar(
        select(Transaction).where(
            Transaction.id == tx_id, Transaction.user_id == user_id, Transaction.is_voided.is_(False)
        )
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado.")
    if tx.tx_type not in ("income", "expense"):
        raise HTTPException(
            status_code=400,
            detail="Para revertir un pago de deuda o transferencia utilice Deshacer (Pila).",
        )

    tx.is_voided = True
    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="ANULAR_MOVIMIENTO",
        entity_type="transaction",
        entity_id=tx.id,
        description=f"Anular movimiento #{tx.id}: {tx.description} (USD {cents_to_str(tx.amount_cents)})",
        amount_display=cents_to_str(tx.amount_cents),
        previous_state={"is_voided": False},
        new_state={"is_voided": True},
    )
    log_audit(db, user_id, "VOID_TRANSACTION", "transaction", tx.id, "ok", {"amount": cents_to_str(tx.amount_cents)})
    db.commit()
    return {"mensaje": f"Movimiento #{tx.id} anulado correctamente.", "id": tx.id}


# ---------- Cargos recurrentes y recordatorios ----------

def serialize_recurring(db: Session, rec: RecurringCharge) -> Dict[str, Any]:
    acc = db.get(Account, rec.account_id)
    cat = db.get(Category, rec.category_id)
    return {
        "id": rec.id,
        "concept": rec.concept,
        "expected_amount": cents_to_str(rec.expected_amount_cents),
        "expected_amount_num": cents_to_float(rec.expected_amount_cents),
        "subtype": rec.subtype,
        "frequency": rec.frequency,
        "due_day": rec.due_day,
        "next_due_date": rec.next_due_date.isoformat(),
        "status": rec.status,
        "account_id": rec.account_id,
        "account_name": acc.name if acc else "",
        "category_id": rec.category_id,
        "category_name": cat.name if cat else "",
    }


def list_recurring(db: Session, user_id: int) -> List[Dict[str, Any]]:
    rows = db.scalars(
        select(RecurringCharge)
        .where(RecurringCharge.user_id == user_id, RecurringCharge.is_active.is_(True))
        .order_by(RecurringCharge.next_due_date.asc(), RecurringCharge.id.asc())
    ).all()
    return [serialize_recurring(db, r) for r in rows]


def create_recurring(db: Session, user_id: int, payload: RecurringCreate) -> Dict[str, Any]:
    _validate_account_and_category(
        db, user_id, payload.account_id, payload.category_id, "expense", payload.subtype
    )
    rec = RecurringCharge(
        user_id=user_id,
        account_id=payload.account_id,
        category_id=payload.category_id,
        concept=payload.concept.strip(),
        expected_amount_cents=decimal_to_cents(payload.expected_amount),
        subtype=payload.subtype,
        frequency=payload.frequency,
        due_day=payload.due_day,
        next_due_date=payload.next_due_date,
        status="pendiente",
    )
    db.add(rec)
    db.flush()
    log_audit(db, user_id, "CREATE_RECURRING", "recurring_charge", rec.id, "ok", {"concept": rec.concept})
    db.commit()
    db.refresh(rec)
    return serialize_recurring(db, rec)


def update_recurring(db: Session, user_id: int, rec_id: int, payload: RecurringUpdate) -> Dict[str, Any]:
    rec = db.scalar(
        select(RecurringCharge).where(
            RecurringCharge.id == rec_id,
            RecurringCharge.user_id == user_id,
            RecurringCharge.is_active.is_(True),
        )
    )
    if rec is None:
        raise HTTPException(status_code=404, detail="Cargo recurrente no encontrado.")
    if payload.concept is not None:
        rec.concept = payload.concept.strip()
    if payload.expected_amount is not None:
        rec.expected_amount_cents = decimal_to_cents(payload.expected_amount)
    if payload.subtype is not None:
        rec.subtype = payload.subtype
    if payload.due_day is not None:
        rec.due_day = payload.due_day
    if payload.next_due_date is not None:
        rec.next_due_date = payload.next_due_date
    if payload.status is not None:
        rec.status = payload.status
    db.commit()
    db.refresh(rec)
    return serialize_recurring(db, rec)


def delete_recurring(db: Session, user_id: int, rec_id: int) -> Dict[str, Any]:
    rec = db.scalar(
        select(RecurringCharge).where(
            RecurringCharge.id == rec_id,
            RecurringCharge.user_id == user_id,
            RecurringCharge.is_active.is_(True),
        )
    )
    if rec is None:
        raise HTTPException(status_code=404, detail="Cargo recurrente no encontrado.")
    rec.is_active = False
    log_audit(db, user_id, "DELETE_RECURRING", "recurring_charge", rec.id, "ok", {"concept": rec.concept})
    db.commit()
    return {"mensaje": f"Cargo recurrente '{rec.concept}' eliminado."}


def pay_recurring_charge(
    db: Session, user_id: int, rec_id: int, payload: RecurringPayRequest
) -> Dict[str, Any]:
    """Registra el pago efectivo de un cargo recurrente en transacción atómica sin doble conteo."""
    rec = db.scalar(
        select(RecurringCharge).where(
            RecurringCharge.id == rec_id,
            RecurringCharge.user_id == user_id,
            RecurringCharge.is_active.is_(True),
        )
    )
    if rec is None:
        raise HTTPException(status_code=404, detail="Cargo recurrente no encontrado.")

    pay_date = payload.payment_date or date.today()
    pay_cents = decimal_to_cents(payload.amount) if payload.amount is not None else rec.expected_amount_cents
    acc_id = payload.account_id or rec.account_id

    _validate_account_and_category(db, user_id, acc_id, rec.category_id, "expense", rec.subtype)

    prev_state = {
        "recurring_id": rec.id,
        "status": rec.status,
        "next_due_date": rec.next_due_date.isoformat(),
    }

    tx = Transaction(
        user_id=user_id,
        account_id=acc_id,
        category_id=rec.category_id,
        recurring_charge_id=rec.id,
        tx_date=pay_date,
        tx_type="expense",
        subtype=rec.subtype,
        amount_cents=pay_cents,
        description=f"Pago cargo recurrente: {rec.concept}",
        source="recurring",
    )
    db.add(tx)
    rec.status = "pagado"
    rec.next_due_date = _add_one_month(rec.next_due_date, rec.due_day)
    db.flush()

    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="PAGAR_RECURRENTE",
        entity_type="transaction",
        entity_id=tx.id,
        description=f"Pagar cargo recurrente '{rec.concept}' - USD {cents_to_str(pay_cents)}",
        amount_display=cents_to_str(pay_cents),
        previous_state=prev_state,
        new_state={"transaction_id": tx.id, "next_due_date": rec.next_due_date.isoformat()},
    )
    log_audit(
        db,
        user_id,
        "PAY_RECURRING",
        "recurring_charge",
        rec.id,
        "ok",
        {"transaction_id": tx.id, "amount": cents_to_str(pay_cents)},
    )
    db.commit()
    return {
        "transaction": serialize_transaction(db, tx),
        "recurring": serialize_recurring(db, rec),
    }


def list_reminders(db: Session, user_id: int, days_ahead: int = 35, reference_date: Optional[date] = None) -> Dict[str, Any]:
    """Combina recordatorios de gastos fijos/variables agendados y vencimientos de deudas."""
    ref = reference_date or date.today()
    horizon = ref + timedelta(days=days_ahead)

    recs = db.scalars(
        select(RecurringCharge)
        .where(RecurringCharge.user_id == user_id, RecurringCharge.is_active.is_(True))
        .order_by(RecurringCharge.next_due_date.asc())
    ).all()
    debts = db.scalars(
        select(Debt)
        .where(Debt.user_id == user_id, Debt.is_active.is_(True), Debt.status == "activa")
        .order_by(Debt.due_day.asc())
    ).all()

    items: List[Dict[str, Any]] = []
    for r in recs:
        days_left = (r.next_due_date - ref).days
        if r.status == "pendiente" or r.next_due_date <= horizon:
            items.append(
                {
                    "kind": "cargo_recurrente",
                    "id": r.id,
                    "title": r.concept,
                    "subtype": r.subtype,
                    "amount": cents_to_str(r.expected_amount_cents),
                    "due_date": r.next_due_date.isoformat(),
                    "days_left": days_left,
                    "status": r.status,
                    "urgency": "vencido" if days_left < 0 else ("pronto" if days_left <= 7 else "programado"),
                }
            )

    for d in debts:
        # Próxima cuota mensual
        last_day = calendar.monthrange(ref.year, ref.month)[1]
        cand = date(ref.year, ref.month, min(d.due_day, last_day))
        if cand < ref:
            cand = _add_one_month(cand, d.due_day)
        days_left = (cand - ref).days
        items.append(
            {
                "kind": "cuota_deuda",
                "id": d.id,
                "title": f"Cuota deuda: {d.name}",
                "subtype": "fijo",
                "amount": cents_to_str(d.monthly_payment_cents),
                "due_date": cand.isoformat(),
                "days_left": days_left,
                "status": "pendiente",
                "urgency": "pronto" if days_left <= 7 else "programado",
            }
        )

    items.sort(key=lambda x: x["due_date"])
    return {"reference_date": ref.isoformat(), "total_reminders": len(items), "reminders": items}


# ---------- Deudas y pagos ----------

def serialize_debt(db: Session, debt: Debt) -> Dict[str, Any]:
    payments = db.scalars(
        select(DebtPayment)
        .where(DebtPayment.debt_id == debt.id, DebtPayment.is_voided.is_(False))
        .order_by(DebtPayment.payment_date.desc(), DebtPayment.id.desc())
    ).all()
    paid_principal = sum(p.principal_cents for p in payments)
    paid_interest = sum(p.interest_cents for p in payments)
    progress = (
        round((debt.initial_balance_cents - debt.remaining_balance_cents) / debt.initial_balance_cents * 100, 2)
        if debt.initial_balance_cents > 0
        else 100.0
    )
    return {
        "id": debt.id,
        "name": debt.name,
        "creditor": debt.creditor,
        "initial_balance": cents_to_str(debt.initial_balance_cents),
        "remaining_balance": cents_to_str(debt.remaining_balance_cents),
        "remaining_balance_num": cents_to_float(debt.remaining_balance_cents),
        "monthly_payment": cents_to_str(debt.monthly_payment_cents),
        "monthly_payment_num": cents_to_float(debt.monthly_payment_cents),
        "interest_rate": f"{Decimal(str(debt.interest_rate)):.2f}",
        "start_date": debt.start_date.isoformat(),
        "due_date": debt.due_date.isoformat(),
        "due_day": debt.due_day,
        "status": debt.status,
        "paid_principal_total": cents_to_str(paid_principal),
        "paid_interest_total": cents_to_str(paid_interest),
        "progress_pct": progress,
        "payments_count": len(payments),
    }


def list_debts(db: Session, user_id: int) -> List[Dict[str, Any]]:
    debts = db.scalars(
        select(Debt)
        .where(Debt.user_id == user_id, Debt.is_active.is_(True))
        .order_by(Debt.status.asc(), Debt.due_date.asc())
    ).all()
    return [serialize_debt(db, d) for d in debts]


def create_debt(db: Session, user_id: int, payload: DebtCreate) -> Dict[str, Any]:
    if payload.due_date < payload.start_date:
        raise HTTPException(
            status_code=400, detail="La fecha de vencimiento no puede ser anterior a la fecha de inicio."
        )
    init_cents = decimal_to_cents(payload.initial_balance)
    rem_cents = (
        decimal_to_cents(payload.remaining_balance)
        if payload.remaining_balance is not None
        else init_cents
    )
    if rem_cents > init_cents:
        raise HTTPException(
            status_code=400, detail="El saldo pendiente no puede superar el saldo inicial."
        )
    debt = Debt(
        user_id=user_id,
        name=payload.name.strip(),
        creditor=payload.creditor.strip(),
        initial_balance_cents=init_cents,
        remaining_balance_cents=rem_cents,
        monthly_payment_cents=decimal_to_cents(payload.monthly_payment),
        interest_rate=float(payload.interest_rate),
        start_date=payload.start_date,
        due_date=payload.due_date,
        due_day=payload.due_day,
        status="pagada" if rem_cents == 0 else "activa",
    )
    db.add(debt)
    db.flush()
    stack_service.push_action(
        db=db,
        user_id=user_id,
        action_type="CREAR_DEUDA",
        entity_type="debt",
        entity_id=debt.id,
        description=f"Registrar deuda '{debt.name}' - USD {cents_to_str(init_cents)}",
        amount_display=cents_to_str(init_cents),
        new_state={"debt_id": debt.id, "name": debt.name},
    )
    log_audit(db, user_id, "CREATE_DEBT", "debt", debt.id, "ok", {"name": debt.name})
    db.commit()
    db.refresh(debt)
    return serialize_debt(db, debt)


def update_debt(db: Session, user_id: int, debt_id: int, payload: DebtUpdate) -> Dict[str, Any]:
    debt = db.scalar(
        select(Debt).where(Debt.id == debt_id, Debt.user_id == user_id, Debt.is_active.is_(True))
    )
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    if payload.name is not None:
        debt.name = payload.name.strip()
    if payload.creditor is not None:
        debt.creditor = payload.creditor.strip()
    if payload.monthly_payment is not None:
        debt.monthly_payment_cents = decimal_to_cents(payload.monthly_payment)
    if payload.interest_rate is not None:
        debt.interest_rate = float(payload.interest_rate)
    if payload.due_date is not None:
        debt.due_date = payload.due_date
    if payload.due_day is not None:
        debt.due_day = payload.due_day
    db.commit()
    db.refresh(debt)
    return serialize_debt(db, debt)


def register_debt_payment(
    db: Session,
    user_id: int,
    debt_id: int,
    payload: DebtPaymentCreate,
    source: str = "manual",
    external_id: Optional[str] = None,
    record_in_stack: bool = True,
) -> Dict[str, Any]:
    """Registra un abono a deuda en transacción atómica: descuenta cuenta y reduce deuda sin duplicar gasto."""
    debt = db.scalar(
        select(Debt).where(Debt.id == debt_id, Debt.user_id == user_id, Debt.is_active.is_(True))
    )
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    if debt.remaining_balance_cents <= 0:
        raise HTTPException(status_code=400, detail="Esta deuda ya se encuentra saldada.")

    account = db.scalar(
        select(Account).where(
            Account.id == payload.account_id, Account.user_id == user_id, Account.is_active.is_(True)
        )
    )
    if account is None:
        raise HTTPException(status_code=400, detail=f"La cuenta #{payload.account_id} no existe.")

    amount_cents = decimal_to_cents(payload.amount)
    interest_cents = decimal_to_cents(payload.interest_amount)
    if interest_cents >= amount_cents:
        raise HTTPException(
            status_code=400,
            detail="El interés no puede ser mayor o igual al monto total del abono.",
        )
    principal_cents = amount_cents - interest_cents
    if principal_cents > debt.remaining_balance_cents:
        raise HTTPException(
            status_code=400,
            detail=(
                f"El abono a capital (USD {cents_to_str(principal_cents)}) supera el saldo "
                f"pendiente de la deuda (USD {cents_to_str(debt.remaining_balance_cents)})."
            ),
        )

    # Transacción atómica: 1) Movimiento debt_payment en cuenta 2) Registro DebtPayment 3) Actualización saldo deuda
    tx = Transaction(
        user_id=user_id,
        account_id=account.id,
        category_id=None,
        debt_id=debt.id,
        tx_date=payload.payment_date,
        tx_type="debt_payment",
        subtype="deuda",
        amount_cents=amount_cents,
        description=f"Pago deuda '{debt.name}': {payload.note.strip() or 'Abono'}",
        source=source,
        external_id=external_id,
    )
    db.add(tx)
    db.flush()

    payment = DebtPayment(
        user_id=user_id,
        debt_id=debt.id,
        account_id=account.id,
        transaction_id=tx.id,
        payment_date=payload.payment_date,
        amount_cents=amount_cents,
        principal_cents=principal_cents,
        interest_cents=interest_cents,
        note=payload.note.strip(),
    )
    db.add(payment)
    prev_remaining = debt.remaining_balance_cents
    debt.remaining_balance_cents -= principal_cents
    if debt.remaining_balance_cents == 0:
        debt.status = "pagada"
    db.flush()

    if record_in_stack:
        stack_service.push_action(
            db=db,
            user_id=user_id,
            action_type="PAGAR_DEUDA",
            entity_type="debt_payment",
            entity_id=payment.id,
            description=f"Registrar pago de deuda '{debt.name}' - USD {cents_to_str(amount_cents)}",
            amount_display=cents_to_str(amount_cents),
            previous_state={"debt_remaining_cents": prev_remaining},
            new_state={
                "payment_id": payment.id,
                "transaction_id": tx.id,
                "debt_remaining_cents": debt.remaining_balance_cents,
            },
        )
    log_audit(
        db,
        user_id,
        "DEBT_PAYMENT",
        "debt",
        debt.id,
        "ok",
        {
            "payment_id": payment.id,
            "amount": cents_to_str(amount_cents),
            "principal": cents_to_str(principal_cents),
            "interest": cents_to_str(interest_cents),
        },
    )
    db.commit()
    return {
        "payment": {
            "id": payment.id,
            "debt_id": debt.id,
            "account_id": account.id,
            "transaction_id": tx.id,
            "payment_date": payment.payment_date.isoformat(),
            "amount": cents_to_str(amount_cents),
            "principal": cents_to_str(principal_cents),
            "interest": cents_to_str(interest_cents),
            "note": payment.note,
        },
        "debt": serialize_debt(db, debt),
        "account": serialize_account(db, user_id, account),
    }


def list_debt_payments(db: Session, user_id: int, debt_id: int) -> List[Dict[str, Any]]:
    debt = db.scalar(select(Debt).where(Debt.id == debt_id, Debt.user_id == user_id))
    if debt is None:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    payments = db.scalars(
        select(DebtPayment)
        .where(DebtPayment.debt_id == debt_id, DebtPayment.is_voided.is_(False))
        .order_by(DebtPayment.payment_date.desc(), DebtPayment.id.desc())
    ).all()
    return [
        {
            "id": p.id,
            "debt_id": p.debt_id,
            "account_id": p.account_id,
            "transaction_id": p.transaction_id,
            "payment_date": p.payment_date.isoformat(),
            "amount": cents_to_str(p.amount_cents),
            "principal": cents_to_str(p.principal_cents),
            "interest": cents_to_str(p.interest_cents),
            "note": p.note,
        }
        for p in payments
    ]


def get_debts_report(db: Session, user_id: int) -> Dict[str, Any]:
    debts = db.scalars(
        select(Debt).where(Debt.user_id == user_id, Debt.is_active.is_(True))
    ).all()
    active = [d for d in debts if d.status == "activa"]
    total_initial = sum(d.initial_balance_cents for d in debts)
    total_remaining = sum(d.remaining_balance_cents for d in active)
    total_monthly = sum(d.monthly_payment_cents for d in active)
    return {
        "total_debts": len(debts),
        "active_debts": len(active),
        "total_initial_balance": cents_to_str(total_initial),
        "total_remaining_balance": cents_to_str(total_remaining),
        "total_monthly_commitment": cents_to_str(total_monthly),
        "debts": [serialize_debt(db, d) for d in debts],
    }
