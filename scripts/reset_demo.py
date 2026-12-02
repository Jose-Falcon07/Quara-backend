"""Script reproducible para restablecer el escenario de demostración de 6 meses.

ADVERTENCIA: Este script reemplaza todos los datos de prueba actuales en la
base de datos por el escenario base limpio (Junio–Noviembre 2026 en USD).

Uso:
    python scripts/reset_demo.py --confirm
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, init_db
from app.services import seed_service


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Restablece la base de datos de Quara con los 6 meses de demostración."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Requerido para confirmar que se reemplazarán los datos de prueba.",
    )
    args = parser.parse_args()
    if not args.confirm:
        print(
            "ADVERTENCIA: Este comando reemplaza los datos de prueba existentes.\n"
            "Ejecute nuevamente con --confirm para proceder."
        )
        sys.exit(1)

    init_db()
    with SessionLocal() as db:
        user = seed_service.reset_demo_scenario(db)
        summary = seed_service.get_demo_summary(db, user)
        print("Escenario de demostración restablecido correctamente.")
        print(f"Usuario demo: {seed_service.DEMO_USERNAME} / Contraseña: {seed_service.DEMO_PASSWORD}")
        print(json.dumps(summary["control_table"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
