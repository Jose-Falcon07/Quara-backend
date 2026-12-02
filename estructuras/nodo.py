"""Implementación propia de la clase Nodo para estructuras enlazadas."""

from __future__ import annotations

from typing import Any, Optional


class Nodo:
    """Nodo enlazado simple que almacena un dato y referencia al siguiente nodo."""

    def __init__(self, dato: Any, siguiente: Optional["Nodo"] = None) -> None:
        self.dato: Any = dato
        self.siguiente: Optional["Nodo"] = siguiente

    def __repr__(self) -> str:
        return f"Nodo(dato={self.dato!r})"
