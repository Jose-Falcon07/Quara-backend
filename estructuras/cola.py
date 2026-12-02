"""Implementación propia de la estructura de datos COLA (Queue - FIFO).

Se utiliza una estructura de nodos enlazados con punteros `frente` y `final`
para garantizar complejidad temporal O(1) tanto en `enqueue` como en `dequeue`.
A diferencia de una lista de Python (donde `pop(0)` cuesta O(n) por desplazar
todos los elementos), los nodos enlazados mantienen un procesamiento FIFO
eficiente sin reasignaciones ni desplazamientos de memoria.
"""

from __future__ import annotations

from typing import Any, List, Optional

from .nodo import Nodo


class ColaVaciaError(IndexError):
    """Excepción lanzada al consultar o retirar elementos de una cola vacía."""


class Cola:
    """Estructura de datos Cola (FIFO) implementada mediante nodos enlazados."""

    def __init__(self) -> None:
        self._frente: Optional[Nodo] = None
        self._final: Optional[Nodo] = None
        self._cantidad: int = 0

    def enqueue(self, dato: Any) -> Any:
        """Agrega un elemento al final de la cola. Complejidad: O(1)."""
        nuevo_nodo = Nodo(dato)
        if self.esta_vacia():
            self._frente = nuevo_nodo
            self._final = nuevo_nodo
        else:
            assert self._final is not None
            self._final.siguiente = nuevo_nodo
            self._final = nuevo_nodo
        self._cantidad += 1
        return dato

    def dequeue(self) -> Any:
        """Retira y devuelve el elemento del frente (orden FIFO). Complejidad: O(1)."""
        if self.esta_vacia():
            raise ColaVaciaError("La cola está vacía; no hay movimientos pendientes.")
        assert self._frente is not None
        dato = self._frente.dato
        self._frente = self._frente.siguiente
        if self._frente is None:
            self._final = None
        self._cantidad -= 1
        return dato

    def front(self) -> Any:
        """Consulta el primer elemento pendiente sin retirarlo. Complejidad: O(1)."""
        if self.esta_vacia():
            raise ColaVaciaError("La cola está vacía; no hay un siguiente movimiento.")
        assert self._frente is not None
        return self._frente.dato

    def esta_vacia(self) -> bool:
        """Indica si la cola no tiene nodos pendientes. Complejidad: O(1)."""
        return self._frente is None

    def cantidad(self) -> int:
        """Devuelve la cantidad de elementos pendientes en la cola. Complejidad: O(1)."""
        return self._cantidad

    def mostrar(self) -> List[Any]:
        """Recorre los nodos desde el frente hasta el final en orden FIFO. Complejidad: O(n)."""
        elementos: List[Any] = []
        actual = self._frente
        while actual is not None:
            elementos.append(actual.dato)
            actual = actual.siguiente
        return elementos

    def limpiar(self) -> None:
        """Vacía todos los nodos de la cola en memoria. Complejidad: O(1)."""
        self._frente = None
        self._final = None
        self._cantidad = 0
