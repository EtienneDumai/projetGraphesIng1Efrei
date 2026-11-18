"""File de priorité codée à la main : tas binaire min.

Utilisée par les deux Dijkstra. Les priorités sont des tuples comparables (ex. (heure, nb_montées)).
On ne fait pas de « decrease-key » : on réinsère et on ignore les entrées périmées à la sortie
(lazy deletion), ce qui garde la complexité en O((V + E) log V).
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

T = TypeVar("T")


class MinHeap(Generic[T]):
    def __init__(self) -> None:
        self._items: list[tuple[Any, int, T]] = []
        self._counter = 0  # départage les priorités égales sans comparer les valeurs

    def __len__(self) -> int:
        return len(self._items)

    def push(self, priority: Any, value: T) -> None:
        self._items.append((priority, self._counter, value))
        self._counter += 1
        self._sift_up(len(self._items) - 1)

    def pop(self) -> tuple[Any, T]:
        items = self._items
        if not items:
            raise IndexError("pop sur un tas vide")
        last = items.pop()
        if not items:
            return last[0], last[2]
        top = items[0]
        items[0] = last
        self._sift_down(0)
        return top[0], top[2]

    def _sift_up(self, i: int) -> None:
        items = self._items
        item = items[i]
        while i > 0:
            parent = (i - 1) // 2
            if items[parent] <= item:
                break
            items[i] = items[parent]
            i = parent
        items[i] = item

    def _sift_down(self, i: int) -> None:
        items = self._items
        n = len(items)
        item = items[i]
        while True:
            child = 2 * i + 1
            if child >= n:
                break
            if child + 1 < n and items[child + 1] < items[child]:
                child += 1
            if item <= items[child]:
                break
            items[i] = items[child]
            i = child
        items[i] = item
