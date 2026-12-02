"""Pruebas obligatorias del Módulo B: COLA ENLAZADA (Queue - FIFO).

Cubre:
- Pruebas unitarias de Nodo y Cola (ENQUEUE, DEQUEUE, FRONT, MOSTRAR, CANTIDAD, cola vacía).
- Prueba 5: Importar cinco movimientos -> ingresan a la cola.
- Prueba 6: Consultar FRONT -> primer movimiento pendiente.
- Prueba 7: Ejecutar DEQUEUE -> procesa el primer movimiento.
- Prueba 8: Procesar todos los movimientos -> respeta estricto orden FIFO.
- Prueba 9: Importar registro duplicado -> se identifica y no duplica efecto financiero.
- Prueba 10: Procesar registro inválido -> se rechaza sin modificar saldos.
- Prueba 11: Consultar cola vacía -> mensaje de validación.
- Prueba 12: Reiniciar la aplicación -> recupera pendientes en la cola desde SQLite.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.services.queue_service import queue_service
from estructuras.cola import Cola, ColaVaciaError
from estructuras.nodo import Nodo

DATA_DIR = Path(__file__).resolve().parent.parent / "datos"


def test_nodo_y_cola_enlazada_unitaria_fifo():
    n1 = Nodo("MOV-001")
    assert n1.dato == "MOV-001"
    assert n1.siguiente is None

    cola = Cola()
    assert cola.esta_vacia() is True
    assert cola.cantidad() == 0
    with pytest.raises(ColaVaciaError):
        cola.front()
    with pytest.raises(ColaVaciaError):
        cola.dequeue()

    for code in ("MOV-001", "MOV-002", "MOV-003", "MOV-004", "MOV-005"):
        cola.enqueue(code)

    assert cola.cantidad() == 5
    assert cola.front() == "MOV-001"
    assert cola.mostrar() == ["MOV-001", "MOV-002", "MOV-003", "MOV-004", "MOV-005"]
    assert cola.dequeue() == "MOV-001"
    assert cola.front() == "MOV-002"
    assert cola.cantidad() == 4


def test_cola_importar_cinco_front_dequeue_fifo_y_reinicio(api_ctx):
    client, headers, _ = api_ctx

    # Prueba 11: Cola vacía
    empty_front = client.get("/api/v1/queue/front", headers=headers)
    assert empty_front.status_code == 400
    assert "vacía" in empty_front.json()["detail"].lower()

    # Prueba 5: Importar CSV con 5 movimientos (MOV-001..MOV-005)
    csv_bytes = (DATA_DIR / "movimientos_lote_demo.csv").read_bytes()
    imp = client.post(
        "/api/v1/queue/import",
        headers=headers,
        files={"file": ("movimientos_lote_demo.csv", csv_bytes, "text/csv")},
    )
    assert imp.status_code == 201
    assert imp.json()["enqueued_count"] == 5

    # Prueba 6: Consultar FRONT -> debe ser MOV-001
    front = client.get("/api/v1/queue/front", headers=headers)
    assert front.status_code == 200
    assert front.json()["siguiente_pendiente"]["external_id"] == "MOV-001"

    # Prueba 7: Ejecutar DEQUEUE (procesar 1 solo) -> procesa MOV-001 y ahora FRONT es MOV-002
    first = client.post("/api/v1/queue/process-next", headers=headers)
    assert first.status_code == 200
    assert first.json()["status"] == "procesado"
    assert first.json()["external_id"] == "MOV-001"
    assert first.json()["remaining_in_queue"] == 4

    # Prueba 12: Simular reinicio limpiando cola en memoria -> debe recuperar los 4 pendientes en orden FIFO
    queue_service.clear_memory()
    q_after_restart = client.get("/api/v1/queue", headers=headers).json()
    assert q_after_restart["cantidad"] == 4
    assert [i["external_id"] for i in q_after_restart["pendientes"]] == [
        "MOV-002",
        "MOV-003",
        "MOV-004",
        "MOV-005",
    ]

    # Prueba 8: Procesar todos los restantes respetando orden FIFO
    rest = client.post("/api/v1/queue/process-all", headers=headers)
    assert rest.status_code == 200
    body = rest.json()
    assert body["processed_count"] == 4
    assert body["rejected_count"] == 0
    assert [r["external_id"] for r in body["results"]] == [
        "MOV-002",
        "MOV-003",
        "MOV-004",
        "MOV-005",
    ]


def test_cola_duplicados_e_invalidos_no_alteran_saldos(api_ctx):
    client, headers, _ = api_ctx

    accounts_before = client.get("/api/v1/accounts", headers=headers).json()["accounts"]
    bal_before = {a["name"]: Decimal(a["current_balance"]) for a in accounts_before}

    # Pruebas 9 y 10: importar archivo de casos de prueba (duplicado + monto negativo + fecha inválida + cuenta inexistente + 1 válido)
    edge_csv = (DATA_DIR / "casos_prueba_reglas.csv").read_bytes()
    imp = client.post(
        "/api/v1/queue/import",
        headers=headers,
        files={"file": ("casos_prueba_reglas.csv", edge_csv, "text/csv")},
    )
    assert imp.status_code == 201
    assert imp.json()["enqueued_count"] == 5

    res = client.post("/api/v1/queue/process-all", headers=headers).json()
    assert res["processed_count"] == 1
    assert res["rejected_count"] == 4

    summary = client.get("/api/v1/queue/results", headers=headers).json()
    reasons = {r["external_id"]: r["rejection_reason"] for r in summary["rechazados"]}
    assert "duplicado" in reasons["SEED-2026-11-EXP-VIV"].lower()
    assert "monto" in reasons["ERR-MONTO-001"].lower()
    assert "fecha" in reasons["ERR-FECHA-002"].lower()
    assert "cuenta" in reasons["ERR-CUENTA-003"].lower()

    # Solo el movimiento válido EDGE-VALIDO-004 ($18.50 en Billetera Digital) debió descontarse
    accounts_after = client.get("/api/v1/accounts", headers=headers).json()["accounts"]
    bal_after = {a["name"]: Decimal(a["current_balance"]) for a in accounts_after}
    assert bal_after["Cuenta Corriente Principal"] == bal_before["Cuenta Corriente Principal"]
    assert bal_after["Billetera Digital"] == bal_before["Billetera Digital"] - Decimal("18.50")
