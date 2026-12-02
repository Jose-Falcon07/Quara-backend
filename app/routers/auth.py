"""Rutas de salud, autenticación JWT, perfil demo y restablecimiento reproducible."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import User
from ..schemas import DemoResetRequest, LoginRequest, ProfileUpdateRequest
from ..security import create_access_token, get_current_user, verify_password
from ..services import ai_service, finance_service, seed_service

router = APIRouter(prefix="/api/v1", tags=["Sistema y Autenticación"])


@router.get("/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "currency": settings.currency,
        "database_engine": settings.db_engine_name,
        "ai": ai_service.ai_status(),
    }


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username.strip()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas.",
        )
    token = create_access_token(user.id, user.username)
    finance_service.log_audit(db, user.id, "LOGIN", "user", user.id, "ok", {"username": user.username})
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "full_name": user.full_name,
            "currency": user.currency,
            "financial_context": user.financial_context,
        },
    }


@router.get("/auth/me")
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "full_name": current_user.full_name,
        "currency": current_user.currency,
        "financial_context": current_user.financial_context,
        "accounts": finance_service.list_accounts(db, current_user.id),
    }


@router.put("/auth/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.financial_context is not None:
        current_user.financial_context = payload.financial_context.strip()
    db.commit()
    db.refresh(current_user)
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "currency": current_user.currency,
        "financial_context": current_user.financial_context,
    }


@router.post("/demo/reset")
def reset_demo(
    payload: DemoResetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not payload.confirm:
        raise HTTPException(
            status_code=400,
            detail="Debes confirmar con confirm=true para reemplazar los datos de prueba.",
        )
    user = seed_service.reset_demo_scenario(db)
    token = create_access_token(user.id, user.username)
    return {
        "mensaje": "Escenario de demostración de 6 meses (Jun–Nov 2026) restablecido correctamente.",
        "access_token": token,
        "summary": seed_service.get_demo_summary(db, user),
    }
