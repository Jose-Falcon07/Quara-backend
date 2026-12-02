"""Escenario de demostración reproducible: usuario ficticio + 6 meses consecutivos (Jun–Nov 2026).

Todos los valores son determinísticos en USD y permiten verificar exactamente
los saldos, la tabla de control mensual y las respuestas del asistente IA.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import (
    Account,
    AuditLog,
    Category,
    Debt,
    DebtPayment,
    ImportQueueRecord,
    RecurringCharge,
    StackHistoryRecord,
    Transaction,
    User,
    WebhookEvent,
)
from ..security import hash_password
from ..utils import decimal_to_cents
from . import report_service
from .queue_service import queue_service
from .stack_service import stack_service

DEMO_USERNAME = "camila.demo"
DEMO_PASSWORD = "Quara2026!"
DEMO_EMAIL = "camila.herrera@quara.demo"

# 6 meses consecutivos: Junio 2026 a Noviembre 2026 (USD)
# Cada tupla: (year, month, freelance_usd, investment_usd, alim_usd, transp_usd, chucherias_usd, ocio_usd, compras_usd)
MONTHLY_SCENARIO: List[Tuple[int, int, str, str, str, str, str, str, str]] = [
    (2026, 6, "350.00", "90.00", "320.00", "95.00", "45.00", "110.00", "80.00"),
    (2026, 7, "200.00", "95.00", "340.00", "100.00", "55.00", "130.00", "120.00"),
    (2026, 8, "600.00", "105.00", "365.00", "110.00", "68.00", "185.00", "210.00"),
    (2026, 9, "250.00", "110.00", "310.00", "90.00", "42.00", "95.00", "75.00"),
    (2026, 10, "420.00", "115.00", "355.00", "105.00", "52.00", "140.00", "130.00"),
    (2026, 11, "550.00", "125.00", "345.00", "100.00", "48.00", "125.00", "95.00"),
]


def seed_if_empty(db: Session) -> User:
    existing = db.scalar(select(User).where(User.username == DEMO_USERNAME))
    if existing is not None:
        return existing
    return reset_demo_scenario(db)


def reset_demo_scenario(db: Session) -> User:
    """Limpia y reconstruye desde cero el escenario de demostración de 6 meses."""
    # Limpiar tablas en orden seguro de claves foráneas
    for model in (
        AuditLog,
        WebhookEvent,
        ImportQueueRecord,
        StackHistoryRecord,
        DebtPayment,
        Transaction,
        RecurringCharge,
        Debt,
        Category,
        Account,
        User,
    ):
        db.execute(delete(model))
    db.commit()

    stack_service.clear_memory()
    queue_service.clear_memory()

    user = User(
        username=DEMO_USERNAME,
        email=DEMO_EMAIL,
        full_name="Camila Herrera (Perfil Demo)",
        password_hash=hash_password(DEMO_PASSWORD),
        currency="USD",
        financial_context=(
            "Usuario ficticio de demostración para Quara. Ingeniera de software junior con "
            "salario fijo mensual de USD 1,850.00, ingresos variables por consultoría freelance "
            "y dividendos de inversión, además de dos deudas activas en USD. Historial: Junio–Noviembre 2026."
        ),
    )
    db.add(user)
    db.flush()

    # Cuentas iniciales
    acc_main = Account(
        user_id=user.id,
        name="Cuenta Corriente Principal",
        account_type="corriente",
        initial_balance_cents=decimal_to_cents("2000.00"),
    )
    acc_save = Account(
        user_id=user.id,
        name="Cuenta de Ahorros",
        account_type="ahorro",
        initial_balance_cents=decimal_to_cents("1500.00"),
    )
    acc_cash = Account(
        user_id=user.id,
        name="Billetera Digital",
        account_type="efectivo",
        initial_balance_cents=decimal_to_cents("500.00"),
    )
    db.add_all([acc_main, acc_save, acc_cash])
    db.flush()

    # Categorías completas (ingresos fijos/variables/inversiones + gastos fijos/variables)
    cat_specs = [
        ("Salario", "income", "fijo"),
        ("Freelance", "income", "variable"),
        ("Inversiones", "income", "inversion"),
        ("Vivienda", "expense", "fijo"),
        ("Servicios", "expense", "fijo"),
        ("Transporte", "expense", "fijo"),
        ("Alimentación", "expense", "fijo"),
        ("Cargos Recurrentes", "expense", "fijo"),
        ("Salud", "expense", "fijo"),
        ("Chucherías", "expense", "variable"),
        ("Ocio y Salidas", "expense", "variable"),
        ("Compras Personales", "expense", "variable"),
    ]
    cats: Dict[str, Category] = {}
    for name, tx_type, subtype in cat_specs:
        c = Category(user_id=user.id, name=name, tx_type=tx_type, subtype=subtype)
        db.add(c)
        cats[name] = c
    db.flush()

    # Deudas con interés, fecha inicio y vencimiento
    debt_loan = Debt(
        user_id=user.id,
        name="Préstamo Personal Banco Norte",
        creditor="Banco Norte",
        initial_balance_cents=decimal_to_cents("3000.00"),
        remaining_balance_cents=decimal_to_cents("3000.00"),
        monthly_payment_cents=decimal_to_cents("180.00"),
        interest_rate=10.50,
        start_date=date(2026, 5, 1),
        due_date=date(2027, 11, 15),
        due_day=15,
        status="activa",
    )
    debt_card = Debt(
        user_id=user.id,
        name="Tarjeta Quara Visa",
        creditor="Banco Pacífico Demo",
        initial_balance_cents=decimal_to_cents("1200.00"),
        remaining_balance_cents=decimal_to_cents("1200.00"),
        monthly_payment_cents=decimal_to_cents("120.00"),
        interest_rate=18.00,
        start_date=date(2026, 5, 10),
        due_date=date(2027, 6, 20),
        due_day=20,
        status="activa",
    )
    db.add_all([debt_loan, debt_card])
    db.flush()

    # Cargos recurrentes y recordatorios agendados para Diciembre 2026 (pendientes -> no se cuentan como pagados aún)
    recurring_items = [
        ("Alquiler Apartamento", "650.00", "fijo", 5, date(2026, 12, 5), acc_main.id, cats["Vivienda"].id),
        ("Internet Fibra y Telefonía", "65.00", "fijo", 10, date(2026, 12, 10), acc_main.id, cats["Servicios"].id),
        ("Electricidad y Agua", "85.00", "fijo", 12, date(2026, 12, 12), acc_main.id, cats["Servicios"].id),
        ("Streaming y Almacenamiento Nube", "28.00", "fijo", 18, date(2026, 12, 18), acc_main.id, cats["Cargos Recurrentes"].id),
        ("Mantenimiento Preventivo Agendado", "75.00", "variable", 22, date(2026, 12, 22), acc_cash.id, cats["Compras Personales"].id),
    ]
    for concept, amt, subtype, due_day, next_dt, a_id, c_id in recurring_items:
        db.add(
            RecurringCharge(
                user_id=user.id,
                account_id=a_id,
                category_id=c_id,
                concept=concept,
                expected_amount_cents=decimal_to_cents(amt),
                subtype=subtype,
                frequency="mensual",
                due_day=due_day,
                next_due_date=next_dt,
                status="pendiente",
            )
        )

    # Cargar 6 meses consecutivos determinísticos (Junio–Noviembre 2026)
    for year, month, freelance, invest, alim, transp, chuch, ocio, compras in MONTHLY_SCENARIO:
        ym = f"{year:04d}-{month:02d}"
        month_txs = [
            # Ingresos: fijo + variable + inversión
            (date(year, month, 1), "income", "fijo", "1850.00", acc_main.id, cats["Salario"].id, f"Salario mensual {ym}", f"SEED-{ym}-INC-SAL"),
            (date(year, month, 14), "income", "variable", freelance, acc_main.id, cats["Freelance"].id, f"Proyecto freelance {ym}", f"SEED-{ym}-INC-FRL"),
            (date(year, month, 25), "income", "inversion", invest, acc_save.id, cats["Inversiones"].id, f"Dividendos ETF {ym}", f"SEED-{ym}-INC-INV"),
            # Gastos fijos mensuales
            (date(year, month, 5), "expense", "fijo", "650.00", acc_main.id, cats["Vivienda"].id, f"Alquiler apartamento {ym}", f"SEED-{ym}-EXP-VIV"),
            (date(year, month, 10), "expense", "fijo", "150.00", acc_main.id, cats["Servicios"].id, f"Servicios básicos e internet {ym}", f"SEED-{ym}-EXP-SRV"),
            (date(year, month, 12), "expense", "fijo", transp, acc_main.id, cats["Transporte"].id, f"Transporte y combustible {ym}", f"SEED-{ym}-EXP-TRP"),
            (date(year, month, 16), "expense", "fijo", alim, acc_main.id, cats["Alimentación"].id, f"Supermercado y alimentación {ym}", f"SEED-{ym}-EXP-ALM"),
            (date(year, month, 18), "expense", "fijo", "28.00", acc_main.id, cats["Cargos Recurrentes"].id, f"Suscripciones digitales {ym}", f"SEED-{ym}-EXP-REC"),
            # Gastos variables mensuales
            (date(year, month, 19), "expense", "variable", chuch, acc_cash.id, cats["Chucherías"].id, f"Snacks y chucherías {ym}", f"SEED-{ym}-EXP-CHU"),
            (date(year, month, 22), "expense", "variable", ocio, acc_main.id, cats["Ocio y Salidas"].id, f"Restaurantes y salidas {ym}", f"SEED-{ym}-EXP-OCI"),
            (date(year, month, 26), "expense", "variable", compras, acc_main.id, cats["Compras Personales"].id, f"Compras personales {ym}", f"SEED-{ym}-EXP-CMP"),
        ]

        for tx_dt, tx_type, sub, amt, a_id, c_id, desc, ext_id in month_txs:
            db.add(
                Transaction(
                    user_id=user.id,
                    account_id=a_id,
                    category_id=c_id,
                    tx_date=tx_dt,
                    tx_type=tx_type,
                    subtype=sub,
                    amount_cents=decimal_to_cents(amt),
                    description=desc,
                    source="seed",
                    external_id=ext_id,
                )
            )

        # Abono mensual Préstamo Personal: USD 180.00 (USD 160.00 capital + USD 20.00 interés)
        loan_tx = Transaction(
            user_id=user.id,
            account_id=acc_main.id,
            category_id=None,
            debt_id=debt_loan.id,
            tx_date=date(year, month, 15),
            tx_type="debt_payment",
            subtype="deuda",
            amount_cents=decimal_to_cents("180.00"),
            description=f"Cuota Préstamo Personal Banco Norte {ym}",
            source="seed",
            external_id=f"SEED-{ym}-DEBT-LOAN",
        )
        db.add(loan_tx)
        db.flush()
        db.add(
            DebtPayment(
                user_id=user.id,
                debt_id=debt_loan.id,
                account_id=acc_main.id,
                transaction_id=loan_tx.id,
                payment_date=date(year, month, 15),
                amount_cents=decimal_to_cents("180.00"),
                principal_cents=decimal_to_cents("160.00"),
                interest_cents=decimal_to_cents("20.00"),
                note=f"Cuota mensual {ym}",
            )
        )
        debt_loan.remaining_balance_cents -= decimal_to_cents("160.00")

        # Abono mensual Tarjeta Quara Visa: USD 120.00 (USD 105.00 capital + USD 15.00 interés)
        card_tx = Transaction(
            user_id=user.id,
            account_id=acc_main.id,
            category_id=None,
            debt_id=debt_card.id,
            tx_date=date(year, month, 20),
            tx_type="debt_payment",
            subtype="deuda",
            amount_cents=decimal_to_cents("120.00"),
            description=f"Abono Tarjeta Quara Visa {ym}",
            source="seed",
            external_id=f"SEED-{ym}-DEBT-CARD",
        )
        db.add(card_tx)
        db.flush()
        db.add(
            DebtPayment(
                user_id=user.id,
                debt_id=debt_card.id,
                account_id=acc_main.id,
                transaction_id=card_tx.id,
                payment_date=date(year, month, 20),
                amount_cents=decimal_to_cents("120.00"),
                principal_cents=decimal_to_cents("105.00"),
                interest_cents=decimal_to_cents("15.00"),
                note=f"Abono mensual {ym}",
            )
        )
        debt_card.remaining_balance_cents -= decimal_to_cents("105.00")

    db.add(
        AuditLog(
            user_id=user.id,
            action="DEMO_RESET",
            entity="system",
            entity_id="seed_6_months",
            result="ok",
            detail_json='{"months": ["2026-06","2026-07","2026-08","2026-09","2026-10","2026-11"], "currency": "USD"}',
        )
    )
    db.commit()
    db.refresh(user)
    # Hidratar estructuras limpias en memoria
    stack_service.hydrate_user(db, user.id)
    queue_service.hydrate_user(db, user.id)
    return user


def get_demo_summary(db: Session, user: User) -> dict:
    return {
        "username": DEMO_USERNAME,
        "full_name": user.full_name,
        "currency": user.currency,
        "control_table": report_service.get_control_table(db, user.id),
    }
