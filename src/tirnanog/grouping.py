"""Grouping items that are linked pairwise (union-find).

The map view, the level editor and the map tools all ask the same
question: which roads (or areas) hang together? :func:`connected_groups`
answers it for any pairwise test.
"""

from __future__ import annotations

from collections.abc import Callable


class DisjointSet:
    """Union-find over the items ``0 .. n-1``, with path halving."""

    def __init__(self, n: int) -> None:
        """Start with every item in a group of its own."""
        self._parent = list(range(n))

    def find(self, i: int) -> int:
        """The representative of ``i``'s group."""
        parent = self._parent
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(self, i: int, j: int) -> None:
        """Put ``i`` and ``j`` in one group."""
        self._parent[self.find(i)] = self.find(j)

    def groups(self) -> list[list[int]]:
        """Every group as a list of items, in order of first item."""
        by_root: dict[int, list[int]] = {}
        for i in range(len(self._parent)):
            by_root.setdefault(self.find(i), []).append(i)
        return list(by_root.values())


def connected_groups(n: int, linked: Callable[[int, int], bool]) -> list[list[int]]:
    """Split ``0 .. n-1`` into groups joined by ``linked(i, j)`` (tested
    once per pair, ``i < j``, and skipped for pairs already joined)."""
    sets = DisjointSet(n)
    for i in range(n):
        for j in range(i + 1, n):
            if sets.find(i) != sets.find(j) and linked(i, j):
                sets.union(i, j)
    return sets.groups()
