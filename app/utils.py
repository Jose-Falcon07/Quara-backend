"""Utilidades financieras exactas (Decimal/centavos) y sanitización de trazabilidad."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Optional

TWO_PLACES = Decimal("0.01")
SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "api_key",
    "openrouter_api_key",
    "secret",
    "authorization",
}


def to_decimal(value: Any) -> Decimal:
    """Convierte un valor a Decimal con redondeo monetario ROUND_HALF_UP."""
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Monto inválido: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Monto no finito: {value!r}")
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def decimal_to_cents(value: Any) -> int:
    """Convierte un monto Decimal/numérico a centavos enteros exactos."""
    dec = to_decimal(value)
    return int((dec * 100).to_integral_value(rounding=ROUND_HALF_UP))


def cents_to_decimal(cents: int) -> Decimal:
    """Convierte centavos enteros a Decimal con dos decimales exactos."""
    return (Decimal(int(cents)) / Decimal(100)).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )


def cents_to_str(cents: int) -> str:
    """Formatea centavos como cadena monetaria exacta (ej. '1500.00')."""
    return f"{cents_to_decimal(cents):.2f}"


def cents_to_float(cents: int) -> float:
    """Convierte centavos a float únicamente para visualización JSON/gráficos."""
    return float(cents_to_decimal(cents))


def parse_iso_date(raw: Any) -> date:
    """Valida y convierte una fecha ISO (YYYY-MM-DD) o devuelve ValueError."""
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("La fecha es obligatoria (formato YYYY-MM-DD).")
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError as exc:
        raise ValueError(
            f"Fecha inválida '{raw}'. Debe usar formato YYYY-MM-DD."
        ) from exc


def sanitize_dict(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Elimina o redacta claves sensibles antes de guardar en trazabilidad."""
    if not data:
        return {}
    clean: Dict[str, Any] = {}
    for key, val in data.items():
        if key.lower() in SENSITIVE_KEYS:
            clean[key] = "***REDACTED***"
        elif isinstance(val, dict):
            clean[key] = sanitize_dict(val)
        else:
            clean[key] = val
    return clean


def json_dumps_safe(data: Optional[Dict[str, Any]]) -> str:
    """Serializa diccionarios con Decimal/date de forma segura y sin secretos."""
    def _default(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return f"{obj:.2f}"
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        return str(obj)

    return json.dumps(sanitize_dict(data), default=_default, ensure_ascii=False)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"
