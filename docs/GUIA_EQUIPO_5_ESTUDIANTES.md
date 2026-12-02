# Guía del Equipo (5 Estudiantes) y Guion de Sustentación

> **Regla de oro de ambas materias:** Aunque cada integrante lidera su área y rama Git, **los 5 deben poder explicar** la clase `Pila`, las clases `Nodo` y `Cola`, el recorrido completo `Django -> FastAPI -> BD -> OpenRouter` y las reglas de integridad financiera.

## 1. Reparto de Responsabilidades y Estudio por Integrante

| Integrante | Rama Git | Área Principal | Archivos clave a dominar |
|---|---|---|---|
| **Estudiante 1** | `feat/e1-django-ui` | Frontend Django 5 y UX Fintech | `quara-frontend/dashboard/views.py`, `api_client.py`, `templates/dashboard/*.html` |
| **Estudiante 2** | `feat/e2-core-db` | Core Financiero, BD, Seguridad y Seed 6 meses | `app/models.py`, `database.py`, `security.py`, `finance_service.py`, `seed_service.py`, `report_service.py` |
| **Estudiante 3** | `feat/e3-pila-lifo` | Estructura `Pila` (LIFO) y Motor de Reversión | `estructuras/pila.py`, `stack_service.py`, `routers/stack.py`, `pruebas/pruebas_pila.py`, `stack.html` |
| **Estudiante 4** | `feat/e4-cola-fifo` | Estructura `Cola` Enlazada (FIFO), Conciliación y Webhook | `estructuras/nodo.py`, `estructuras/cola.py`, `queue_service.py`, `reconciliation_service.py`, `pruebas/pruebas_cola.py` |
| **Estudiante 5** | `feat/e5-ia-openrouter-qa` | Asistente IA OpenRouter, QA (26 pruebas) y Despliegue | `ai_service.py`, `routers/ai.py`, `pruebas/pruebas_fintech.py`, `docs/*`, `render.yaml`, `vercel.json` |

## 2. Guion de Sustentación (30 Minutos + Demo en Vivo)
1. **Min 0–4 (E1):** Problema, usuario ficticio (`camila.demo`), alcance MVP de **Quara** y recorrido de pantallas en Django.
2. **Min 4–10 (E2):** Arquitectura desacoplada (Django + FastAPI), modelo relacional SQLite/PostgreSQL, seguridad JWT, `Decimal` en USD y tabla de control de 6 meses.
3. **Min 10–16 (E3 — Demo en vivo PILA):** Registrar 4 acciones (ingreso \$1,500, gasto \$200, pago deuda \$100, editar gasto a \$250) → abrir `/pila/` → mostrar orden LIFO → pulsar `PEEK` → pulsar `DESHACER (POP)` y comprobar actualización real de saldos y deuda.
4. **Min 16–22 (E4 — Demo en vivo COLA + Conciliación + Webhook):** Importar `datos/movimientos_lote_demo.csv` (`ENQUEUE`) → mostrar cola → `FRONT` → `DEQUEUE` 1 a 1 y lote FIFO → importar `datos/casos_prueba_reglas.csv` y mostrar rechazados sin alterar saldos → ejecutar conciliación con `datos/referencia_conciliacion.csv` → enviar y reenviar webhook simulado probando idempotencia.
5. **Min 22–27 (E5 — Demo en vivo IA OpenRouter + Pruebas):** Ejecutar preguntas de control en `/asistente/`, clasificar un gasto, pedir estrategia de pago anticipado de deudas, registrar un movimiento en vivo y volver a preguntar, preguntar por enero 2025 (sin datos) y mostrar `pytest -v`.
6. **Min 27–30 (Todos):** Decisiones técnicas, declaración de uso de IA, limitaciones honestas y aprendizajes.
