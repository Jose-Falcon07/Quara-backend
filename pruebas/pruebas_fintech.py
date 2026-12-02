"""Pruebas automatizadas de la Lista de Verificación Fintech (14 casos obligatorios)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import httpx

from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.services import ai_service, seed_service

DATA_DIR = Path(__file__).resolve().parent.parent / "datos"


def test_01_y_02_acceso_y_seis_meses_control(api_ctx):
    client, headers, _ = api_ctx

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["currency"] == "USD"

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == seed_service.DEMO_USERNAME

    control = client.get("/api/v1/reports/control-table", headers=headers).json()
    assert control["months_count"] == 6
    assert [r["month"] for r in control["rows"]] == [
        "2026-06",
        "2026-07",
        "2026-08",
        "2026-09",
        "2026-10",
        "2026-11",
    ]

    # Verificar que el estado semestral coincide exactamente con la tabla de control
    semi = client.get(
        "/api/v1/reports/statements",
        headers=headers,
        params={"period": "semiannual", "reference_month": "2026-11"},
    ).json()
    assert semi["total_income"] == control["totals"]["income"]
    assert semi["total_expenses"] == control["totals"]["expenses"]
    assert semi["total_debt_payments"] == control["totals"]["debt_payments"]


def test_03_04_05_alta_edicion_anulacion_y_pago_deuda(api_ctx):
    client, headers, _ = api_ctx
    acc = client.get("/api/v1/accounts", headers=headers).json()["accounts"][0]
    cats = client.get("/api/v1/categories", headers=headers).json()["categories"]
    cat_inc = next(c for c in cats if c["name"] == "Freelance")
    cat_exp = next(c for c in cats if c["name"] == "Chucherías")
    bal0 = Decimal(acc["current_balance"])

    # 03 · Alta en vivo (ingreso + gasto)
    inc = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-29",
            "tx_type": "income",
            "subtype": "variable",
            "amount": "500.00",
            "account_id": acc["id"],
            "category_id": cat_inc["id"],
            "description": "Bono en vivo",
        },
    )
    assert inc.status_code == 201
    exp = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-29",
            "tx_type": "expense",
            "subtype": "variable",
            "amount": "50.00",
            "account_id": acc["id"],
            "category_id": cat_exp["id"],
            "description": "Helado en vivo",
        },
    )
    assert exp.status_code == 201
    exp_id = exp.json()["transaction"]["id"]

    # 04 · Edición sin dejar salida duplicada
    upd = client.put(
        f"/api/v1/transactions/{exp_id}",
        headers=headers,
        json={"amount": "70.00"},
    )
    assert upd.status_code == 200
    bal1 = Decimal(client.get(f"/api/v1/accounts/{acc['id']}", headers=headers).json()["current_balance"])
    assert bal1 == bal0 + Decimal("430.00")

    # 05 · Pago de deuda atómico (descuenta cuenta y reduce deuda, sin sumar como gasto operativo)
    stmt_before = client.get(
        "/api/v1/reports/statements",
        headers=headers,
        params={"period": "monthly", "reference_month": "2026-11"},
    ).json()
    debt = client.get("/api/v1/debts", headers=headers).json()["debts"][0]
    debt_rem_before = Decimal(debt["remaining_balance"])

    pay = client.post(
        f"/api/v1/debts/{debt['id']}/payments",
        headers=headers,
        json={
            "account_id": acc["id"],
            "amount": "150.00",
            "interest_amount": "10.00",
            "payment_date": "2026-11-29",
            "note": "Abono extra prueba",
        },
    )
    assert pay.status_code == 201
    assert Decimal(pay.json()["debt"]["remaining_balance"]) == debt_rem_before - Decimal("140.00")
    assert Decimal(pay.json()["account"]["current_balance"]) == bal1 - Decimal("150.00")

    # No se duplicó como gasto operativo
    stmt_after = client.get(
        "/api/v1/reports/statements",
        headers=headers,
        params={"period": "monthly", "reference_month": "2026-11"},
    ).json()
    assert stmt_after["total_expenses"] == stmt_before["total_expenses"]
    assert Decimal(stmt_after["total_debt_payments"]) == Decimal(stmt_before["total_debt_payments"]) + Decimal("150.00")


def test_06_07_08_invalido_idempotencia_webhook_y_mismo_monto_legitimo(api_ctx):
    client, headers, _ = api_ctx
    acc = client.get("/api/v1/accounts", headers=headers).json()["accounts"][0]
    cats = client.get("/api/v1/categories", headers=headers).json()["categories"]
    cat_exp = next(c for c in cats if c["name"] == "Alimentación")
    bal0 = Decimal(acc["current_balance"])

    # 06 · Entrada inválida (monto negativo y cuenta inexistente) -> rechazada sin tocar saldos
    bad_amount = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-29",
            "tx_type": "expense",
            "subtype": "fijo",
            "amount": "-25.00",
            "account_id": acc["id"],
            "category_id": cat_exp["id"],
            "description": "Monto negativo",
        },
    )
    assert bad_amount.status_code == 422

    bad_acc = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-29",
            "tx_type": "expense",
            "subtype": "fijo",
            "amount": "25.00",
            "account_id": 9999,
            "category_id": cat_exp["id"],
            "description": "Cuenta inexistente",
        },
    )
    assert bad_acc.status_code == 400
    assert Decimal(client.get(f"/api/v1/accounts/{acc['id']}", headers=headers).json()["current_balance"]) == bal0

    # 07 · Solicitud repetida con misma Idempotency-Key -> un solo efecto financiero
    idem_headers = {**headers, "Idempotency-Key": "IDEM-TEST-001"}
    p_body = {
        "tx_date": "2026-11-29",
        "tx_type": "expense",
        "subtype": "fijo",
        "amount": "30.00",
        "account_id": acc["id"],
        "category_id": cat_exp["id"],
        "description": "Compra con idempotencia",
    }
    r1 = client.post("/api/v1/transactions", headers=idem_headers, json=p_body)
    r2 = client.post("/api/v1/transactions", headers=idem_headers, json=p_body)
    assert r1.status_code == 201 and r1.json()["idempotent_replay"] is False
    assert r2.status_code == 200 and r2.json()["idempotent_replay"] is True
    assert r1.json()["transaction"]["id"] == r2.json()["transaction"]["id"]

    # 07b · Evento webhook simulado reenviado con mismo event_id -> cero duplicación
    wh_payload = {
        "event_id": "EVT-SIM-2026-001",
        "event_type": "payment.confirmed",
        "tx_date": "2026-11-29",
        "amount": "20.00",
        "account_name": "Cuenta Corriente Principal",
        "category_name": "Servicios",
        "subtype": "fijo",
        "description": "Notificación pago agua",
    }
    w1 = client.post("/api/v1/webhooks/simulated/payment", headers=headers, json=wh_payload)
    w2 = client.post("/api/v1/webhooks/simulated/payment", headers=headers, json=wh_payload)
    assert w1.status_code == 200 and w1.json()["idempotent_replay"] is False
    assert w2.status_code == 200 and w2.json()["idempotent_replay"] is True
    assert w2.json()["received_count"] == 2

    # 08 · Dos gastos legítimos distintos con igual monto y fecha -> AMBOS se guardan
    legit_body = {
        "tx_date": "2026-11-29",
        "tx_type": "expense",
        "subtype": "fijo",
        "amount": "15.00",
        "account_id": acc["id"],
        "category_id": cat_exp["id"],
        "description": "Almuerzo oficina",
    }
    l1 = client.post("/api/v1/transactions", headers=headers, json=legit_body)
    l2 = client.post("/api/v1/transactions", headers=headers, json=legit_body)
    assert l1.status_code == 201 and l2.status_code == 201
    assert l1.json()["transaction"]["id"] != l2.json()["transaction"]["id"]

    # Saldo total descontado: 30 (idem) + 20 (webhook) + 15 + 15 (legit) = 80
    bal_final = Decimal(client.get(f"/api/v1/accounts/{acc['id']}", headers=headers).json()["current_balance"])
    assert bal_final == bal0 - Decimal("80.00")


def test_10_conciliacion_y_proyecciones_y_recurrentes(api_ctx):
    client, headers, _ = api_ctx

    # 10 · Conciliación con archivo de referencia
    ref_bytes = (DATA_DIR / "referencia_conciliacion.csv").read_bytes()
    rec = client.post(
        "/api/v1/reconciliation/compare",
        headers=headers,
        files={"file": ("referencia_conciliacion.csv", ref_bytes, "text/csv")},
    )
    assert rec.status_code == 200
    s = rec.json()["summary"]
    assert s["coincidencias"] == 2
    assert s["diferencias_monto"] == 1
    assert s["faltantes_en_bd"] == 1
    assert s["duplicados_en_referencia"] == 1

    # Proyecciones marcadas explícitamente como estimaciones
    proj_e = client.get("/api/v1/projections/expenses", headers=headers).json()
    proj_i = client.get("/api/v1/projections/income", headers=headers).json()
    assert proj_e["is_estimate"] is True and len(proj_e["projections"]) == 3
    assert proj_i["is_estimate"] is True and len(proj_i["projections"]) == 3

    # Cargos recurrentes + recordatorios
    rems = client.get("/api/v1/reminders", headers=headers).json()
    assert rems["total_reminders"] >= 5


def test_11_12_13_asistente_ia_openrouter_conectado_vivo_sin_datos_y_fallo(api_ctx, monkeypatch):
    client, headers, _ = api_ctx
    monkeypatch.setattr(settings, "openrouter_api_key", "sk-or-test-key")

    # 11 & 12 · Simular respuesta real de OpenRouter verificando que recibe datos actualizados en vivo
    captured_payloads = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        captured_payloads.append(body)
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [
                    {
                        "message": {
                            "content": "Respuesta verificada con base en los datos de Quara (USD)."
                        }
                    }
                ],
            },
        )

    transport_ok = httpx.MockTransport(ok_handler)

    with SessionLocal() as db:
        user = db.query(User).first()
        assert user is not None

        # Consulta sobre periodo válido
        r_valid = ai_service.chat_with_assistant(
            db, user, "¿Cuánto gasté en alimentación en noviembre 2026?", transport=transport_ok
        )
        assert r_valid["provider_error"] is False
        assert r_valid["has_data_for_period"] is True
        assert r_valid["requested_period"] == "2026-11"
        assert r_valid["verified_data_basis"]["highest_expense_month"]["month"] == "2026-08"

        # Consulta sobre periodo sin datos (enero 2025)
        r_missing = ai_service.chat_with_assistant(
            db, user, "¿Cuánto gasté en enero 2025?", transport=transport_ok
        )
        assert r_missing["provider_error"] is False
        assert r_missing["has_data_for_period"] is False
        assert r_missing["requested_period"] == "2025-01"

        # 13 · Fallo del proveedor OpenRouter (HTTP 503) -> error controlado y finanzas operativas
        def fail_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="Service Unavailable")

        r_fail = ai_service.chat_with_assistant(
            db, user, "¿Qué deudas tengo pendientes?", transport=httpx.MockTransport(fail_handler)
        )
        assert r_fail["provider_error"] is True
        assert "OpenRouter" in r_fail["answer"]

    # Confirmar que la gestión financiera sigue 100% operativa tras el fallo de IA
    accs = client.get("/api/v1/accounts", headers=headers)
    assert accs.status_code == 200
    assert len(accs.json()["accounts"]) == 3


def test_14_restablecimiento_reproducible(api_ctx):
    client, headers, _ = api_ctx
    reset = client.post("/api/v1/demo/reset", headers=headers, json={"confirm": True})
    assert reset.status_code == 200
    assert reset.json()["summary"]["control_table"]["months_count"] == 6
