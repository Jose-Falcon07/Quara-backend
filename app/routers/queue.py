"""Rutas de la estructura de datos COLA ENLAZADA (FIFO): ENQUEUE, DEQUEUE, FRONT, MOSTRAR."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import QueueImportJsonRequest
from ..security import get_current_user
from ..services.queue_service import queue_service

router = APIRouter(prefix="/api/v1/queue", tags=["Estructura de Datos - Cola Enlazada (FIFO)"])


@router.post("/import", status_code=201)
async def import_file_to_queue(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filename = (file.filename or "").lower()
    raw = await file.read()
    if filename.endswith(".csv"):
        return queue_service.enqueue_csv(db, current_user.id, raw)
    if filename.endswith(".json"):
        return queue_service.enqueue_json_bytes(db, current_user.id, raw)
    raise HTTPException(
        status_code=400,
        detail="Formato no soportado. Suba un archivo .csv o .json.",
    )


@router.post("/import-json", status_code=201)
def import_json_body(
    payload: QueueImportJsonRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return queue_service.enqueue_records(db, current_user.id, payload.records, source_format="json")


@router.get("")
def show_queue(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = queue_service.mostrar(db, current_user.id)
    return {
        "estructura": "Cola Enlazada (Queue - FIFO)",
        "implementacion": "Nodos enlazados en Python (estructuras/nodo.py y estructuras/cola.py)",
        **data,
    }


@router.get("/front")
def front_queue(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "operacion": "FRONT",
        "complejidad": "O(1)",
        "siguiente_pendiente": queue_service.front(db, current_user.id),
    }


@router.post("/process-next")
def process_next(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return queue_service.process_next(db, current_user.id)


@router.post("/process-all")
def process_all(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return queue_service.process_all(db, current_user.id)


@router.get("/results")
def queue_results(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return queue_service.results(db, current_user.id)
