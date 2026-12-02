# Bitácora Técnica de Decisiones y Cambios — Quara

| Fecha | Decisión / Hallazgo | Alternativa descartada | Solución aplicada |
|---|---|---|---|
| 2026-11-30 | Separación en dos repositorios públicos (`Quara-backend` en GitHub y `quara-frontend` en GitLab) | Monolito en un solo repositorio | FastAPI como API REST desacoplada y Django 5 como cliente web puro vía `httpx`. |
| 2026-11-30 | Moneda única `USD` con aritmética en centavos enteros (`BigInteger` + `Decimal`) | `float` nativo | Eliminación total de errores de redondeo binario y coincidencia exacta backend-frontend. |
| 2026-12-01 | Adaptabilidad de BD con SQLAlchemy 2.0 | Acoplar solo a SQLite o solo a nube | SQLite por defecto en local (offline seguro para sustentación ED) y PostgreSQL (Supabase/Azure) mediante `DATABASE_URL`. |
| 2026-12-01 | Integración LLM vía **OpenRouter** | Clave fija de un solo proveedor o clave en frontend | Adaptador en `ai_service.py` con modelo principal + fallback en `.env` del backend y contexto SQL determinístico anti-alucinación. |
| 2026-12-01 | Revisión de saldos del escenario de 6 meses | Cargar transporte y ocio en Billetera Digital con saldo inicial bajo | Se ajustó el saldo inicial de Billetera Digital a USD 500.00 y se asignaron pagos grandes a Cuenta Corriente Principal para mantener saldos realistas positivos en todas las cuentas. |
