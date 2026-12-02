"""Servicio de Pila (LIFO): historial de acciones y reversión atómica en BD.

Regla clave: la estructura `Pila` en Python gestiona el orden LIFO en memoria
(`push`, `pop`, `peek`, `mostrar`), mientras que la tabla `stack_history` en
SQLite/PostgreSQL brinda persistencia y trazabilidad ante reinicios.
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from estructuras.pila import AccionFinanciera, Pila, PilaVaciaError

from ..models import (
    Account,
    AuditLog,
    Debt,
    DebtPayment,
    RecurringCharge,
    StackHistoryRecord,
    Transaction,
)
from ..utils import cents_to_str, json_dumps_safe, utc_now


class StackService:
    """Administra una instancia pura de `Pila` por usuario sincronizada con la BD."""

    def __init__(self) -> None:
        self._pilas: Dict[int, Pila] = {}
        self._hydrated_users: set[int] = set()

    def clear_memory(self) -> None:
        """Limpia las pilas en memoria (útil para pruebas de reinicio y reset demo)."""
        self._pilas.clear()
        self._hydrated_users.clear()

    def get_pila(self, db: Session, user_id: int) -> Pila:
        """Obtiene la Pila del usuario, hidratándola desde la BD si es la primera vez."""
        if user_id not in self._hydrated_users:
            self.hydrate_user(db, user_id)
        return self._pilas.setdefault(user_id, Pila())

    def hydrate_user(self, db: Session, user_id: int) -> Pila:
        """Reconstruye la Pila en Python desde los registros activos en la BD."""
        pila = Pila()
        rows = db.scalars(
            select(StackHistoryRecord)
            .where(
                StackHistoryRecord.user_id == user_id,
                StackHistoryRecord.is_active_in_stack.is_(True),
            )
            .order_by(StackHistoryRecord.id.asc())
        ).all()
        for row in rows:
            accion = AccionFinanciera(
                id_accion=row.action_uid,
                tipo_accion=row.action_type,
                entidad=row.entity_type,
                entidad_id=row.entity_id,
                descripcion=row.description,
                monto=row.amount_display,
                reversible=row.reversible,
                estado_anterior=json.loads(row.previous_state_json)
                if row.previous_state_json
                else None,
                estado_nuevo=json.loads(row.new_state_json)
                if row.new_state_json
                else None,
                timestamp=row.created_at.isoformat() if row.created_at else utc_now().isoformat(),
            )
            pila.push(accion)
        self._pilas[user_id] = pila
        self._hydrated_users.add(user_id)
        return pila

    def push_action(
        self,
        db: Session,
        user_id: int,
        action_type: str,
        entity_type: str,
        entity_id: Optional[int],
        description: str,
        amount_display: str = "0.00",
        previous_state: Optional[Dict[str, Any]] = None,
        new_state: Optional[Dict[str, Any]] = None,
        reversible: bool = True,
    ) -> AccionFinanciera:
        """Agrega una acción a la BD (sin commit) y retorna el objeto para confirmar en Pila."""
        action_uid = f"ACT-{uuid.uuid4().hex[:10].upper()}"
        accion = AccionFinanciera(
            id_accion=action_uid,
            tipo_accion=action_type,
            entidad=entity_type,
            entidad_id=entity_id,
            descripcion=description,
            monto=amount_display,
            reversible=reversible,
            estado_anterior=previous_state,
            estado_nuevo=new_state,
        )
        record = StackHistoryRecord(
            user_id=user_id,
            action_uid=action_uid,
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            description=description,
            amount_display=amount_display,
            reversible=reversible,
            previous_state_json=json_dumps_safe(previous_state) if previous_state is not None else None,
            new_state_json=json_dumps_safe(new_state) if new_state is not None else None,
            is_active_in_stack=True,
        )
        db.add(record)
        pila = self.get_pila(db, user_id)
        pila.push(accion)
        return accion

    def mostrar(self, db: Session, user_id: int) -> List[Dict[str, Any]]:
        """Ejecuta MOSTRAR en la Pila (orden LIFO: cima primero)."""
        pila = self.get_pila(db, user_id)
        return [item.to_dict() for item in pila.mostrar()]

    def peek(self, db: Session, user_id: int) -> Dict[str, Any]:
        """Ejecuta PEEK en la Pila; valida si está vacía."""
        pila = self.get_pila(db, user_id)
        try:
            cima: AccionFinanciera = pila.peek()
            return cima.to_dict()
        except PilaVaciaError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    def stats(self, db: Session, user_id: int) -> Dict[str, Any]:
        pila = self.get_pila(db, user_id)
        cima = None if pila.esta_vacia() else pila.peek().to_dict()
        return {
            "tamano": pila.tamano(),
            "esta_vacia": pila.esta_vacia(),
            "cima": cima,
            "complejidad": {
                "PUSH": "O(1)",
                "POP": "O(1)",
                "PEEK": "O(1)",
                "MOSTRAR": "O(n)",
            },
        }

    def deshacer(self, db: Session, user_id: int) -> Dict[str, Any]:
        """Ejecuta POP + DESHACER revirtiendo atómicamente el efecto financiero en BD."""
        pila = self.get_pila(db, user_id)
        try:
            accion: AccionFinanciera = pila.pop()
        except PilaVaciaError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        if not accion.reversible:
            pila.push(accion)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La última acción en la pila no es reversible.",
            )

        try:
            reversal_detail = self._apply_reversal(db, user_id, accion)
            record = db.scalar(
                select(StackHistoryRecord).where(
                    StackHistoryRecord.action_uid == accion.id_accion,
                    StackHistoryRecord.user_id == user_id,
                )
            )
            if record is not None:
                record.is_active_in_stack = False
                record.undone_at = utc_now()

            db.add(
                AuditLog(
                    user_id=user_id,
                    action="STACK_UNDO",
                    entity=accion.entidad,
                    entity_id=str(accion.entidad_id or ""),
                    result="ok",
                    detail_json=json_dumps_safe(
                        {
                            "action_uid": accion.id_accion,
                            "reverted_action_type": accion.tipo_accion,
                            "detail": reversal_detail,
                        }
                    ),
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            # Mantener consistencia entre Pila en memoria y BD si algo falló
            pila.push(accion)
            raise

        return {
            "mensaje": f"Operación revertida correctamente: {accion.descripcion}",
            "accion_revertida": accion.to_dict(),
            "detalle_reversion": reversal_detail,
            "tamano_restante": pila.tamano(),
        }

    def _apply_reversal(
        self, db: Session, user_id: int, accion: AccionFinanciera
    ) -> str:
        """Aplica la operación inversa exacta en la base de datos dentro de la transacción."""
        tipo = accion.tipo_accion

        if tipo == "CREAR_MOVIMIENTO":
            tx = db.get(Transaction, accion.entidad_id)
            if tx is None or tx.user_id != user_id:
                raise HTTPException(status_code=404, detail="Movimiento a revertir no encontrado.")
            tx.is_voided = True
            return f"Movimiento #{tx.id} anulado y saldo de cuenta recalculado."

        if tipo == "EDITAR_MOVIMIENTO":
            tx = db.get(Transaction, accion.entidad_id)
            prev = accion.estado_anterior or {}
            if tx is None or tx.user_id != user_id:
                raise HTTPException(status_code=404, detail="Movimiento a restaurar no encontrado.")
            tx.tx_date = date.fromisoformat(prev["tx_date"])
            tx.tx_type = prev["tx_type"]
            tx.subtype = prev["subtype"]
            tx.amount_cents = int(prev["amount_cents"])
            tx.account_id = int(prev["account_id"])
            tx.category_id = prev.get("category_id")
            tx.description = prev["description"]
            tx.is_voided = bool(prev.get("is_voided", False))
            return (
                f"Movimiento #{tx.id} restaurado a su monto anterior "
                f"USD {cents_to_str(tx.amount_cents)}."
            )

        if tipo == "ANULAR_MOVIMIENTO":
            tx = db.get(Transaction, accion.entidad_id)
            if tx is None or tx.user_id != user_id:
                raise HTTPException(status_code=404, detail="Movimiento a reactivar no encontrado.")
            tx.is_voided = False
            return f"Movimiento #{tx.id} reactivado y saldo actualizado."

        if tipo == "PAGAR_DEUDA":
            payment = db.get(DebtPayment, accion.entidad_id)
            if payment is None or payment.user_id != user_id:
                raise HTTPException(status_code=404, detail="Pago de deuda a revertir no encontrado.")
            debt = db.get(Debt, payment.debt_id)
            tx = db.get(Transaction, payment.transaction_id)
            if debt is None or tx is None:
                raise HTTPException(status_code=404, detail="Referencias del pago no encontradas.")
            payment.is_voided = True
            tx.is_voided = True
            debt.remaining_balance_cents = min(
                debt.initial_balance_cents,
                debt.remaining_balance_cents + payment.principal_cents,
            )
            if debt.remaining_balance_cents > 0:
                debt.status = "activa"
            return (
                f"Abono #{payment.id} revertido. Saldo de deuda '{debt.name}' "
                f"restaurado a USD {cents_to_str(debt.remaining_balance_cents)}."
            )

        if tipo == "PAGAR_RECURRENTE":
            prev = accion.estado_anterior or {}
            tx = db.get(Transaction, accion.entidad_id)
            rec = db.get(RecurringCharge, prev.get("recurring_id"))
            if tx is not None and tx.user_id == user_id:
                tx.is_voided = True
            if rec is not None and rec.user_id == user_id:
                rec.status = prev.get("status", "pendiente")
                if prev.get("next_due_date"):
                    rec.next_due_date = date.fromisoformat(prev["next_due_date"])
            return "Pago de cargo recurrente revertido y compromiso restaurado a pendiente."

        if tipo == "TRANSFERENCIA":
            group_id = (accion.estado_nuevo or {}).get("transfer_group_id")
            legs = db.scalars(
                select(Transaction).where(
                    Transaction.user_id == user_id,
                    Transaction.transfer_group_id == group_id,
                )
            ).all()
            for leg in legs:
                leg.is_voided = True
            return f"Transferencia {group_id} anulada en ambas cuentas."

        if tipo == "CREAR_CUENTA":
            acc = db.get(Account, accion.entidad_id)
            if acc is None or acc.user_id != user_id:
                raise HTTPException(status_code=404, detail="Cuenta no encontrada.")
            has_tx = db.scalar(
                select(Transaction.id).where(
                    Transaction.account_id == acc.id, Transaction.is_voided.is_(False)
                )
            )
            if has_tx is not None:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede revertir la creación de una cuenta que ya tiene movimientos activos.",
                )
            acc.is_active = False
            return f"Cuenta '{acc.name}' desactivada."

        if tipo == "CREAR_DEUDA":
            debt = db.get(Debt, accion.entidad_id)
            if debt is None or debt.user_id != user_id:
                raise HTTPException(status_code=404, detail="Deuda no encontrada.")
            has_pay = db.scalar(
                select(DebtPayment.id).where(
                    DebtPayment.debt_id == debt.id, DebtPayment.is_voided.is_(False)
                )
            )
            if has_pay is not None:
                raise HTTPException(
                    status_code=400,
                    detail="No se puede revertir la creación de una deuda con abonos activos.",
                )
            debt.is_active = False
            return f"Deuda '{debt.name}' desactivada."

        raise HTTPException(
            status_code=400,
            detail=f"Tipo de acción no soportado para reversión: {tipo}",
        )


stack_service = StackService()
