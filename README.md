# Quara Backend — API REST Fintech + Estructuras de Datos (Pilas y Colas) + IA OpenRouter

Backend oficial de **Quara**, proyecto integrador de las asignaturas **Estructura de Datos I** y **Electiva I: Fintech con Inteligencia Artificial** (ITSE · Grupo `D-DS-4-1` · 5 integrantes).

- **Repositorio Backend:** `https://github.com/Jose-Falcon07/Quara-backend`
- **Repositorio Frontend (Django):** `https://gitlab.com/rramses390/quara-frontend.git`

## Tecnologías y Adaptabilidad
- **Python 3.11+ · FastAPI · Pydantic v2**
- **Estructuras de Datos puras en Python (`estructuras/`):**
  - `estructuras/pila.py`: Clase `Pila` (lista interna, LIFO) para historial y reversión atómica (`PUSH`, `POP`, `PEEK`, `MOSTRAR`, `DESHACER`).
  - `estructuras/nodo.py` y `estructuras/cola.py`: Clases `Nodo` y `Cola` enlazada (FIFO) para importación CSV/JSON (`ENQUEUE`, `DEQUEUE`, `FRONT`, `MOSTRAR`, `CANTIDAD`, `PROCESAR`).
- **Base de datos relacional adaptable (SQLAlchemy 2.0):**
  - Local por defecto: **SQLite** (`base_datos/quara.db`).
  - Nube (Supabase / Azure PostgreSQL): cambiar únicamente `DATABASE_URL` en `.env`.
- **Asistente de IA:** **OpenRouter API** (`OPENROUTER_API_KEY` exclusiva en backend, nunca expuesta al frontend) con soporte de modelo principal + respaldo y cálculos 100% verificables en BD.

## Requisitos e Instalación Local
1. Verificar Python 3.11 o superior:
   ```bash
   python3 --version
   ```
2. Crear y activar entorno virtual:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate   # En Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Configurar variables de entorno:
   ```bash
   cp .env.example .env
   ```
   Edite `.env` y agregue su `OPENROUTER_API_KEY` (opcional para pruebas sin IA, obligatoria para demostración en vivo del asistente).
4. Cargar o restablecer el escenario de demostración de 6 meses (Jun–Nov 2026 en USD):
   > **ADVERTENCIA:** Este script reemplaza todos los datos de prueba existentes en la base de datos.
   ```bash
   python scripts/reset_demo.py --confirm
   ```
5. Iniciar el servidor FastAPI:
   ```bash
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
   - Documentación interactiva Swagger/OpenAPI: `http://127.0.0.1:8000/docs`
   - Healthcheck: `http://127.0.0.1:8000/api/v1/health`

## Credenciales del Usuario Ficticio de Demostración
- **Usuario:** `camila.demo`
- **Contraseña:** `Quara2026!`
- **Moneda:** `USD`
- **Historial cargado:** Junio 2026 a Noviembre 2026 (6 meses consecutivos).

## Ejecutar Pruebas Automatizadas (26 Casos: ED + Fintech)
```bash
pytest -v
```

## Despliegue en Render + Supabase / Azure PostgreSQL
1. Crear un Web Service en Render apuntando a `Quara-backend` (incluye `render.yaml`).
2. Definir en Render las variables `DATABASE_URL` (connection string de Supabase o Azure PostgreSQL), `OPENROUTER_API_KEY`, `JWT_SECRET_KEY` y `ALLOWED_ORIGINS` (URL del frontend Django).

## Documentación Técnica Incluida
- `docs/ARQUITECTURA_Y_API.md` — Diagramas (componentes, ER, clases) y catálogo completo de APIs.
- `docs/ESTRUCTURAS_Y_COMPLEJIDAD.md` — Análisis de complejidad `O(1)`/`O(n)` y justificación técnica.
- `docs/CONTROL_MENSUAL.md` — Tabla de control mensual exacta (Jun–Nov 2026) en USD.
- `docs/REGLAS_FINANCIERAS_Y_PRUEBAS.md` — Reglas de integridad, 26 pruebas, evaluación IA y matriz de contenidos.
- `docs/GUIA_EQUIPO_5_ESTUDIANTES.md` — División de roles, guía de estudio y guion de sustentación de 30 minutos.
- `docs/BITACORA.md` — Registro de decisiones, problemas encontrados y soluciones.

## Solución de Errores Conocidos
- **Error `OPENROUTER_API_KEY no está configurada`:** Copie `.env.example` a `.env`, agregue su clave y reinicie `uvicorn`. Los módulos financieros siguen funcionando aunque la IA falle.
- **Error HTTP 429 en modelo gratuito de OpenRouter:** Configure `OPENROUTER_FALLBACK_MODEL` en `.env` o use un modelo económico con crédito mínimo.
- **Puerto 8000 ocupado:** Ejecute en otro puerto (`--port 8005`) y actualice `QUARA_API_BASE_URL` en `quara-frontend/.env`.
