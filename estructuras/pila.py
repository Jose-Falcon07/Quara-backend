"""Implementación propia de la estructura de datos PILA (Stack - LIFO).

Se utiliza una lista interna de Python porque las operaciones al final de la
lista (`append`, `pop`, acceso por índice `-1`) tienen complejidad temporal
O(1) amortizado, ideal para administrar un historial de acciones financieras
con reversión LIFO (último en entrar, primero en salir).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


class PilaVaciaError(IndexError):
    """Excepción lanzada al intentar retirar o consultar una pila vacía."""


@dataclass
class AccionFinanciera:
    """Representa una acción registrada en el historial financiero (LIFO)."""

    id_accion: str
    tipo_accion: str
    entidad: str
    entidad_id: Optional[int]
    descripcion: str
    monto: str
    reversible: bool = True
    estado_anterior: Optional[Dict[str, Any]] = None
    estado_nuevo: Optional[Dict[str, Any]] = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AccionFinanciera":
        return cls(
            id_accion=str(data["id_accion"]),
            tipo_accion=str(data["tipo_accion"]),
            entidad=str(data["entidad"]),
            entidad_id=data.get("entidad_id"),
            descripcion=str(data["descripcion"]),
            monto=str(data.get("monto", "0.00")),
            reversible=bool(data.get("reversible", True)),
            estado_anterior=data.get("estado_anterior"),
            estado_nuevo=data.get("estado_nuevo"),
            timestamp=str(
                data.get("timestamp") or datetime.now(timezone.utc).isoformat()
            ),
        )


class Pila:
    """Estructura de datos Pila (LIFO) implementada con lista propia en Python."""

    def __init__(self) -> None:
        self._elementos: List[Any] = []

    def push(self, elemento: Any) -> Any:
        """Agrega un elemento a la cima de la pila. Complejidad: O(1)."""
        self._elementos.append(elemento)
        return elemento

    def pop(self) -> Any:
        """Retira y devuelve el elemento en la cima. Complejidad: O(1)."""
        if self.esta_vacia():
            raise PilaVaciaError("La pila está vacía; no hay acciones para deshacer.")
        return self._elementos.pop()

    def peek(self) -> Any:
        """Consulta el elemento en la cima sin eliminarlo. Complejidad: O(1)."""
        if self.esta_vacia():
            raise PilaVaciaError("La pila está vacía; no hay acciones en la cima.")
        return self._elementos[-1]

    def esta_vacia(self) -> bool:
        """Indica si la pila no contiene elementos. Complejidad: O(1)."""
        return len(self._elementos) == 0

    def tamano(self) -> int:
        """Devuelve la cantidad de elementos en la pila. Complejidad: O(1)."""
        return len(self._elementos)

    def mostrar(self) -> List[Any]:
        """Devuelve los elementos en orden LIFO (de la cima a la base). Complejidad: O(n)."""
        return list(reversed(self._elementos))

    def limpiar(self) -> None:
        """Vacía todos los elementos de la pila en memoria. Complejidad: O(1)."""
        self._elementos.clear()
