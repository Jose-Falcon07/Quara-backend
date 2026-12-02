"""Punto de entrada principal de Quara Backend (FastAPI)."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import SessionLocal, init_db
from .routers import (
    accounts,
    ai,
    auth,
    debts,
    queue,
    reconciliation,
    recurring,
    reports,
    stack,
    transactions,
)
from .services import seed_service
from .services.queue_service import queue_service
from .services.stack_service import stack_service


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        user = seed_service.seed_if_empty(db)
        stack_service.hydrate_user(db, user.id)
        queue_service.hydrate_user(db, user.id)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "API REST de Quara: Gestor de finanzas personales en USD con estructuras "
        "Pila (LIFO) y Cola Enlazada (FIFO) en Python, persistencia SQLite/PostgreSQL "
        "y Asistente de IA conectado a OpenRouter."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(accounts.router)
app.include_router(transactions.router)
app.include_router(recurring.router)
app.include_router(debts.router)
app.include_router(reports.router)
app.include_router(stack.router)
app.include_router(queue.router)
app.include_router(reconciliation.router)
app.include_router(ai.router)


@app.get("/")
def root():
    return {
        "app": settings.app_name,
        "docs": "/docs",
        "health": "/api/v1/health",
    }
