"""Esquemas Pydantic v2 con validaciones estrictas de negocio para Quara."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=60)
    password: str = Field(..., min_length=4, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    financial_context: Optional[str] = Field(None, max_length=1000)


class DemoResetRequest(BaseModel):
    confirm: bool = Field(..., description="Debe ser true para confirmar el restablecimiento.")


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    account_type: Literal["corriente", "ahorro", "efectivo", "inversion", "tarjeta"] = "corriente"
    initial_balance: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class TransferCreate(BaseModel):
    from_account_id: int = Field(..., gt=0)
    to_account_id: int = Field(..., gt=0)
    amount: Decimal = Field(..., gt=Decimal("0.00"))
    tx_date: date
    description: str = Field(default="Transferencia entre cuentas", min_length=2, max_length=255)


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    tx_type: Literal["income", "expense"]
    subtype: Literal["fijo", "variable", "inversion"] = "variable"


class TransactionCreate(BaseModel):
    tx_date: date
    tx_type: Literal["income", "expense"]
    subtype: Literal["fijo", "variable", "inversion"]
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    account_id: int = Field(..., gt=0)
    category_id: int = Field(..., gt=0)
    description: str = Field(..., min_length=2, max_length=255)
    external_id: Optional[str] = Field(None, max_length=120)

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("La descripción no puede estar vacía.")
        return clean


class TransactionUpdate(BaseModel):
    tx_date: Optional[date] = None
    tx_type: Optional[Literal["income", "expense"]] = None
    subtype: Optional[Literal["fijo", "variable", "inversion"]] = None
    amount: Optional[Decimal] = Field(None, gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    account_id: Optional[int] = Field(None, gt=0)
    category_id: Optional[int] = Field(None, gt=0)
    description: Optional[str] = Field(None, min_length=2, max_length=255)


class RecurringCreate(BaseModel):
    concept: str = Field(..., min_length=2, max_length=120)
    expected_amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    subtype: Literal["fijo", "variable"] = "fijo"
    frequency: Literal["mensual"] = "mensual"
    due_day: int = Field(..., ge=1, le=31)
    next_due_date: date
    account_id: int = Field(..., gt=0)
    category_id: int = Field(..., gt=0)


class RecurringUpdate(BaseModel):
    concept: Optional[str] = Field(None, min_length=2, max_length=120)
    expected_amount: Optional[Decimal] = Field(None, gt=Decimal("0.00"))
    subtype: Optional[Literal["fijo", "variable"]] = None
    due_day: Optional[int] = Field(None, ge=1, le=31)
    next_due_date: Optional[date] = None
    status: Optional[Literal["pendiente", "pagado"]] = None


class RecurringPayRequest(BaseModel):
    payment_date: Optional[date] = None
    amount: Optional[Decimal] = Field(None, gt=Decimal("0.00"))
    account_id: Optional[int] = Field(None, gt=0)


class DebtCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    creditor: str = Field(default="", max_length=120)
    initial_balance: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    remaining_balance: Optional[Decimal] = Field(None, ge=Decimal("0.00"), max_digits=12, decimal_places=2)
    monthly_payment: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    interest_rate: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"), le=Decimal("100.00"))
    start_date: date
    due_date: date
    due_day: int = Field(default=15, ge=1, le=31)


class DebtUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    creditor: Optional[str] = Field(None, max_length=120)
    monthly_payment: Optional[Decimal] = Field(None, gt=Decimal("0.00"))
    interest_rate: Optional[Decimal] = Field(None, ge=Decimal("0.00"), le=Decimal("100.00"))
    due_date: Optional[date] = None
    due_day: Optional[int] = Field(None, ge=1, le=31)


class DebtPaymentCreate(BaseModel):
    account_id: int = Field(..., gt=0)
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    interest_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"), max_digits=12, decimal_places=2)
    payment_date: date
    note: str = Field(default="Abono a deuda", max_length=255)


class SimulatedWebhookRequest(BaseModel):
    event_id: str = Field(..., min_length=3, max_length=120)
    event_type: Literal["payment.confirmed", "income.received", "debt.payment_confirmed"] = "payment.confirmed"
    tx_date: date
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    account_name: str = Field(default="Cuenta Corriente Principal", min_length=2, max_length=80)
    category_name: str = Field(default="Servicios", min_length=2, max_length=80)
    subtype: Literal["fijo", "variable", "inversion"] = "fijo"
    description: str = Field(..., min_length=2, max_length=255)
    debt_name: Optional[str] = None
    simulated: bool = True


class AIChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    month: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}$")


class AIClassifyRequest(BaseModel):
    description: str = Field(..., min_length=2, max_length=300)
    amount: Optional[Decimal] = Field(None, gt=Decimal("0.00"))


class AIStatementRequest(BaseModel):
    period: Literal["monthly", "quarterly", "semiannual"] = "monthly"
    reference_month: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}$")


class QueueImportJsonRequest(BaseModel):
    records: List[Dict[str, Any]]
