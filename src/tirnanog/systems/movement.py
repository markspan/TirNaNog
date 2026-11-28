"""Hero movement, camera rotation and door handling.

Rules reproduced from the original manual:

* the hero only walks left/right on screen, i.e. along ``camera.right``;
* rotating the camera by 90 degrees is how you turn at a junction;
* a door must be on your path and is entered by rotating so the doorway
  is directly left or right, then walking into it.

Because movement is continuous, hitting a junction exactly is impossible
by hand. Rotating therefore snaps the hero onto a node within
``JUNCTION_SNAP`` units, which is what makes turning feel natural.
"""

from __future__ import annotations

from .. import config
from ..events import DoorEntered, EventBus, Message
from ..geometry import Facing, Vec2
from ..world.model import World
from ..world.paths import EPS, PathNetwork

JUNCTION_SNAP = 0.4
GUARD_GAP = 0.8


def step_along(net: PathNetwork, pos: Vec2, direction: Facing, distance: float,
               stop_at_nodes: bool = False) -> tuple[Vec2, float]:
    """Move up to ``distance`` along ``direction``, staying on the network.

    Returns the new position and the distance actually travelled. With
    ``stop_at_nodes`` the walker halts on the next node, letting AI decide
    where to go at every junction.
    """
    limit = (net.distance_to_next_node(pos, direction) if stop_at_nodes
             else net.travel_limit(pos, direction))
    travelled = min(distance, limit)
    if travelled <= EPS:
        return pos, 0.0
    return (pos + direction.vector * travelled).snapped(), travelled


class MovementSystem:
    """Applies player intent to the hero."""

    def __init__(self, world: World, bus: EventBus) -> None:
        self.world = world
        self.bus = bus
        self._last_bump: str | None = None

    # ----------------------------------------------------------- camera
    def rotate_camera(self, quarter_turns: int) -> None:
        hero = self.world.hero
        node = self.world.paths.nearest_node(hero.pos, JUNCTION_SNAP)
        if node is not None:
            hero.pos = node
        hero.camera = hero.camera.rotated(quarter_turns)
        # Keep the hero's sprite facing consistent with the new screen axis.
        if hero.heading not in (hero.camera.right, hero.camera.left):
            hero.heading = hero.camera.right

    # ----------------------------------------------------------- walking
    def update(self, dt: float, screen_dir: int) -> None:
        """Walk the hero. ``screen_dir`` is -1 (left), 0 (idle) or +1 (right)."""
        hero = self.world.hero
        if screen_dir == 0 and hero.autorun:
            screen_dir = hero.screen_dir
        if screen_dir == 0:
            hero.walking = False
            return

        direction = hero.camera.right if screen_dir > 0 else hero.camera.left
        hero.heading = direction
        budget = min(config.HERO_SPEED * dt, self._guard_limit(direction))
        new_pos, moved = step_along(self.world.paths, hero.pos, direction, budget)
        hero.walking = moved > 0
        if moved > 0:
            hero.pos = new_pos
            hero.anim_t += dt
            self._last_bump = None
            self._check_door_entry(direction)
        else:
            self._bump_locked_door(direction)

    def _guard_limit(self, direction: Facing) -> float:
        """Distance the hero may advance before an unappeased guard."""
        hero = self.world.hero
        v = direction.vector
        limit = float("inf")
        for c in self.world.creatures.values():
            if not c.guard or self.world.hero_protected_from(c):
                continue
            rel = c.pos - hero.pos
            along = rel.dot(v)
            if abs(rel.x * v.y - rel.y * v.x) < EPS and along > 0:
                gap = max(0.0, along - GUARD_GAP)
                if gap < limit:
                    limit = gap
                    if gap <= EPS and self._last_bump != c.id:
                        self.bus.publish(Message(f"{c.name} BARS THE WAY"))
                        self._last_bump = c.id
        return limit

    def _check_door_entry(self, direction: Facing) -> None:
        hero = self.world.hero
        for door in self.world.doors.values():
            if (not door.locked and door.direction == direction
                    and hero.pos.distance(door.end) < 1e-3):
                # Keep walking the same way on screen (0x8B02).
                right = hero.heading == hero.camera.right
                hero.pos = door.target
                if door.target_facing is not None:
                    cam = door.target_facing if right else door.target_facing.rotated(2)
                    hero.camera, hero.heading = cam, (cam.right if right else cam.left)
                else:
                    heading = door.exit_heading or door.direction
                    hero.camera = heading.left if right else heading.right
                    hero.heading = heading
                self.bus.publish(DoorEntered(door.id))
                return

    def _bump_locked_door(self, direction: Facing) -> None:
        """Walking into a locked door: open it if we carry its key."""
        hero = self.world.hero
        for door in self.world.door_at(hero.pos):
            if not (door.locked and door.direction == direction):
                continue
            if door.key in hero.pockets:
                door.locked = False
                self.world.invalidate_paths()
                self.bus.publish(Message("THE DOOR OPENS"))
            elif self._last_bump != door.id:
                self.bus.publish(Message("THE DOOR IS LOCKED"))
            self._last_bump = door.id
