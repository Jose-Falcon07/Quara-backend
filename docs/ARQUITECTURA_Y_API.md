# Arquitectura, Modelo de Datos y Catálogo de APIs — Quara

## 1. Diagrama de Componentes

```mermaid
flowchart LR
    U["Usuario / Navegador Web"] --> FE["quara-frontend (Django 5 + Tailwind + Chart.js)"]
    FE -->|"HTTP/JSON + Bearer JWT"| API["Quara-backend (FastAPI + Pydantic v2)"]
    API --> ST["estructuras/pila.py (Pila LIFO en Python)"]
    API --> QU["estructuras/cola.py + nodo.py (Cola Enlazada FIFO)"]
    API --> FIN["Servicios Financieros, Conciliación y Proyecciones"]
    API --> AI["Servicio Asistente IA (Contexto Verificado)"]
    FIN --> DB["SQLAlchemy 2.0 (SQLite local / PostgreSQL Supabase-Azure)"]
    ST --> DB
    QU --> DB
    AI --> DB
    AI -->|"HTTPS + OPENROUTER_API_KEY"| OR["OpenRouter API (LLM Principal + Respaldo)"]
```

## 2. Diagrama de Clases — Estructuras de Datos

```mermaid
classDiagram
    class AccionFinanciera {
        +str id_accion
        +str tipo_accion
        +str entidad
        +int entidad_id
        +str descripcion
        +str monto
        +bool reversible
        +dict estado_anterior
        +dict estado_nuevo
        +str timestamp
        +to_dict() dict
    }

    class Pila {
        -list _elementos
        +push(elemento) Any
        +pop() Any
        +peek() Any
        +esta_vacia() bool
        +tamano() int
        +mostrar() list
        +limpiar() None
    }

    class Nodo {
        +Any dato
        +Nodo siguiente
    }

    class Cola {
        -Nodo _frente
        -Nodo _final
        -int _cantidad
        +enqueue(dato) Any
        +dequeue() Any
        +front() Any
        +esta_vacia() bool
        +cantidad() int
        +mostrar() list
        +limpiar() None
    }

    Pila --> AccionFinanciera : almacena LIFO
    Cola --> Nodo : enlaza frente/final
    Nodo --> Nodo : siguiente
```

## 3. Modelo Relacional de Base de Datos (ER)

```mermaid
erDiagram
    USERS ||--o{ ACCOUNTS : posee
    USERS ||--o{ CATEGORIES : define
    USERS ||--o{ TRANSACTIONS : registra
    USERS ||--o{ RECURRING_CHARGES : agenda
    USERS ||--o{ DEBTS : contrae
    USERS ||--o{ STACK_HISTORY : audita_lifo
    USERS ||--o{ IMPORT_QUEUE_RECORDS : encola_fifo
    USERS ||--o{ WEBHOOK_EVENTS : recibe
    USERS ||--o{ AUDIT_LOGS : traza
    ACCOUNTS ||--o{ TRANSACTIONS : afecta
    CATEGORIES ||--o{ TRANSACTIONS : clasifica
    DEBTS ||--o{ DEBT_PAYMENTS : amortiza
    TRANSACTIONS ||--o| DEBT_PAYMENTS : respalda
```

## 4. Diferencia entre Petición API, Evento y Webhook
- **Petición API (Síncrona):** El cliente (Django) solicita activamente una acción o consulta al backend (`POST /api/v1/transactions`) y espera el resultado inmediato.
- **Evento:** Hecho de negocio que ocurre en un sistema (ej. `payment.confirmed` con `event_id` único).
- **Webhook:** Mecanismo inverso (push HTTP) mediante el cual un sistema externo notifica automáticamente un evento a un endpoint del receptor (`POST /api/v1/webhooks/simulated/payment`).
- **Confirmar recepción vs. confirmar pago:** Responder `200 OK` a un webhook solo confirma que el mensaje llegó y fue registrado de forma idempotente; la confirmación financiera real exige validar el estado del pago, aplicar la transacción atómica y evitar doble aplicación ante reintentos.

## 5. Catálogo de Endpoints REST (`/api/v1`)
- **Auth y Sistema:** `GET /health`, `POST /auth/login`, `GET /auth/me`, `PUT /auth/profile`, `POST /demo/reset`.
- **Cuentas y Categorías:** `GET/POST /accounts`, `GET /accounts/{id}`, `POST /accounts/transfer`, `GET/POST /categories`.
- **Movimientos:** `GET/POST /transactions` (con `Idempotency-Key`), `GET/PUT/DELETE /transactions/{id}`.
- **Recurrentes y Recordatorios:** `GET/POST /recurring`, `PUT/DELETE /recurring/{id}`, `POST /recurring/{id}/pay`, `GET /reminders`.
- **Deudas y Pagos:** `GET/POST /debts`, `GET/PUT /debts/{id}`, `POST/GET /debts/{id}/payments`, `GET /debts/report`.
- **Reportes y Proyecciones:** `GET /reports/statements`, `GET /reports/by-category`, `GET /reports/evolution`, `GET /reports/control-table`, `GET /projections/expenses`, `GET /projections/income`.
- **Pila (LIFO):** `GET /stack`, `GET /stack/peek`, `POST /stack/undo`, `GET /stack/stats`.
- **Cola Enlazada (FIFO):** `POST /queue/import`, `POST /queue/import-json`, `GET /queue`, `GET /queue/front`, `POST /queue/process-next`, `POST /queue/process-all`, `GET /queue/results`.
- **Conciliación y Webhook Simulado:** `POST /reconciliation/compare`, `POST /webhooks/simulated/payment`, `GET /audit-logs`.
- **Asistente IA (OpenRouter):** `GET /ai/status`, `POST /ai/chat`, `POST /ai/classify`, `POST /ai/debt-advice`, `POST /ai/statement-analysis`.
