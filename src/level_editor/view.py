"""The map view's camera: world units to window pixels and back.

World y grows northwards, window y downwards, so north is up on screen.
Pygame-free, so the arithmetic is tested headless.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass
class Viewport:
    """A view of the map: ``center`` (world) shown at the middle of the
    window rectangle ``rect`` (x, y, w, h pixels), ``zoom`` pixels per
    world unit."""

    rect: tuple[int, int, int, int]
    center: tuple[float, float] = (0.0, 0.0)
    zoom: float = 24.0
    min_zoom: float = 0.25
    max_zoom: float = 200.0

    def to_screen(self, p: Sequence[float]) -> tuple[float, float]:
        """Window pixel of world point ``p``."""
        x, y, w, h = self.rect
        return (x + w / 2 + (p[0] - self.center[0]) * self.zoom,
                y + h / 2 - (p[1] - self.center[1]) * self.zoom)

    def to_world(self, s: tuple[float, float]) -> tuple[float, float]:
        """World point under window pixel ``s``."""
        x, y, w, h = self.rect
        return (self.center[0] + (s[0] - x - w / 2) / self.zoom,
                self.center[1] - (s[1] - y - h / 2) / self.zoom)

    def contains(self, s: tuple[float, float]) -> bool:
        """True if window pixel ``s`` lies in the view."""
        x, y, w, h = self.rect
        return x <= s[0] < x + w and y <= s[1] < y + h

    def pan(self, dx: float, dy: float) -> None:
        """Drag the map by ``dx``, ``dy`` pixels."""
        self.center = (self.center[0] - dx / self.zoom, self.center[1] + dy / self.zoom)

    def zoom_at(self, s: tuple[float, float], factor: float) -> None:
        """Zoom by ``factor`` keeping the world point under pixel ``s`` still."""
        before = self.to_world(s)
        self.zoom = min(self.max_zoom, max(self.min_zoom, self.zoom * factor))
        after = self.to_world(s)
        self.center = (self.center[0] + before[0] - after[0],
                       self.center[1] + before[1] - after[1])

    def fit(self, box: tuple[float, float, float, float], margin: float = 0.1) -> None:
        """Show the world box ``(x0, y0, x1, y1)`` whole."""
        x0, y0, x1, y1 = box
        _, _, w, h = self.rect
        self.center = ((x0 + x1) / 2, (y0 + y1) / 2)
        span_x = max(x1 - x0, 1.0) * (1 + 2 * margin)
        span_y = max(y1 - y0, 1.0) * (1 + 2 * margin)
        self.zoom = min(self.max_zoom, max(self.min_zoom, min(w / span_x, h / span_y)))

    def visible(self) -> tuple[float, float, float, float]:
        """The world box the view shows."""
        x, y, w, h = self.rect
        a = self.to_world((x, y + h))
        b = self.to_world((x + w, y))
        return a[0], a[1], b[0], b[1]
