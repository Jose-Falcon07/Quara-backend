"""Asistente de Inteligencia Artificial de Quara conectado mediante OpenRouter API.

Arquitectura anti-alucinación:
1. Todas las cifras, saldos, categorías, variaciones mensuales, deudas y cargos
   se calculan de forma determinística en Python sobre la base de datos.
2. OpenRouter (LLM) recibe ese contexto verificado para interpretar la pregunta,
   clasificar gastos/ingresos, dar recomendaciones de deudas o redactar el análisis.
3. Si faltan datos del periodo consultado, se señala explícitamente.
4. Si la API de OpenRouter falla (red, timeout, 401, 429, 503), el error se
   informa con claridad y el resto de Quara sigue operando sin interrupciones.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import User
from . import finance_service, report_service

MONTH_NAMES_ES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


class OpenRouterError(RuntimeError):
    """Error controlado en comunicación con OpenRouter."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _extract_requested_month(question: str, available_months: List[str], explicit_month: Optional[str]) -> Optional[str]:
    if explicit_month:
        return explicit_month

    q = question.lower()
    iso_match = re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])\b", q)
    if iso_match:
        return f"{iso_match.group(1)}-{iso_match.group(2)}"

    for name, num in MONTH_NAMES_ES.items():
        if re.search(rf"\b{name}\b", q):
            year_match = re.search(r"\b(20\d{2})\b", q)
            year = int(year_match.group(1)) if year_match else (
                int(available_months[-1].split("-")[0]) if available_months else 2026
            )
            return f"{year:04d}-{num:02d}"

    return available_months[-1] if available_months else None


def build_verified_financial_context(
    db: Session, user: User, question: str, explicit_month: Optional[str] = None
) -> Dict[str, Any]:
    """Calcula en la BD los datos exactos y verificables para responder la consulta."""
    evolution = report_service.get_monthly_evolution(db, user.id)
    available_months = [row["month"] for row in evolution]
    requested_month = _extract_requested_month(question, available_months, explicit_month)
    has_data_for_period = requested_month in available_months if requested_month else False

    accounts = finance_service.list_accounts(db, user.id)
    debts_report = finance_service.get_debts_report(db, user.id)
    recurring = finance_service.list_recurring(db, user.id)
    reminders = finance_service.list_reminders(db, user.id)

    statement_current = (
        report_service.get_financial_statement(db, user.id, "monthly", requested_month)
        if has_data_for_period
        else None
    )

    # Mes de mayor gasto entre los periodos cargados
    highest_expense_month = (
        max(evolution, key=lambda r: r["expenses_num"]) if evolution else None
    )

    # Variación de ingresos respecto al mes anterior
    income_mom_comparison = None
    if has_data_for_period and requested_month in available_months:
        idx = available_months.index(requested_month)
        if idx > 0:
            curr = evolution[idx]
            prev = evolution[idx - 1]
            diff = round(curr["income_num"] - prev["income_num"], 2)
            pct = round((diff / prev["income_num"]) * 100, 2) if prev["income_num"] > 0 else 0.0
            income_mom_comparison = {
                "current_month": curr["month"],
                "current_income": curr["income"],
                "previous_month": prev["month"],
                "previous_income": prev["income"],
                "difference_usd": f"{diff:+.2f}",
                "difference_pct": pct,
            }

    return {
        "user_name": user.full_name,
        "currency": user.currency,
        "available_months": available_months,
        "requested_month": requested_month,
        "has_data_for_requested_period": has_data_for_period,
        "accounts": accounts,
        "statement_for_requested_month": statement_current,
        "monthly_evolution": evolution,
        "highest_expense_month": highest_expense_month,
        "income_mom_comparison": income_mom_comparison,
        "debts_report": debts_report,
        "recurring_charges": recurring,
        "upcoming_reminders": reminders["reminders"][:8],
    }


def _call_openrouter(
    messages: List[Dict[str, str]],
    temperature: float = 0.2,
    transport: Optional[httpx.BaseTransport] = None,
) -> Tuple[str, str]:
    """Ejecuta solicitud real a OpenRouter con soporte de modelo principal y respaldo."""
    api_key = settings.openrouter_api_key.strip()
    if not api_key:
        raise OpenRouterError(
            "OPENROUTER_API_KEY no está configurada en el archivo .env del backend."
        )

    models_to_try = [settings.openrouter_model]
    if (
        settings.openrouter_fallback_model
        and settings.openrouter_fallback_model != settings.openrouter_model
    ):
        models_to_try.append(settings.openrouter_fallback_model)

    url = f"{settings.openrouter_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": settings.openrouter_site_url,
        "X-Title": settings.openrouter_app_name,
    }

    last_error: Optional[OpenRouterError] = None
    with httpx.Client(timeout=settings.openrouter_timeout_seconds, transport=transport) as client:
        for model_name in models_to_try:
            body = {
                "model": model_name,
                "messages": messages,
                "temperature": temperature,
            }
            try:
                resp = client.post(url, headers=headers, json=body)
            except httpx.TimeoutException as exc:
                last_error = OpenRouterError("Tiempo de espera agotado al conectar con OpenRouter.")
                continue
            except httpx.HTTPError as exc:
                last_error = OpenRouterError(f"Error de red al conectar con OpenRouter: {exc}")
                continue

            if resp.status_code == 200:
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    last_error = OpenRouterError("OpenRouter devolvió una respuesta sin contenido.")
                    continue
                content = choices[0].get("message", {}).get("content", "").strip()
                model_used = str(data.get("model") or model_name)
                return content, model_used

            if resp.status_code in (429, 500, 502, 503, 504):
                last_error = OpenRouterError(
                    f"OpenRouter devolvió HTTP {resp.status_code} para el modelo '{model_name}'.",
                    status_code=resp.status_code,
                )
                continue

            # Error no recuperable (401/403/400)
            detail = resp.text[:250]
            raise OpenRouterError(
                f"OpenRouter rechazó la solicitud (HTTP {resp.status_code}): {detail}",
                status_code=resp.status_code,
            )

    raise last_error or OpenRouterError("No se pudo obtener respuesta de OpenRouter.")


def ai_status() -> Dict[str, Any]:
    return {
        "provider": settings.llm_provider,
        "base_url": settings.openrouter_base_url,
        "primary_model": settings.openrouter_model,
        "fallback_model": settings.openrouter_fallback_model,
        "api_key_configured": bool(settings.openrouter_api_key.strip()),
    }


def chat_with_assistant(
    db: Session,
    user: User,
    question: str,
    month: Optional[str] = None,
    transport: Optional[httpx.BaseTransport] = None,
) -> Dict[str, Any]:
    ctx = build_verified_financial_context(db, user, question, month)

    system_prompt = (
        "Eres el asistente financiero oficial de Quara (moneda USD). "
        "REGLAS ESTRICTAS:\n"
        "1. Usa ÚNICAMENTE los importes y datos entregados en el JSON de contexto verificado.\n"
        "2. Nunca inventes movimientos, saldos, deudas ni resultados.\n"
        "3. Indica siempre el periodo analizado y la base de datos consultada.\n"
        "4. Si `has_data_for_requested_period` es false, reconoce explícitamente que no existen "
        "datos registrados para ese periodo e indica los meses disponibles.\n"
        "5. Distingue claramente hechos verificados de sugerencias o recomendaciones y no ofrezcas garantías financieras.\n"
        "6. Responde en español claro, conciso y estructurado."
    )

    user_prompt = (
        f"Pregunta del usuario: {question}\n\n"
        f"Contexto financiero verificado desde la base de datos de Quara:\n"
        f"{json.dumps(ctx, ensure_ascii=False)}"
    )

    try:
        answer, model_used = _call_openrouter(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.15,
            transport=transport,
        )
        finance_service.log_audit(
            db,
            user.id,
            "AI_CHAT",
            "ai_assistant",
            model_used,
            "ok",
            {"requested_month": ctx["requested_month"], "has_data": ctx["has_data_for_requested_period"]},
        )
        db.commit()
        return {
            "provider": "openrouter",
            "model_used": model_used,
            "provider_error": False,
            "requested_period": ctx["requested_month"],
            "has_data_for_period": ctx["has_data_for_requested_period"],
            "available_months": ctx["available_months"],
            "answer": answer,
            "verified_data_basis": {
                "statement": ctx["statement_for_requested_month"],
                "highest_expense_month": ctx["highest_expense_month"],
                "income_mom_comparison": ctx["income_mom_comparison"],
                "active_debts_count": ctx["debts_report"]["active_debts"],
                "total_remaining_debt": ctx["debts_report"]["total_remaining_balance"],
            },
        }
    except OpenRouterError as exc:
        finance_service.log_audit(
            db,
            user.id,
            "AI_CHAT_ERROR",
            "ai_assistant",
            settings.openrouter_model,
            "error",
            {"error": str(exc)},
        )
        db.commit()
        return {
            "provider": "openrouter",
            "model_used": settings.openrouter_model,
            "provider_error": True,
            "error_message": str(exc),
            "requested_period": ctx["requested_month"],
            "has_data_for_period": ctx["has_data_for_requested_period"],
            "available_months": ctx["available_months"],
            "answer": (
                "No fue posible conectar con el proveedor de IA (OpenRouter) en este momento. "
                f"Detalle: {exc} Tus módulos financieros siguen completamente operativos."
            ),
            "verified_data_basis": {
                "notice": "Datos de respaldo calculados localmente (no sustituyen la respuesta del LLM).",
                "statement": ctx["statement_for_requested_month"],
                "total_remaining_debt": ctx["debts_report"]["total_remaining_balance"],
            },
        }


def classify_movement(
    db: Session,
    user: User,
    description: str,
    amount: Optional[str] = None,
    transport: Optional[httpx.BaseTransport] = None,
) -> Dict[str, Any]:
    """Clasifica e identifica un gasto o ingreso usando OpenRouter y las categorías reales del usuario."""
    categories = finance_service.list_categories(db, user.id)
    system_prompt = (
        "Eres el clasificador financiero de Quara. Dada la descripción de un movimiento y el catálogo "
        "de categorías del usuario, responde ÚNICAMENTE en JSON válido con las claves: "
        "`tx_type` ('income' o 'expense'), `subtype` ('fijo', 'variable' o 'inversion'), "
        "`category_name` (exacta del catálogo), `confidence` (0 a 1) y `reason` (breve en español)."
    )
    user_prompt = json.dumps(
        {"description": description, "amount_usd": amount, "available_categories": categories},
        ensure_ascii=False,
    )
    try:
        raw_reply, model_used = _call_openrouter(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            transport=transport,
        )
        # Extraer JSON limpio si viene en bloque markdown
        cleaned = re.sub(r"^```(?:json)?|```$", "", raw_reply.strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(cleaned)
        return {
            "provider": "openrouter",
            "model_used": model_used,
            "provider_error": False,
            "classification": parsed,
        }
    except Exception as exc:
        return {
            "provider": "openrouter",
            "model_used": settings.openrouter_model,
            "provider_error": True,
            "error_message": str(exc),
            "classification": None,
        }


def debt_payoff_advice(
    db: Session,
    user: User,
    transport: Optional[httpx.BaseTransport] = None,
) -> Dict[str, Any]:
    """Analiza deudas vs ingresos reales y recomienda estrategias de acuerdo o pago anticipado."""
    debts_report = finance_service.get_debts_report(db, user.id)
    evolution = report_service.get_monthly_evolution(db, user.id)
    recent = evolution[-3:] if len(evolution) >= 3 else evolution
    avg_income = round(sum(r["income_num"] for r in recent) / len(recent), 2) if recent else 0.0
    avg_expenses = round(sum(r["expenses_num"] for r in recent) / len(recent), 2) if recent else 0.0
    avg_debt_pay = round(sum(r["debt_payments_num"] for r in recent) / len(recent), 2) if recent else 0.0
    monthly_surplus = round(avg_income - avg_expenses - avg_debt_pay, 2)

    facts = {
        "currency": "USD",
        "months_analyzed": [r["month"] for r in recent],
        "average_monthly_income": f"{avg_income:.2f}",
        "average_monthly_expenses": f"{avg_expenses:.2f}",
        "average_monthly_debt_payments": f"{avg_debt_pay:.2f}",
        "estimated_monthly_surplus": f"{monthly_surplus:.2f}",
        "debts_report": debts_report,
    }

    system_prompt = (
        "Eres el asesor de deudas de Quara. Con base EXCLUSIVA en los datos reales proporcionados:\n"
        "1. Resume primero los HECHOS verificados (deudas, tasas de interés, cuotas, ingresos y excedente mensual).\n"
        "2. Luego presenta RECOMENDACIONES prácticas y orientativas para negociar acuerdos o cancelar "
        "anticipadamente (comparando método Avalancha por mayor tasa vs. Bola de Nieve por menor saldo).\n"
        "3. Aclara que las sugerencias son orientativas y no constituyen asesoría financiera garantizada."
    )
    try:
        answer, model_used = _call_openrouter(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
            ],
            temperature=0.2,
            transport=transport,
        )
        return {
            "provider": "openrouter",
            "model_used": model_used,
            "provider_error": False,
            "verified_facts": facts,
            "advice": answer,
        }
    except OpenRouterError as exc:
        return {
            "provider": "openrouter",
            "model_used": settings.openrouter_model,
            "provider_error": True,
            "error_message": str(exc),
            "verified_facts": facts,
            "advice": f"No se pudo conectar con OpenRouter: {exc}. Los datos de tus deudas están verificados arriba.",
        }


def analyze_statement(
    db: Session,
    user: User,
    period: str = "monthly",
    reference_month: Optional[str] = None,
    transport: Optional[httpx.BaseTransport] = None,
) -> Dict[str, Any]:
    """Interpreta un estado financiero (mensual, trimestral o semestral) con OpenRouter."""
    statement = report_service.get_financial_statement(db, user.id, period, reference_month)
    system_prompt = (
        "Eres el analista financiero de Quara. Interpreta el siguiente estado financiero verificado en USD. "
        "Incluye: (1) resumen ejecutivo con cifras exactas y periodo, (2) análisis de ingresos fijos/variables/inversiones "
        "y gastos fijos vs variables, (3) salud del flujo neto y tasa de ahorro, y (4) 2 o 3 recomendaciones prácticas "
        "diferenciadas claramente de los hechos. Nunca alteres ni inventes cifras."
    )
    try:
        analysis, model_used = _call_openrouter(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(statement, ensure_ascii=False)},
            ],
            temperature=0.2,
            transport=transport,
        )
        return {
            "provider": "openrouter",
            "model_used": model_used,
            "provider_error": False,
            "statement": statement,
            "analysis": analysis,
        }
    except OpenRouterError as exc:
        return {
            "provider": "openrouter",
            "model_used": settings.openrouter_model,
            "provider_error": True,
            "error_message": str(exc),
            "statement": statement,
            "analysis": f"No se pudo generar la interpretación IA vía OpenRouter: {exc}",
        }
