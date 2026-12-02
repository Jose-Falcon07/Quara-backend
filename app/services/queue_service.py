"""Servicio de Cola Enlazada (FIFO) para importación y procesamiento CSV/JSON.

Regla clave: la estructura `Cola` (implementada mediante `Nodo` enlazados en
Python) garantiza el procesamiento en estricto orden FIFO (`enqueue`, `dequeue`,
`front`, `mostrar`, `cantidad`). La tabla `import_queue_records` persiste los
registros pendientes, procesados y rechazados para sobrevivir reinicios.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from estructuras.cola import Cola, ColaVaciaError

from ..config import settings
from ..models import Account, Category, Debt, ImportQueueRecord, Transaction
from ..schemas import DebtPaymentCreate, TransactionCreate
from ..utils import cents_to_str, json_dumps_safe, parse_iso_date, to_decimal, utc_now
from . import finance_service

TYPE_ALIASES = {
    "ingreso": "income",
    "income": "income",
    "gasto": "expense",
    "expense": "expense",
    "pago de deuda": "debt_payment",
    "pago_deuda": "debt_payment",
    "debt_payment": "debt_payment",
}


class QueueService:
    """Administra una instancia pura de `Cola` enlazada por usuario sincronizada con BD."""

    def __init__(self) -> None:
        self._colas: Dict[int, Cola] = {}
        self._hydrated_users: set[int] = set()

    def clear_memory(self) -> None:
        self._colas.clear()
        self._hydrated_users.clear()

    def get_cola(self, db: Session, user_id: int) -> Cola:
        if user_id not in self._hydrated_users:
            self.hydrate_user(db, user_id)
        return self._colas.setdefault(user_id, Cola())

    def hydrate_user(self, db: Session, user_id: int) -> Cola:
        """Reconstruye la Cola enlazada en memoria a partir de registros pendientes en BD."""
        cola = Cola()
        pending = db.scalars(
            select(ImportQueueRecord)
            .where(
                ImportQueueRecord.user_id == user_id,
                ImportQueueRecord.status == "pendiente",
            )
            .order_by(ImportQueueRecord.id.asc())
        ).all()
        for row in pending:
            item = self._record_to_queue_item(row)
            cola.enqueue(item)
        self._colas[user_id] = cola
        self._hydrated_users.add(user_id)
        return cola

    @staticmethod
    def _record_to_queue_item(row: ImportQueueRecord) -> Dict[str, Any]:
        payload = json.loads(row.raw_payload_json)
        return {
            "queue_record_id": row.id,
            "batch_id": row.batch_id,
            "external_id": row.external_id,
            "source_format": row.source_format,
            "status": row.status,
            "payload": payload,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    def enqueue_csv(self, db: Session, user_id: int, raw_bytes: bytes) -> Dict[str, Any]:
        if len(raw_bytes) > settings.max_upload_bytes:
            raise HTTPException(
                status_code=400, detail="El archivo supera el tamaño máximo permitido (2 MB)."
            )
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="El archivo CSV debe estar codificado en UTF-8.") from exc

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise HTTPException(status_code=400, detail="El archivo CSV está vacío o sin encabezados.")
        records = [dict(row) for row in reader if any(str(v or "").strip() for v in row.values())]
        return self.enqueue_records(db, user_id, records, source_format="csv")

    def enqueue_json_bytes(self, db: Session, user_id: int, raw_bytes: bytes) -> Dict[str, Any]:
        if len(raw_bytes) > settings.max_upload_bytes:
            raise HTTPException(
                status_code=400, detail="El archivo supera el tamaño máximo permitido (2 MB)."
            )
        try:
            parsed = json.loads(raw_bytes.decode("utf-8-sig"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail="JSON inválido o mal formado.") from exc
        records = parsed if isinstance(parsed, list) else parsed.get("records", [])
        if not isinstance(records, list):
            raise HTTPException(status_code=400, detail="El JSON debe contener una lista de movimientos.")
        return self.enqueue_records(db, user_id, records, source_format="json")

    def enqueue_records(
        self, db: Session, user_id: int, records: List[Dict[str, Any]], source_format: str = "json"
    ) -> Dict[str, Any]:
        if not records:
            raise HTTPException(status_code=400, detail="No se encontraron movimientos para encolar.")

        batch_id = f"LOT-{uuid.uuid4().hex[:8].upper()}"
        cola = self.get_cola(db, user_id)
        enqueued_items: List[Dict[str, Any]] = []

        for idx, raw in enumerate(records, start=1):
            normalized = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}
            ext_id = str(
                normalized.get("codigo")
                or normalized.get("external_id")
                or normalized.get("id_externo")
                or f"{batch_id}-{idx:03d}"
            ).strip()
            rec = ImportQueueRecord(
                user_id=user_id,
                batch_id=batch_id,
                external_id=ext_id,
                source_format=source_format,
                raw_payload_json=json_dumps_safe(normalized),
                status="pendiente",
            )
            db.add(rec)
            db.flush()
            item = self._record_to_queue_item(rec)
            cola.enqueue(item)
            enqueued_items.append(item)

        finance_service.log_audit(
            db,
            user_id,
            "QUEUE_ENQUEUE",
            "import_queue",
            batch_id,
            "ok",
            {"count": len(enqueued_items), "format": source_format},
        )
        db.commit()
        return {
            "batch_id": batch_id,
            "enqueued_count": len(enqueued_items),
            "pending_total": cola.cantidad(),
            "items": enqueued_items,
        }

    def mostrar(self, db: Session, user_id: int) -> Dict[str, Any]:
        cola = self.get_cola(db, user_id)
        return {
            "cantidad": cola.cantidad(),
            "esta_vacia": cola.esta_vacia(),
            "pendientes": cola.mostrar(),
            "complejidad": {
                "ENQUEUE": "O(1)",
                "DEQUEUE": "O(1)",
                "FRONT": "O(1)",
                "MOSTRAR": "O(n)",
            },
        }

    def front(self, db: Session, user_id: int) -> Dict[str, Any]:
        cola = self.get_cola(db, user_id)
        try:
            return cola.front()
        except ColaVaciaError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    def process_next(self, db: Session, user_id: int) -> Dict[str, Any]:
        """Ejecuta DEQUEUE y PROCESAR sobre el primer movimiento pendiente (FIFO)."""
        cola = self.get_cola(db, user_id)
        try:
            item: Dict[str, Any] = cola.dequeue()
        except ColaVaciaError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        record = db.get(ImportQueueRecord, item["queue_record_id"])
        if record is None:
            raise HTTPException(status_code=404, detail="Registro de cola no encontrado en BD.")

        payload = item["payload"]
        ext_id = (record.external_id or "").strip()

        validation_error = self._validate_and_execute(db, user_id, record, payload, ext_id)
        if validation_error is not None:
            record.status = "rechazado"
            record.rejection_reason = validation_error
            record.processed_at = utc_now()
            finance_service.log_audit(
                db,
                user_id,
                "QUEUE_REJECTED",
                "import_queue",
                record.id,
                "rejected",
                {"external_id": ext_id, "reason": validation_error},
            )
            db.commit()
            return {
                "status": "rechazado",
                "queue_record_id": record.id,
                "external_id": ext_id,
                "reason": validation_error,
                "remaining_in_queue": cola.cantidad(),
            }

        db.refresh(record)
        return {
            "status": "procesado",
            "queue_record_id": record.id,
            "external_id": ext_id,
            "created_transaction_id": record.created_transaction_id,
            "remaining_in_queue": cola.cantidad(),
        }

    def process_all(self, db: Session, user_id: int) -> Dict[str, Any]:
        cola = self.get_cola(db, user_id)
        if cola.esta_vacia():
            raise HTTPException(
                status_code=400, detail="La cola está vacía; no hay movimientos pendientes por procesar."
            )
        results: List[Dict[str, Any]] = []
        processed = 0
        rejected = 0
        while not cola.esta_vacia():
            res = self.process_next(db, user_id)
            results.append(res)
            if res["status"] == "procesado":
                processed += 1
            else:
                rejected += 1
        return {
            "total_attended": len(results),
            "processed_count": processed,
            "rejected_count": rejected,
            "remaining_in_queue": cola.cantidad(),
            "order_applied": "FIFO",
            "results": results,
        }

    def results(self, db: Session, user_id: int) -> Dict[str, Any]:
        rows = db.scalars(
            select(ImportQueueRecord)
            .where(ImportQueueRecord.user_id == user_id)
            .order_by(ImportQueueRecord.id.asc())
        ).all()

        grouped: Dict[str, List[Dict[str, Any]]] = {
            "pendientes": [],
            "procesados": [],
            "rechazados": [],
        }
        for r in rows:
            entry = {
                "id": r.id,
                "batch_id": r.batch_id,
                "external_id": r.external_id,
                "source_format": r.source_format,
                "status": r.status,
                "rejection_reason": r.rejection_reason,
                "created_transaction_id": r.created_transaction_id,
                "payload": json.loads(r.raw_payload_json),
                "processed_at": r.processed_at.isoformat() if r.processed_at else None,
            }
            if r.status == "pendiente":
                grouped["pendientes"].append(entry)
            elif r.status == "procesado":
                grouped["procesados"].append(entry)
            else:
                grouped["rechazados"].append(entry)

        return {
            "counts": {
                "pendientes": len(grouped["pendientes"]),
                "procesados": len(grouped["procesados"]),
                "rechazados": len(grouped["rechazados"]),
            },
            **grouped,
        }

    def _validate_and_execute(
        self,
        db: Session,
        user_id: int,
        record: ImportQueueRecord,
        payload: Dict[str, Any],
        ext_id: str,
    ) -> Optional[str]:
        """Valida un registro de la cola; retorna mensaje de error si es inválido o duplicado."""
        # 1. Duplicado por external_id ya procesado o ya registrado como movimiento activo
        if ext_id:
            dup_tx = db.scalar(
                select(Transaction.id).where(
                    Transaction.user_id == user_id,
                    Transaction.external_id == ext_id,
                    Transaction.is_voided.is_(False),
                )
            )
            dup_queue = db.scalar(
                select(ImportQueueRecord.id).where(
                    ImportQueueRecord.user_id == user_id,
                    ImportQueueRecord.external_id == ext_id,
                    ImportQueueRecord.status == "procesado",
                    ImportQueueRecord.id != record.id,
                )
            )
            if dup_tx is not None or dup_queue is not None:
                return f"Registro duplicado: el código externo '{ext_id}' ya fue procesado anteriormente."

        # 2. Tipo de movimiento
        raw_type = str(
            payload.get("movimiento") or payload.get("tipo") or payload.get("tx_type") or ""
        ).strip().lower()
        tx_type = TYPE_ALIASES.get(raw_type)
        if tx_type is None:
            return f"Tipo de movimiento inválido: '{raw_type}'. Use Ingreso, Gasto o Pago de deuda."

        # 3. Monto
        raw_amount = payload.get("monto") if payload.get("monto") is not None else payload.get("amount")
        if raw_amount is None or str(raw_amount).strip() == "":
            return "El monto es obligatorio."
        try:
            amount_dec = to_decimal(raw_amount)
        except ValueError as exc:
            return str(exc)
        if amount_dec <= Decimal("0.00"):
            return f"Monto inválido ({amount_dec}): debe ser mayor que 0.00."

        # 4. Fecha
        raw_date = payload.get("fecha") or payload.get("tx_date") or payload.get("date")
        try:
            tx_date = parse_iso_date(raw_date)
        except ValueError as exc:
            return str(exc)

        # 5. Cuenta
        acc_name = str(
            payload.get("cuenta") or payload.get("account") or "Cuenta Corriente Principal"
        ).strip()
        account = db.scalar(
            select(Account).where(
                Account.user_id == user_id,
                func.lower(Account.name) == acc_name.lower(),
                Account.is_active.is_(True),
            )
        )
        if account is None:
            return f"La cuenta '{acc_name}' no existe para el usuario."

        description = str(
            payload.get("descripcion") or payload.get("description") or f"Importación {ext_id}"
        ).strip()
        if len(description) < 2:
            return "La descripción es obligatoria."

        # 6. Procesamiento según tipo
        if tx_type == "debt_payment":
            debt_name = str(payload.get("deuda") or payload.get("debt") or "").strip()
            if debt_name:
                debt = db.scalar(
                    select(Debt).where(
                        Debt.user_id == user_id,
                        func.lower(Debt.name) == debt_name.lower(),
                        Debt.is_active.is_(True),
                    )
                )
            else:
                debt = db.scalar(
                    select(Debt)
                    .where(
                        Debt.user_id == user_id, Debt.is_active.is_(True), Debt.status == "activa"
                    )
                    .order_by(Debt.id.asc())
                )
            if debt is None:
                return f"No se encontró una deuda activa para aplicar el pago ('{debt_name}')."

            interest_raw = payload.get("interes") or payload.get("interest_amount") or "0.00"
            try:
                interest_dec = to_decimal(interest_raw)
            except ValueError as exc:
                return f"Interés inválido: {exc}"

            try:
                res = finance_service.register_debt_payment(
                    db=db,
                    user_id=user_id,
                    debt_id=debt.id,
                    payload=DebtPaymentCreate(
                        account_id=account.id,
                        amount=amount_dec,
                        interest_amount=interest_dec,
                        payment_date=tx_date,
                        note=description,
                    ),
                    source=record.source_format,
                    external_id=ext_id,
                    record_in_stack=True,
                )
            except HTTPException as exc:
                return str(exc.detail)

            record.status = "procesado"
            record.created_transaction_id = res["payment"]["transaction_id"]
            record.processed_at = utc_now()
            db.commit()
            return None

        # Ingreso o gasto
        default_cat = "Salario" if tx_type == "income" else "Alimentación"
        cat_name = str(payload.get("categoria") or payload.get("category") or default_cat).strip()
        category = db.scalar(
            select(Category).where(
                Category.user_id == user_id,
                func.lower(Category.name) == cat_name.lower(),
                Category.tx_type == tx_type,
            )
        )
        if category is None:
            return f"La categoría '{cat_name}' no existe para movimientos de tipo '{tx_type}'."

        subtype = str(payload.get("subtipo") or payload.get("subtype") or category.subtype).strip().lower()
        if tx_type == "expense" and subtype not in ("fijo", "variable"):
            return f"Subtipo de gasto inválido: '{subtype}'. Use 'fijo' o 'variable'."
        if tx_type == "income" and subtype not in ("fijo", "variable", "inversion"):
            return f"Subtipo de ingreso inválido: '{subtype}'. Use 'fijo', 'variable' o 'inversion'."

        try:
            tx_data, is_replay = finance_service.create_transaction(
                db=db,
                user_id=user_id,
                payload=TransactionCreate(
                    tx_date=tx_date,
                    tx_type=tx_type,  # type: ignore[arg-type]
                    subtype=subtype,  # type: ignore[arg-type]
                    amount=amount_dec,
                    account_id=account.id,
                    category_id=category.id,
                    description=description,
                    external_id=ext_id,
                ),
                source=record.source_format,
                record_in_stack=True,
            )
        except HTTPException as exc:
            return str(exc.detail)

        if is_replay:
            return f"Registro duplicado: '{ext_id}' ya existía en el historial."

        record.status = "procesado"
        record.created_transaction_id = tx_data["id"]
        record.processed_at = utc_now()
        db.commit()
        return None


queue_service = QueueService()
