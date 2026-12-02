"""Modelo relacional SQLAlchemy de Quara (compatible con SQLite y PostgreSQL).

Incluye claves primarias, claves foráneas, restricciones CHECK y UNIQUE para
garantizar integridad directamente en la capa de base de datos.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .utils import utc_now


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    financial_context: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    accounts: Mapped[List["Account"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    categories: Mapped[List["Category"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_account_user_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    account_type: Mapped[str] = mapped_column(String(30), nullable=False, default="corriente")
    initial_balance_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped["User"] = relationship(back_populates="accounts")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "name", "tx_type", name="uq_category_user_name_type"),
        CheckConstraint("tx_type IN ('income', 'expense')", name="ck_category_tx_type"),
        CheckConstraint(
            "subtype IN ('fijo', 'variable', 'inversion')",
            name="ck_category_subtype",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    tx_type: Mapped[str] = mapped_column(String(20), nullable=False)  # income | expense
    subtype: Mapped[str] = mapped_column(String(20), nullable=False, default="variable")  # fijo | variable | inversion

    user: Mapped["User"] = relationship(back_populates="categories")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_transaction_amount_positive"),
        CheckConstraint(
            "tx_type IN ('income', 'expense', 'debt_payment', 'transfer_in', 'transfer_out')",
            name="ck_transaction_type",
        ),
        CheckConstraint(
            "subtype IN ('fijo', 'variable', 'inversion', 'deuda', 'transferencia')",
            name="ck_transaction_subtype",
        ),
        UniqueConstraint("user_id", "idempotency_key", name="uq_tx_user_idempotency"),
        UniqueConstraint("user_id", "external_id", name="uq_tx_user_external_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True, index=True)
    debt_id: Mapped[Optional[int]] = mapped_column(ForeignKey("debts.id", ondelete="SET NULL"), nullable=True, index=True)
    recurring_charge_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("recurring_charges.id", ondelete="SET NULL"), nullable=True
    )
    transfer_group_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)

    tx_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    tx_type: Mapped[str] = mapped_column(String(20), nullable=False)
    subtype: Mapped[str] = mapped_column(String(20), nullable=False, default="variable")
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="manual")  # manual | csv | json | webhook | recurring | seed
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    is_voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class RecurringCharge(Base):
    __tablename__ = "recurring_charges"
    __table_args__ = (
        CheckConstraint("expected_amount_cents > 0", name="ck_recurring_amount_positive"),
        CheckConstraint("due_day >= 1 AND due_day <= 31", name="ck_recurring_due_day"),
        CheckConstraint("subtype IN ('fijo', 'variable')", name="ck_recurring_subtype"),
        CheckConstraint("status IN ('pendiente', 'pagado')", name="ck_recurring_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False)
    concept: Mapped[str] = mapped_column(String(120), nullable=False)
    expected_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subtype: Mapped[str] = mapped_column(String(20), nullable=False, default="fijo")
    frequency: Mapped[str] = mapped_column(String(20), nullable=False, default="mensual")
    due_day: Mapped[int] = mapped_column(Integer, nullable=False)
    next_due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pendiente")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Debt(Base):
    __tablename__ = "debts"
    __table_args__ = (
        CheckConstraint("initial_balance_cents > 0", name="ck_debt_initial_positive"),
        CheckConstraint("remaining_balance_cents >= 0", name="ck_debt_remaining_nonneg"),
        CheckConstraint("monthly_payment_cents > 0", name="ck_debt_monthly_positive"),
        CheckConstraint("interest_rate >= 0", name="ck_debt_interest_nonneg"),
        CheckConstraint("status IN ('activa', 'pagada')", name="ck_debt_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    creditor: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    initial_balance_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remaining_balance_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    monthly_payment_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    interest_rate: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0.0)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_day: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="activa")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DebtPayment(Base):
    __tablename__ = "debt_payments"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="ck_debt_payment_amount_positive"),
        CheckConstraint("principal_cents >= 0", name="ck_debt_payment_principal_nonneg"),
        CheckConstraint("interest_cents >= 0", name="ck_debt_payment_interest_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    debt_id: Mapped[int] = mapped_column(ForeignKey("debts.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    principal_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    interest_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    note: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class StackHistoryRecord(Base):
    """Persistencia del historial de la Pila (para trazabilidad e hidratación al reiniciar)."""

    __tablename__ = "stack_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount_display: Mapped[str] = mapped_column(String(40), nullable=False, default="0.00")
    reversible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    previous_state_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_state_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active_in_stack: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ImportQueueRecord(Base):
    """Persistencia de movimientos importados en la Cola FIFO (pendientes, procesados, rechazados)."""

    __tablename__ = "import_queue_records"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pendiente', 'procesado', 'rechazado')",
            name="ck_import_queue_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    source_format: Mapped[str] = mapped_column(String(10), nullable=False, default="csv")
    raw_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pendiente", index=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_transaction_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class WebhookEvent(Base):
    """Registro idempotente de eventos externos simulados (webhook)."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("user_id", "event_id", name="uq_webhook_user_event"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="processed")
    created_transaction_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    received_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditLog(Base):
    """Trazabilidad general del sistema (sin almacenar secretos)."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    entity: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    result: Mapped[str] = mapped_column(String(20), nullable=False, default="ok")
    detail_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
