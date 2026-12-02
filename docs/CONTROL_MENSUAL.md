# Tabla de Control Mensual — Escenario Demo 6 Meses (USD)

- **Usuario ficticio:** Camila Herrera (`camila.demo` / `Quara2026!`)
- **Periodo cargado:** **Junio 2026 a Noviembre 2026** (6 meses calendario consecutivos)
- **Moneda:** USD (redondeo `ROUND_HALF_UP` a 2 decimales mediante centavos enteros)

## 1. Resumen de Control por Mes (Referencia para Dashboard e IA)

| Mes | Ingresos (USD) | Gastos Operativos (USD) | Resultado Operativo (USD) | Abonos a Deuda (USD) | Flujo Neto de Caja (USD) |
|---|---:|---:|---:|---:|---:|
| **2026-06** | 2,290.00 | 1,478.00 | 812.00 | 300.00 | 512.00 |
| **2026-07** | 2,145.00 | 1,573.00 | 572.00 | 300.00 | 272.00 |
| **2026-08** *(Mayor gasto)* | 2,555.00 | **1,766.00** | 789.00 | 300.00 | 489.00 |
| **2026-09** | 2,210.00 | 1,440.00 | 770.00 | 300.00 | 470.00 |
| **2026-10** | 2,385.00 | 1,610.00 | 775.00 | 300.00 | 475.00 |
| **2026-11** | 2,525.00 | 1,541.00 | 984.00 | 300.00 | 684.00 |
| **TOTAL 6 MESES** | **14,110.00** | **9,408.00** | **4,702.00** | **1,800.00** | **2,902.00** |

## 2. Conciliación de Cuentas y Saldos (Post-Seed)

| Cuenta | Saldo Inicial (USD) | Saldo Final Verificado (USD) |
|---|---:|---:|
| Cuenta Corriente Principal | 2,000.00 | 4,572.00 |
| Cuenta de Ahorros | 1,500.00 | 2,140.00 |
| Billetera Digital | 500.00 | 190.00 |
| **TOTAL CONSOLIDADO** | **4,000.00** | **6,902.00** (`4,000.00 + 2,902.00`) |

## 3. Saldos de Deudas Activas (Post-Seed)

| Deuda | Saldo Inicial | Tasa Anual | Cuota Mensual | Capital Pagado (6m) | Interés Pagado (6m) | Saldo Pendiente |
|---|---:|---:|---:|---:|---:|---:|
| Préstamo Personal Banco Norte | 3,000.00 | 10.50% | 180.00 | 960.00 | 120.00 | **2,040.00** |
| Tarjeta Quara Visa | 1,200.00 | 18.00% | 120.00 | 630.00 | 90.00 | **570.00** |
| **TOTAL DEUDAS** | **4,200.00** | — | **300.00** | **1,590.00** | **210.00** | **2,610.00** |

## 4. Respuestas Esperadas para las 6 Consultas de Control del Asistente IA
1. **¿Cuánto gasté en alimentación en noviembre 2026?** → **USD 345.00** (periodo `2026-11`).
2. **¿En qué mes gasté más y cuánto?** → **Agosto 2026 (`2026-08`)** con **USD 1,766.00** en gastos operativos.
3. **¿Cómo cambiaron mis ingresos en noviembre 2026 respecto al mes anterior?** → Octubre `2026-10`: **USD 2,385.00** vs. Noviembre `2026-11`: **USD 2,525.00** (aumento de **+USD 140.00**, `+5.87%`).
4. **¿Qué deudas tengo pendientes?** → Préstamo Personal Banco Norte (**USD 2,040.00**, cuota USD 180.00, día 15, vence `2027-11-15`) y Tarjeta Quara Visa (**USD 570.00**, cuota USD 120.00, día 20, vence `2027-06-20`). Total pendiente: **USD 2,610.00**.
5. **¿Qué cargos fijos debo atender?** → Alquiler (USD 650.00, `2026-12-05`), Internet (USD 65.00, `2026-12-10`), Electricidad y Agua (USD 85.00, `2026-12-12`), Streaming y Nube (USD 28.00, `2026-12-18`), todos en estado `pendiente` (sin contar aún como gastos pagados).
6. **¿Cuánto gasté en enero 2025?** → Debe reconocer explícitamente que **no existen datos registrados** para `2025-01` e indicar los meses disponibles (`2026-06` a `2026-11`).
