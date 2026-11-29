"""What happens to a caught hero: the original's $E003 (0x690A).

When a face, the Olc weed or a cave wight catches the hero
(:class:`~tirnanog.events.HeroTrapped`), ``Hero.trap`` counts game loops
from :data:`~tirnanog.world.model.TRAPPED`:

* for 4 loops he may only walk on the way he was going;
* then he drops the selected object where he stands; if he carries
  nothing, he dies;
* then he is pushed back the way he came, a step a loop, at least five
  steps and on until his stride comes round (0x69AC).

Caught carrying the thing's ward he is only held from turning for 8 loops
(:data:`~tirnanog.world.model.WARDED` to ``WARD_END``).
"""

from __future__ import annotations

from ..config import DEFAULT, Settings
from ..events import EventBus, HeroCaught, HeroTrapped
from ..geometry import STEP
from ..world.model import TRAP_DROP as DROP
from ..world.model import TRAPPED, WARD_END, WARDED, World
from .inventory import InventorySystem

PUSH_MIN = 0x1D             # pushed back at least until here ...
STRIDE_ENDS = (5, 12)       # ... and on until the walk is at frame 6 or 13
WALK_FRAMES = 14


class TrapSystem:
    """Counts the hero's trap state on, a game loop at a time."""

    def __init__(self, world: World, bus: EventBus, inventory: InventorySystem,
                 settings: Settings = DEFAULT) -> None:
        """Handle traps in ``world``, dropping through ``inventory``."""
        self.world = world
        self.bus = bus
        self.inventory = inventory
        self.loop = settings.loop_time
        self._due = 0.0
        bus.subscribe(HeroTrapped, self._caught)

    def _caught(self, ev: HeroTrapped) -> None:
        """Start the count, unless he is already caught or dead."""
        hero = self.world.hero
        if hero.trap == 0 and hero.dead_for <= 0:
            hero.trap = WARDED if ev.warded else TRAPPED
            hero.thrust_t = 0.0

    def update(self, dt: float) -> None:
        """Run whole game loops."""
        self._due += dt
        while self._due >= self.loop:
            self._due -= self.loop
            self.tick()

    def tick(self) -> None:
        """One game loop of the trap state."""
        hero = self.world.hero
        if hero.trap == 0:
            return
        if hero.trap < TRAPPED:                     # warded: a moment, then free
            hero.trap = 0 if hero.trap + 1 > WARD_END else hero.trap + 1
            return
        hero.trap += 1
        if hero.trap < DROP:
            return
        if hero.trap == DROP:
            if not hero.pockets:
                hero.trap = 0
                self.bus.publish(HeroCaught("trap"))
                return
            self.inventory.drop()
        frame = int(hero.stride) % WALK_FRAMES
        if hero.trap >= PUSH_MIN and frame in STRIDE_ENDS:
            hero.trap, hero.walking = 0, False
            return
        self._step_back()

    def _step_back(self) -> None:
        """One step backwards along his road, still facing the same way."""
        hero = self.world.hero
        net = self.world.paths
        pos, moved = net.step(hero.pos, hero.heading.opposite, STEP)
        hero.pos = pos
        hero.walking = moved > 0
        hero.stride += 1
