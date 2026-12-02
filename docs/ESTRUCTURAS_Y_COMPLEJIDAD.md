# Estructuras de Datos y Análisis de Complejidad Computacional

## 1. Tabla de Complejidad Temporal

| Estructura | Implementación en Quara | Operación | Complejidad Temporal | Explicación |
|---|---|---|---|---|
| **Pila (Stack)** | Lista de Python (`estructuras/pila.py`) | `PUSH` | `O(1)` amortizado | `list.append()` inserta al final sin desplazar elementos. |
| **Pila (Stack)** | Lista de Python | `POP` | `O(1)` | `list.pop()` retira directamente el último elemento. |
| **Pila (Stack)** | Lista de Python | `PEEK` | `O(1)` | Acceso directo por índice `self._elementos[-1]`. |
| **Pila (Stack)** | Lista de Python | `MOSTRAR` (recorrido) | `O(n)` | Recorre los `n` elementos en orden LIFO (cima a base). |
| **Cola Enlazada (Queue)** | Nodos enlazados (`estructuras/nodo.py`, `cola.py`) | `ENQUEUE` | `O(1)` | Con puntero `_final`, enlaza el nuevo `Nodo` en tiempo constante. |
| **Cola Enlazada (Queue)** | Nodos enlazados | `DEQUEUE` | `O(1)` | Avanza `_frente = _frente.siguiente` sin mover los demás elementos. |
| **Cola Enlazada (Queue)** | Nodos enlazados | `FRONT` | `O(1)` | Consulta directa de `self._frente.dato`. |
| **Cola Enlazada (Queue)** | Nodos enlazados | `MOSTRAR` (recorrido) | `O(n)` | Recorre los enlaces `actual = actual.siguiente` desde `_frente` hasta `None`. |
| **Cola Enlazada (Queue)** | Nodos enlazados | `CANTIDAD` | `O(1)` | Retorna el contador interno `self._cantidad`. |

## 2. ¿Por qué Lista para la Pila y Nodos Enlazados para la Cola?
- **Por qué lista en la Pila:** En Python, `list` es un arreglo dinámico contiguo en memoria. Como una pila únicamente inserta (`PUSH`), consulta (`PEEK`) y elimina (`POP`) por un solo extremo (la cima, al final del arreglo), todas esas operaciones cuestan `O(1)` y tienen excelente localidad de caché sin la sobrecarga de punteros por nodo.
- **Por qué nodos enlazados en la Cola:** Una cola opera por dos extremos distintos: inserta al final (`ENQUEUE`) y retira por el frente (`DEQUEUE`). Si se usara una lista de Python, retirar el primer elemento con `pop(0)` obligaría a desplazar todos los elementos restantes hacia la izquierda, degradando `DEQUEUE` a `O(n)`. Al implementar `Nodo` + `Cola` con punteros `_frente` y `_final`, tanto `ENQUEUE` como `DEQUEUE` y `FRONT` se mantienen estrictamente en `O(1)`.

## 3. Separación entre Estructura en Memoria y Base de Datos
SQLite/PostgreSQL **no sustituye** a `Pila` ni a `Cola`:
- Las operaciones LIFO y FIFO se ejecutan sobre objetos reales `Pila` y `Cola` en Python (`estructuras/`).
- La base de datos persiste el estado en `stack_history` e `import_queue_records` para mantener trazabilidad e **hidratar** ambas estructuras al reiniciar el servidor (cumpliendo la Prueba 12).
