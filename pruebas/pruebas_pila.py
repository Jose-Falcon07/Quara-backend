"""Pruebas obligatorias del Módulo A: PILA (Stack - LIFO).

Cubre:
- Pruebas unitarias de la clase Pila (PUSH, POP, PEEK, MOSTRAR, pila vacía).
- Prueba 1: Registrar cuatro operaciones financieras -> quedan en la pila en orden.
- Prueba 2: Consultar PEEK -> muestra la última acción en la cima.
- Prueba 3: Ejecutar POP / DESHACER -> retira acción superior y revierte saldos/deudas.
- Prueba 4: Consultar historial -> orden LIFO.
- Prueba 11: Consultar pila vacía -> mensaje de validación.
- Prueba 12: Reiniciar la aplicación -> recupera estado de la pila desde SQLite.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.stack_service import stack_service
from estructuras.pila import Pila, PilaVaciaError


def test_pila_unitaria_lifo_y_vacia():
    pila = Pila()
    assert pila.esta_vacia() is True
    assert pila.tamano() == 0

    with pytest.raises(PilaVaciaError):
        pila.peek()
    with pytest.raises(PilaVaciaError):
        pila.pop()

    pila.push("Op1")
    pila.push("Op2")
    pila.push("Op3")
    assert pila.tamano() == 3
    assert pila.peek() == "Op3"
    assert pila.mostrar() == ["Op3", "Op2", "Op1"]
    assert pila.pop() == "Op3"
    assert pila.peek() == "Op2"


def test_pila_integracion_cuatro_operaciones_peek_pop_lifo_y_reinicio(api_ctx):
    client, headers, _ = api_ctx

    # Prueba 11: Validar pila vacía al inicio
    empty_peek = client.get("/api/v1/stack/peek", headers=headers)
    assert empty_peek.status_code == 400
    assert "vacía" in empty_peek.json()["detail"].lower()

    empty_undo = client.post("/api/v1/stack/undo", headers=headers)
    assert empty_undo.status_code == 400

    # Obtener cuenta principal, categorías y deuda
    accounts_before = client.get("/api/v1/accounts", headers=headers).json()["accounts"]
    main_acc = next(a for a in accounts_before if a["name"] == "Cuenta Corriente Principal")
    initial_bal = Decimal(main_acc["current_balance"])

    cats = client.get("/api/v1/categories", headers=headers).json()["categories"]
    cat_inc = next(c for c in cats if c["name"] == "Freelance")
    cat_exp = next(c for c in cats if c["name"] == "Alimentación")

    debts = client.get("/api/v1/debts", headers=headers).json()["debts"]
    debt = debts[0]
    initial_debt_bal = Decimal(debt["remaining_balance"])

    # Prueba 1: Registrar exactamente las 4 operaciones del ejemplo práctico del PDF
    # 1) Ingreso $1,500
    r1 = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-28",
            "tx_type": "income",
            "subtype": "variable",
            "amount": "1500.00",
            "account_id": main_acc["id"],
            "category_id": cat_inc["id"],
            "description": "Ingreso demo pila",
        },
    )
    assert r1.status_code == 201

    # 2) Gasto $200
    r2 = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "tx_date": "2026-11-28",
            "tx_type": "expense",
            "subtype": "fijo",
            "amount": "200.00",
            "account_id": main_acc["id"],
            "category_id": cat_exp["id"],
            "description": "Gasto demo pila",
        },
    )
    assert r2.status_code == 201
    gasto_id = r2.json()["transaction"]["id"]

    # 3) Pago de deuda $100
    r3 = client.post(
        f"/api/v1/debts/{debt['id']}/payments",
        headers=headers,
        json={
            "account_id": main_acc["id"],
            "amount": "100.00",
            "interest_amount": "0.00",
            "payment_date": "2026-11-28",
            "note": "Pago deuda demo pila",
        },
    )
    assert r3.status_code == 201

    # 4) Modificar gasto de $200 a $250
    r4 = client.put(
        f"/api/v1/transactions/{gasto_id}",
        headers=headers,
        json={"amount": "250.00"},
    )
    assert r4.status_code == 200

    # Saldo esperado tras las 4 acciones: +1500 - 250 - 100 = +1150
    acc_after_4 = client.get(f"/api/v1/accounts/{main_acc['id']}", headers=headers).json()
    assert Decimal(acc_after_4["current_balance"]) == initial_bal + Decimal("1150.00")

    # Prueba 2: Consultar PEEK -> debe ser la modificación ($200 -> $250)
    peek = client.get("/api/v1/stack/peek", headers=headers)
    assert peek.status_code == 200
    assert peek.json()["cima"]["tipo_accion"] == "EDITAR_MOVIMIENTO"

    # Prueba 4: Consultar historial -> orden LIFO exacto
    hist = client.get("/api/v1/stack", headers=headers).json()
    assert hist["tamano"] == 4
    tipos = [item["tipo_accion"] for item in hist["historial_lifo"]]
    assert tipos == [
        "EDITAR_MOVIMIENTO",
        "PAGAR_DEUDA",
        "CREAR_MOVIMIENTO",
        "CREAR_MOVIMIENTO",
    ]

    # Prueba 12: Simular reinicio limpiando la memoria de la pila y rehidratando desde SQLite
    stack_service.clear_memory()
    hist_reloaded = client.get("/api/v1/stack", headers=headers).json()
    assert hist_reloaded["tamano"] == 4
    assert hist_reloaded["historial_lifo"][0]["tipo_accion"] == "EDITAR_MOVIMIENTO"

    # Prueba 3: Ejecutar POP / DESHACER #1 -> revierte modificación $250 -> $200 (+50 al saldo)
    undo1 = client.post("/api/v1/stack/undo", headers=headers)
    assert undo1.status_code == 200
    assert undo1.json()["accion_revertida"]["tipo_accion"] == "EDITAR_MOVIMIENTO"
    acc_after_u1 = client.get(f"/api/v1/accounts/{main_acc['id']}", headers=headers).json()
    assert Decimal(acc_after_u1["current_balance"]) == initial_bal + Decimal("1200.00")

    # Ejecutar POP / DESHACER #2 -> revierte pago de deuda $100 (+100 al saldo y +100 a deuda)
    undo2 = client.post("/api/v1/stack/undo", headers=headers)
    assert undo2.status_code == 200
    assert undo2.json()["accion_revertida"]["tipo_accion"] == "PAGAR_DEUDA"
    acc_after_u2 = client.get(f"/api/v1/accounts/{main_acc['id']}", headers=headers).json()
    assert Decimal(acc_after_u2["current_balance"]) == initial_bal + Decimal("1300.00")
    debt_after_u2 = client.get(f"/api/v1/debts/{debt['id']}", headers=headers).json()["debt"]
    assert Decimal(debt_after_u2["remaining_balance"]) == initial_debt_bal
