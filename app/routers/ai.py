"""Rutas del Asistente de Inteligencia Artificial conectado a OpenRouter."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import AIChatRequest, AIClassifyRequest, AIStatementRequest
from ..security import get_current_user
from ..services import ai_service

router = APIRouter(prefix="/api/v1/ai", tags=["Asistente de IA (OpenRouter)"])


@router.get("/status")
def get_ai_status(current_user: User = Depends(get_current_user)):
    return ai_service.ai_status()


@router.post("/chat")
def ai_chat(
    payload: AIChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ai_service.chat_with_assistant(db, current_user, payload.question, payload.month)


@router.post("/classify")
def ai_classify(
    payload: AIClassifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    amt = f"{payload.amount:.2f}" if payload.amount is not None else None
    return ai_service.classify_movement(db, current_user, payload.description, amt)


@router.post("/debt-advice")
def ai_debt_advice(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ai_service.debt_payoff_advice(db, current_user)


@router.post("/statement-analysis")
def ai_statement_analysis(
    payload: AIStatementRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ai_service.analyze_statement(
        db, current_user, payload.period, payload.reference_month
    )
