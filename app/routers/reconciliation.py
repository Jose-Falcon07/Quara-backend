"""Rutas de conciliación contra archivo de referencia, webhook simulado y auditoría."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import SimulatedWebhookRequest
from ..security import get_current_user
from ..services import reconciliation_service

router = APIRouter(prefix="/api/v1", tags=["Conciliación, Webhook Simulado y Trazabilidad"])


@router.post("/reconciliation/compare")
async def compare_reference(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filename = (file.filename or "").lower()
    raw = await file.read()
    if filename.endswith(".csv"):
        fmt = "csv"
    elif filename.endswith(".json"):
        fmt = "json"
    else:
        raise HTTPException(status_code=400, detail="Use un archivo de referencia .csv o .json.")
    return reconciliation_service.compare_reference_file(db, current_user.id, raw, fmt)


@router.post("/webhooks/simulated/payment")
def simulated_webhook_payment(
    payload: SimulatedWebhookRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return reconciliation_service.process_simulated_webhook(db, current_user.id, payload)


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"logs": reconciliation_service.list_audit_logs(db, current_user.id, limit)}
