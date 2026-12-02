"""Servicio de conciliación contra archivo de referencia y webhook simulado idempotente."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, List

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Account, AuditLog, Category, Debt, Transaction, WebhookEvent
from ..schemas import DebtPaymentCreate, SimulatedWebhookRequest, TransactionCreate
from ..utils import (
    cents_to_str,
    decimal_to_cents,
    json_dumps_safe,
    parse_iso_date,
    to_decimal,
    utc_now,
)
from . import finance_service


def compare_reference_file(
    db: Session, user_id: int, raw_bytes: bytes, file_format: str
) -> Dict[str, Any]:
    """Compara un CSV o JSON de referencia contra los movimientos internos en BD.

    Clave primaria de conciliación: `external_id` / `codigo`.
    Clave alterna cuando no hay código externo: `(fecha, tipo, monto_centavos, descripcion_normalizada)`.
    """
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=400, detail="El archivo supera el tamaño máximo (2 MB).")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="El archivo debe estar en UTF-8.") from exc

    if file_format == "csv":
        reader = csv.DictReader(io.StringIO(text))
        rows = [dict(r) for r in reader if any(str(v or "").strip() for v in r.values())]
    else:
        parsed = json.loads(text)
        rows = parsed if isinstance(parsed, list) else parsed.get("records", [])

    if not rows:
        raise HTTPException(status_code=400, detail="El archivo de referencia está vacío.")

    internal_txs = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.is_voided.is_(False),
            Transaction.tx_type.in_(["income", "expense", "debt_payment"]),
        )
    ).all()

    by_ext_id: Dict[str, Transaction] = {
        t.external_id.strip(): t for t in internal_txs if t.external_id and t.external_id.strip()
    }
    by_composite: Dict[tuple, Transaction] = {
        (t.tx_date.isoformat(), t.tx_type, t.amount_cents, t.description.strip().lower()): t
        for t in internal_txs
    }

    coincidencias: List[Dict[str, Any]] = []
    diferencias_monto: List[Dict[str, Any]] = []
    faltantes_en_bd: List[Dict[str, Any]] = []
    duplicados_en_referencia: List[Dict[str, Any]] = []
    invalidos_en_referencia: List[Dict[str, Any]] = []

    seen_ext_ids: set[str] = set()
    matched_tx_ids: set[int] = set()

    type_map = {
        "ingreso": "income",
        "income": "income",
        "gasto": "expense",
        "expense": "expense",
        "pago de deuda": "debt_payment",
        "pago_deuda": "debt_payment",
        "debt_payment": "debt_payment",
    }

    for idx, raw in enumerate(rows, start=1):
        norm = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}
        ext_id = str(norm.get("codigo") or norm.get("external_id") or "").strip()
        raw_type = str(norm.get("movimiento") or norm.get("tipo") or norm.get("tx_type") or "").strip().lower()
        tx_type = type_map.get(raw_type, raw_type)
        desc = str(norm.get("descripcion") or norm.get("description") or "").strip()

        try:
            ref_date = parse_iso_date(norm.get("fecha") or norm.get("tx_date") or norm.get("date"))
            ref_amount_cents = decimal_to_cents(
                norm.get("monto") if norm.get("monto") is not None else norm.get("amount")
            )
            if ref_amount_cents <= 0:
                raise ValueError("Monto debe ser mayor a 0.")
        except ValueError as exc:
            invalidos_en_referencia.append({"fila": idx, "external_id": ext_id, "motivo": str(exc)})
            continue

        if ext_id:
            if ext_id in seen_ext_ids:
                duplicados_en_referencia.append(
                    {
                        "fila": idx,
                        "external_id": ext_id,
                        "monto_referencia": cents_to_str(ref_amount_cents),
                        "motivo": "Código repetido dentro del archivo de referencia.",
                    }
                )
                continue
            seen_ext_ids.add(ext_id)

        matched = by_ext_id.get(ext_id) if ext_id else None
        if matched is None:
            matched = by_composite.get((ref_date.isoformat(), tx_type, ref_amount_cents, desc.lower()))

        if matched is None:
            faltantes_en_bd.append(
                {
                    "fila": idx,
                    "external_id": ext_id or None,
                    "fecha": ref_date.isoformat(),
                    "tipo": tx_type,
                    "monto_referencia": cents_to_str(ref_amount_cents),
                    "descripcion": desc,
                }
            )
        else:
            matched_tx_ids.add(matched.id)
            if matched.amount_cents == ref_amount_cents:
                coincidencias.append(
                    {
                        "fila": idx,
                        "external_id": ext_id or matched.external_id,
                        "transaction_id": matched.id,
                        "fecha": matched.tx_date.isoformat(),
                        "monto": cents_to_str(matched.amount_cents),
                        "descripcion": matched.description,
                    }
                )
            else:
                diff = ref_amount_cents - matched.amount_cents
                diferencias_monto.append(
                    {
                        "fila": idx,
                        "external_id": ext_id or matched.external_id,
                        "transaction_id": matched.id,
                        "fecha": matched.tx_date.isoformat(),
                        "monto_bd": cents_to_str(matched.amount_cents),
                        "monto_referencia": cents_to_str(ref_amount_cents),
                        "diferencia": cents_to_str(diff),
                        "descripcion": matched.description,
                    }
                )

    finance_service.log_audit(
        db,
        user_id,
        "RECONCILIATION_RUN",
        "reconciliation",
        None,
        "ok",
        {
            "format": file_format,
            "coincidencias": len(coincidencias),
            "diferencias": len(diferencias_monto),
            "faltantes": len(faltantes_en_bd),
            "duplicados": len(duplicados_en_referencia),
        },
    )
    db.commit()

    return {
        "matching_key_policy": "Clave primaria: external_id/codigo; clave alterna: (fecha, tipo, monto, descripcion).",
        "total_reference_rows": len(rows),
        "summary": {
            "coincidencias": len(coincidencias),
            "diferencias_monto": len(diferencias_monto),
            "faltantes_en_bd": len(faltantes_en_bd),
            "duplicados_en_referencia": len(duplicados_en_referencia),
            "invalidos_en_referencia": len(invalidos_en_referencia),
        },
        "coincidencias": coincidencias,
        "diferencias_monto": diferencias_monto,
        "faltantes_en_bd": faltantes_en_bd,
        "duplicados_en_referencia": duplicados_en_referencia,
        "invalidos_en_referencia": invalidos_en_referencia,
    }


def process_simulated_webhook(
    db: Session, user_id: int, payload: SimulatedWebhookRequest
) -> Dict[str, Any]:
    """Simulación explícita de evento/webhook externo con idempotencia por `event_id`."""
    event_id = payload.event_id.strip()
    existing = db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.user_id == user_id, WebhookEvent.event_id == event_id
        )
    )
    if existing is not None:
        existing.received_count += 1
        existing.last_received_at = utc_now()
        finance_service.log_audit(
            db,
            user_id,
            "WEBHOOK_IDEMPOTENT_REPLAY",
            "webhook_event",
            existing.event_id,
            "ok",
            {"received_count": existing.received_count, "simulated": True},
        )
        db.commit()
        return {
            "simulated": True,
            "event_id": existing.event_id,
            "event_type": existing.event_type,
            "idempotent_replay": True,
            "received_count": existing.received_count,
            "created_transaction_id": existing.created_transaction_id,
            "message": (
                f"Evento simulado '{existing.event_id}' ya fue procesado anteriormente "
                f"(recepciones: {existing.received_count}). No se generó ningún efecto financiero duplicado."
            ),
        }

    account = db.scalar(
        select(Account).where(
            Account.user_id == user_id,
            func.lower(Account.name) == payload.account_name.strip().lower(),
            Account.is_active.is_(True),
        )
    )
    if account is None:
        raise HTTPException(
            status_code=400, detail=f"Cuenta '{payload.account_name}' no encontrada para el webhook simulado."
        )

    created_tx_id: int
    if payload.event_type == "debt.payment_confirmed":
        debt_stmt = select(Debt).where(
            Debt.user_id == user_id, Debt.is_active.is_(True), Debt.status == "activa"
        )
        if payload.debt_name:
            debt_stmt = debt_stmt.where(func.lower(Debt.name) == payload.debt_name.strip().lower())
        debt = db.scalar(debt_stmt.order_by(Debt.id.asc()))
        if debt is None:
            raise HTTPException(status_code=400, detail="Deuda activa no encontrada para el evento simulado.")
        res = finance_service.register_debt_payment(
            db=db,
            user_id=user_id,
            debt_id=debt.id,
            payload=DebtPaymentCreate(
                account_id=account.id,
                amount=to_decimal(payload.amount),
                interest_amount=to_decimal("0.00"),
                payment_date=payload.tx_date,
                note=f"[Webhook Simulado] {payload.description}",
            ),
            source="webhook",
            external_id=event_id,
            record_in_stack=True,
        )
        created_tx_id = res["payment"]["transaction_id"]
    else:
        tx_type = "income" if payload.event_type == "income.received" else "expense"
        category = db.scalar(
            select(Category).where(
                Category.user_id == user_id,
                func.lower(Category.name) == payload.category_name.strip().lower(),
                Category.tx_type == tx_type,
            )
        )
        if category is None:
            raise HTTPException(
                status_code=400,
                detail=f"Categoría '{payload.category_name}' ({tx_type}) no encontrada.",
            )
        tx_data, _ = finance_service.create_transaction(
            db=db,
            user_id=user_id,
            payload=TransactionCreate(
                tx_date=payload.tx_date,
                tx_type=tx_type,  # type: ignore[arg-type]
                subtype=payload.subtype,
                amount=to_decimal(payload.amount),
                account_id=account.id,
                category_id=category.id,
                description=f"[Webhook Simulado] {payload.description}",
                external_id=event_id,
            ),
            idempotency_key=f"wh:{event_id}",
            source="webhook",
            record_in_stack=True,
        )
        created_tx_id = tx_data["id"]

    wh = WebhookEvent(
        user_id=user_id,
        event_id=event_id,
        event_type=payload.event_type,
        payload_json=json_dumps_safe(payload.model_dump()),
        status="processed",
        created_transaction_id=created_tx_id,
        received_count=1,
    )
    db.add(wh)
    finance_service.log_audit(
        db,
        user_id,
        "WEBHOOK_PROCESSED",
        "webhook_event",
        event_id,
        "ok",
        {"created_transaction_id": created_tx_id, "simulated": True},
    )
    db.commit()

    return {
        "simulated": True,
        "event_id": wh.event_id,
        "event_type": wh.event_type,
        "idempotent_replay": False,
        "received_count": 1,
        "created_transaction_id": created_tx_id,
        "message": (
            f"Evento simulado '{wh.event_id}' procesado correctamente "
            f"(movimiento #{created_tx_id}). Reenvíe el mismo event_id para comprobar idempotencia."
        ),
    }


def list_audit_logs(db: Session, user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.user_id == user_id)
        .order_by(AuditLog.id.desc())
        .limit(min(limit, 200))
    ).all()
    return [
        {
            "id": r.id,
            "action": r.action,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "result": r.result,
            "detail": json.loads(r.detail_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
