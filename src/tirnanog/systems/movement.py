"""Hero movement, camera rotation and doors.

Rules from the original:

* the hero only walks left or right on screen, i.e. along the camera's
  left or right;
* rotating the camera by 90 degrees is how you turn at a junction;
* a door is entered by rotating so the doorway runs left-right on screen,
  then walking into it; on the other side you keep walking the same way
  on screen (0x8B02).

Movement is continuous, so hitting a junction exactly by hand is
impossible. Rotating therefore snaps the hero onto a node within
``HeroRules.junction_snap``, which makes turning feel natural.
"""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import AreaEntered, DoorEntered, EventBus, Message, Sound
from ..geometry import STEP, Facing
from ..world.model import Door, World
from ..world.paths import EPS


class MovementSystem:
    """Applies the player's walking and turning to the hero."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT) -> None:
        """Walk the hero of ``world`` at the speed in ``settings``."""
        self.world = world
        self.bus = bus
        self.hero_rules = settings.hero
        self.guard_gap = settings.creatures.guard_gap
        self._last_bump: str | None = None      # last door or guard we told about
        self._area: str | None = None

    # ----------------------------------------------------------- camera
    def rotate_camera(self, quarter_turns: int) -> None:
        """Turn the view clockwise by ``quarter_turns`` (negative: anticlockwise).
        Not while caught, even by something he is warded against."""
        hero = self.world.hero
        if hero.trap or hero.dead_for > 0:
            return
        node = self.world.paths.nearest_node(hero.pos, self.hero_rules.junction_snap)
        if node is not None:
            hero.pos = node
        hero.camera = hero.camera.rotated(quarter_turns)
        if hero.heading not in (hero.camera.right, hero.camera.left):
            hero.heading = hero.camera.right    # keep him facing along the screen

    # ----------------------------------------------------------- walking
    def update(self, dt: float, screen_dir: int) -> None:
        """Walk the hero. ``screen_dir`` is -1 (left), 0 (stand) or +1 (right)."""
        hero = self.world.hero
        self._note_area()
        if hero.walking_on and screen_dir:
            screen_dir = hero.screen_dir             # only on the way he was going
        elif hero.busy:
            return
        if screen_dir == 0 and hero.autorun:
            screen_dir = hero.screen_dir
        if screen_dir == 0:
            hero.walking = False
            return
        direction = hero.camera.right if screen_dir > 0 else hero.camera.left
        hero.heading = direction
        budget = min(self.hero_rules.speed * dt, self._guard_limit(direction))
        new_pos, moved = self.world.paths.step(hero.pos, direction, budget)
        hero.walking = moved > 0
        if moved > 0:
            hero.pos = new_pos
            hero.stride += moved / STEP
            self._last_bump = None
            self._check_door_entry(direction)
        else:
            self._bump_locked_door(direction)

    def _note_area(self) -> None:
        """Announce a new area, as the original prints its name with a beep."""
        name = self.world.region_name(self.world.hero.pos)
        if name != self._area:
            if self._area is not None:
                self.bus.publish(AreaEntered(name))
                self.bus.publish(Sound("location"))
            self._area = name

    def _guard_limit(self, direction: Facing) -> float:
        """How far the hero may advance before a guard he is not protected
        against bars the way (telling him once)."""
        hero = self.world.hero
        v = direction.vector
        limit = float("inf")
        for c in self.world.creatures.values():
            if not c.guard or self.world.hero_protected_from(c):
                continue
            rel = c.pos - hero.pos
            along = rel.dot(v)
            if abs(rel.x * v.y - rel.y * v.x) < EPS and along > 0:
                gap = max(0.0, along - self.guard_gap)
                if gap < limit:
                    limit = gap
                    if gap <= EPS and self._last_bump != c.id:
                        self.bus.publish(Message(f"{c.name} BARS THE WAY"))
                        self._last_bump = c.id
        return limit

    # ----------------------------------------------------------- doors
    def _check_door_entry(self, direction: Facing) -> None:
        """Go through a door if the hero just reached the end of its stub."""
        hero = self.world.hero
        for door in self.world.doors.values():
            if (not door.locked and door.direction == direction
                    and hero.pos.distance(door.end) < 1e-3):
                self._arrive(door)
                self.bus.publish(DoorEntered(door.id))
                return

    def _arrive(self, door: Door) -> None:
        """Place the hero beyond ``door``, still walking the same way on
        screen (0x8B02)."""
        hero = self.world.hero
        walking_right = hero.heading == hero.camera.right
        hero.pos = door.target
        if door.target_facing is not None:
            cam = door.target_facing if walking_right else door.target_facing.opposite
            hero.camera = cam
            hero.heading = cam.right if walking_right else cam.left
        else:
            heading = door.exit_heading or door.direction
            hero.camera = heading.left if walking_right else heading.right
            hero.heading = heading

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
