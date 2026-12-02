# Reglas Financieras, Matriz de Pruebas (26 Casos) y Declaración de IA

## 1. Reglas de Integridad Financiera
1. **Aritmética monetaria:** Todo monto se almacena en centavos enteros (`BigInteger`) y se valida/formatea con `Decimal` y redondeo `ROUND_HALF_UP` (USD).
2. **Cálculo de saldos:** `Saldo = Saldo Inicial + Ingresos + Transferencias Entrantes - Gastos - Abonos de Deuda - Transferencias Salientes` (excluyendo anulados).
3. **Prevención de doble conteo:**
   - Un cargo recurrente `pendiente` no descuenta saldo ni suma al gasto hasta pulsar *Registrar Pago*.
   - Un abono a deuda (`debt_payment`) reduce la cuenta y reduce el capital pendiente de la deuda en una sola transacción atómica, y se reporta separado de los gastos operativos.
   - Las transferencias entre cuentas generan `transfer_out` + `transfer_in` atómicamente sin alterar el estado de resultados.
4. **Idempotencia vs. gastos iguales legítimos:** Un reenvío con la misma `Idempotency-Key`, `external_id` o `event_id` no genera un segundo efecto financiero; dos gastos distintos sin clave repetida con igual monto y fecha sí se conservan ambos.
5. **Proyecciones:** Calculadas por fórmulas determinísticas y etiquetadas siempre como *Proyección estimada (no confirmada)*.

## 2. Matriz de Pruebas Automatizadas (`pytest -v`)

### A. 12 Pruebas Obligatorias — Estructura de Datos I
| # | Caso | Archivo de prueba | Resultado esperado |
|---|---|---|---|
| 1 | Registrar 4 operaciones financieras | `pruebas/pruebas_pila.py` | Quedan las 4 en `Pila` en orden LIFO |
| 2 | Consultar `PEEK` | `pruebas/pruebas_pila.py` | Muestra acción en la cima sin retirarla |
| 3 | Ejecutar `POP` / `DESHACER` | `pruebas/pruebas_pila.py` | Retira cima y revierte saldos y deudas en BD |
| 4 | Consultar historial `MOSTRAR` | `pruebas/pruebas_pila.py` | Orden LIFO exacto |
| 5 | Importar 5 movimientos CSV | `pruebas/pruebas_cola.py` | 5 nodos ingresan por `ENQUEUE` |
| 6 | Consultar `FRONT` | `pruebas/pruebas_cola.py` | Muestra `MOV-001` sin retirarlo |
| 7 | Ejecutar `DEQUEUE` paso a paso | `pruebas/pruebas_cola.py` | Procesa `MOV-001` y deja 4 pendientes |
| 8 | Procesar todos los movimientos | `pruebas/pruebas_cola.py` | Respeta orden FIFO (`MOV-002`..`MOV-005`) |
| 9 | Importar duplicado | `pruebas/pruebas_cola.py` | Rechaza sin duplicar efecto financiero |
| 10 | Procesar registro inválido | `pruebas/pruebas_cola.py` | Rechaza sin modificar saldos |
| 11 | Consultar estructura vacía | `pruebas_pila.py` / `pruebas_cola.py` | Devuelve validación HTTP 400 clara |
| 12 | Reiniciar aplicación | `pruebas_pila.py` / `pruebas_cola.py` | Hidrata Pila y Cola pendientes desde BD |

### B. 14 Pruebas Obligatorias — Fintech con IA (`pruebas/pruebas_fintech.py`)
Cubren los 14 puntos de la lista de verificación: (01) inicio y acceso, (02) 6 meses vs. tabla de control, (03) alta en vivo, (04) edición/anulación, (05) pago atómico de deuda, (06) entrada inválida, (07) idempotencia y webhook repetido, (08) igual monto legítimo, (09) persistencia tras reinicio, (10) conciliación, (11) asistente OpenRouter conectado, (12) actualización en vivo y falta de datos, (13) fallo controlado de proveedor IA manteniendo finanzas activas y (14) restablecimiento reproducible sin secretos publicados.

## 3. Matriz de Contenidos de la Asignatura Fintech
| Tema | Dónde se aplicó en Quara | Evidencia |
|---|---|---|
| Python modular | `Quara-backend/app/`, `estructuras/`, `quara-frontend/dashboard/` | Código fuente y pruebas `pytest` |
| Calidad y análisis de datos | Importación CSV/JSON, detección de duplicados/inválidos, conciliación, reportes | `queue_service.py`, `reconciliation_service.py`, `report_service.py` |
| APIs y validación | FastAPI REST + Pydantic v2 + Swagger `/docs` | `app/schemas.py`, `app/routers/*` |
| Modelo relacional | 11 tablas con FKs, `CHECK` y `UNIQUE` (SQLite/PostgreSQL) | `app/models.py` |
| Consistencia e idempotencia | `Decimal`/centavos, transacciones ACID, `Idempotency-Key`, webhook simulado | `finance_service.py`, `reconciliation_service.py` |
| Inteligencia Artificial | OpenRouter API + cálculos SQL verificados (diferenciando reglas, LLM y ML) | `ai_service.py`, `docs/CONTROL_MENSUAL.md` |

## 4. Declaración de Uso de Inteligencia Artificial (Plantilla para el Informe)
- **Herramientas utilizadas:** Asistente de desarrollo con IA (Antigravity / modelos LLM) y OpenRouter API en tiempo de ejecución.
- **Tareas apoyadas por IA:** Diseño de arquitectura por capas, generación inicial de endpoints FastAPI/vistas Django, redacción de pruebas `pytest` y documentación base.
- **Verificaciones y correcciones realizadas por el equipo:** Revisión línea por línea de `Pila`, `Nodo` y `Cola`, ajuste de saldos iniciales de cuentas para evitar saldos negativos en `Billetera Digital`, ejecución completa de las 26 pruebas automatizadas y verificación manual de la tabla de control mensual en USD.
- **Limitaciones conocidas:** Las proyecciones futuras son determinísticas (no modelo ML entrenado); no incluye conexión bancaria real ni pasarela comercial; el webhook es una simulación explícita para pruebas de idempotencia.
