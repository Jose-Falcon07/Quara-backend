"""Rutas de la estructura de datos PILA (LIFO): MOSTRAR, PEEK, POP/DESHACER."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..security import get_current_user
from ..services import finance_service
from ..services.stack_service import stack_service

router = APIRouter(prefix="/api/v1/stack", tags=["Estructura de Datos - Pila (LIFO)"])


@router.get("")
def show_stack(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = stack_service.mostrar(db, current_user.id)
    return {
        "estructura": "Pila (Stack - LIFO)",
        "implementacion": "Lista propia en Python (estructuras/pila.py)",
        "tamano": len(items),
        "esta_vacia": len(items) == 0,
        "historial_lifo": items,
    }


@router.get("/peek")
def peek_stack(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"operacion": "PEEK", "complejidad": "O(1)", "cima": stack_service.peek(db, current_user.id)}


@router.post("/undo")
def undo_stack(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    result = stack_service.deshacer(db, current_user.id)
    result["saldos_actualizados"] = finance_service.list_accounts(db, current_user.id)
    result["deudas_actualizadas"] = finance_service.list_debts(db, current_user.id)
    return result


@router.get("/stats")
def stack_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return stack_service.stats(db, current_user.id)
