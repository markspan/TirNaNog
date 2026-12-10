"""The original's actions, handler for handler (0x768A and the table at 0x7663).

An action is a place where something happens. Scenery flagged as an
action is not drawn as a picture; while it is in view its handler runs
once every game loop (12.5 times a second) and may draw sprites, watch
the hero and change the game. Caves can hold one too. The kinds:

``oracle`` (0x8D50)
    The oracle's eyes in Cnoc Suil, blinking. (What the oracle says is in
    the drop code: :mod:`.inventory`.)
``weed`` (0x7A64)
    The Olc weed. It opens and closes on the game clock and catches a
    hero who walks into it while it is open.
``face`` (0x88C7)
    The faces in the rocks of Tir Clachan. Now and then one shows; up
    close it catches a hero who carries nothing tagged ``book``.
``waterfall`` (0x6C83)
    Falling water, drawn mirrored every other loop.
``treasure`` (0xF395)
    A place to dig: standing there with a ``tool`` as the last thing
    picked up, dropping the tool turns it into the treasure.
``seal`` / ``tablet`` (0x8DB6, 0x8DFC)
    The Altar of the Seal and the tablet of Lon Liath. Each object of the
    list dropped there stamps a letter into the picture; when the Altar's
    list is complete the quest is won.
``nathair`` (0x7834)
    The serpent. A hero who comes near without the torc selected wakes
    it; its coils kill.
``wight`` (0x87BF)
    A cave wight sleeping in the ashes (by the bones). Walking past wakes
    it; going back it catches the hero unless he carries the cave's ward,
    the gem whose colour is the cave's.
``cave_face`` (0x6A61, 0x6A67)
    Cernos and Dhomnuil, faces in their caves who trade a gift for the
    object they want.

Being caught is :class:`~tirnanog.events.HeroTrapped` (see
:mod:`.traps`); a kill is :class:`~tirnanog.events.HeroCaught`. Each
handler keeps its working values in ``action.state`` and puts what to
draw in ``action.state["sprites"]``: dicts with ``bitmap``, ``flip`` and
either ``at`` (a world point; the sprite is centred on it with its top
``row`` pixels below the top of the stage) or ``screen`` (x, y pixels).
Distances are in map units, measured as the original does: along the
area's local axis, ignoring the other.
"""

from __future__ import annotations

from collections.abc import Callable

from ..config import DEFAULT, Settings
from ..events import EventBus, HeroCaught, HeroTrapped, Message, QuestCompleted, Sound
from ..geometry import Vec2
from ..world.model import WANT_ANY, WARD_END, Action, World
from .rules import MAIN_QUEST

NEAR = 0x22                 # most handlers act within 34 map units ...
LINGER = 5                  # ... the oracle stays drawn 5 more
FRAMES_PER_SECOND = 50      # the Spectrum's frame counter ($5C78)

Handler = Callable[[Action], None]


class ActionSystem:
    """Runs every live action once per game loop."""

    def __init__(self, world: World, bus: EventBus, settings: Settings = DEFAULT) -> None:
        """Run ``world``'s actions, publishing on ``bus``."""
        self.world = world
        self.bus = bus
        self.loop = settings.loop_time
        self._due = 0.0
        self._last_hero: Vec2 | None = None     # hero position at the previous loop
        self.handlers: dict[str, Handler] = {
            "oracle": self._oracle, "weed": self._weed, "face": self._face,
            "waterfall": self._waterfall, "treasure": self._treasure,
            "seal": self._seal, "tablet": self._tablet, "nathair": self._nathair,
            "wight": self._wight, "cave_face": self._cave_face,
        }

    # ------------------------------------------------------------ running
    def update(self, dt: float) -> None:
        """Advance the game clock and run whole game loops."""
        self.world.clock += dt
        self._due += dt
        while self._due >= self.loop:
            self._due -= self.loop
            self.tick()

    def tick(self) -> None:
        """One game loop: every action in whose zone the hero stands runs;
        the others are forgotten, as the original clears its action list."""
        for a in self.world.actions:
            if a.contains(self.world.hero.pos) and self._in_view(a):
                a.state["sprites"] = []
                self.handlers[a.kind](a)
            elif a.state:
                self._forget(a)
        self._last_hero = self.world.hero.pos

    def _in_view(self, a: Action) -> bool:
        """Scenery actions exist only while their column is drawn: from 2
        map units behind the hero's road to 9 beyond it (0x5E5F). Cave
        actions exist for as long as the hero is in the cave."""
        if "bitmap" not in a.data:
            return True
        cam = self.world.hero.camera.vector
        depth = (a.pos - self.world.hero.pos).dot(cam) * 8
        half = a.data.get("half", 0)
        return -2 - half <= depth <= 9 + half

    def _forget(self, a: Action) -> None:
        """Drop an action's working state (it is created afresh)."""
        if a.state.get("armed"):
            self._disarm()
        a.state.clear()

    # ------------------------------------------------------------ helpers
    def _cam(self, a: Action) -> int:
        """The hero's camera in the action's local frame (0-3, N E S W)."""
        return a.local(self.world.hero.camera)

    def _dist(self, a: Action, axis: int = 1, at: Vec2 | None = None) -> int:
        """Whole map units between the hero and ``at`` (default the
        action) along local axis ``axis`` (1: east-west, 0: north-south)."""
        return abs(round(a.offset(self.world.hero.pos, axis) - (
            a.offset(at, axis) if at is not None else 0)))

    def _hero_at(self, a: Action, where: list[float]) -> bool:
        """True if the hero reached map unit ``where`` (along the action's
        east-west axis) in this game loop, as the original's equality tests."""
        target = round(a.offset(Vec2.from_seq(where)))
        return self._reached(lambda p: round(a.offset(p)), target, a)

    def _reached_distance(self, a: Action, distance: int) -> bool:
        """True if the hero came to ``distance`` whole map units from the
        action (east-west) in this game loop."""
        return self._reached(lambda p: abs(round(a.offset(p))), distance, a)

    def _reached(self, measure: Callable[[Vec2], int], target: int, a: Action) -> bool:
        """True if ``measure`` of the hero's position hit ``target`` this loop.

        The original tests equality, which works because its hero moves one
        map unit a loop. A faster hero (``HeroRules.speed``) can step over
        the spot, so the units passed since the previous loop count too, as
        long as he stayed on the same road line."""
        now = measure(self.world.hero.pos)
        last = self._last_hero
        if last is None or round(a.offset(last, 0)) != round(a.offset(self.world.hero.pos, 0)):
            return now == target
        before = measure(last)
        if before == now:
            return now == target
        return target != before and min(before, now) <= target <= max(before, now)

    def _draw(self, a: Action, bitmap: int, row: int, at: Vec2 | None = None,
              flip: bool = False) -> None:
        """Draw ``bitmap`` this loop, centred on ``at`` (default the action)."""
        a.state.setdefault("sprites", []).append({"bitmap": bitmap, "at": at or a.pos,
                                                  "row": row, "flip": flip})

    def _draw_screen(self, a: Action, bitmap: int, x: int, y: int) -> None:
        """Draw ``bitmap`` at a fixed screen position this loop."""
        a.state.setdefault("sprites", []).append({"bitmap": bitmap, "screen": (x, y),
                                                  "flip": False})

    def _frames(self) -> int:
        """The Spectrum's frame counter, low two bytes."""
        return int(self.world.clock * FRAMES_PER_SECOND) & 0xFFFF

    def _trap(self, warded: bool = False) -> None:
        """Catch the hero (the original sets $E003 to 0x14, or 0x0A when he
        carries the ward)."""
        self.bus.publish(HeroTrapped(warded))

    def _say(self, text: str) -> None:
        """A warning in the status panel, with its beep (0x89AF)."""
        if text:
            self.bus.publish(Message(text))
        self.bus.publish(Sound("warning"))

    def _arm(self, wanted: int, gift: str | None = None) -> None:
        """Wait for a drop ($E007-$E009)."""
        w = self.world
        w.wanted, w.wanted_gift, w.wanted_matched, w.dropped_other = wanted, gift, False, False

    def _disarm(self) -> None:
        """Stop waiting for a drop."""
        self.world.wanted, self.world.wanted_gift = 0, None

    # ------------------------------------------------------------ scenery
    def _oracle(self, a: Action) -> None:
        """The oracle's eyes: open 48 loops, shut 2 (0x8D50)."""
        s = a.state
        s.setdefault("bitmap", 0xC6)
        timer = s.get("timer", 0)
        if timer:
            timer -= 1
            if timer == 0:
                s["bitmap"], timer = (0xC7, 2) if s["bitmap"] == 0xC6 else (0xC6, 0x30)
        else:
            s["bitmap"], timer = 0xC6, 0x30
        s["timer"] = timer
        if self._cam(a) & 1:
            return
        d = self._dist(a)
        if d < NEAR:
            self._draw(a, s["bitmap"], 0x23)
        elif d >= NEAR + LINGER:
            self._forget(a)

    def _weed(self, a: Action) -> None:
        """The Olc weed (0x7A64): bitmaps 0x5F (shut) to 0x64 (open)."""
        s = a.state
        if self._cam(a) & 1:
            self._forget(a)
            return
        d = self._dist(a)
        if d > NEAR:
            self._forget(a)
            return
        if d == NEAR:
            return
        bitmap = s.get("bitmap", 0x5F)
        target = 0x64 if self._frames() & 0x3FFF < 0x2004 else 0x5F
        if not (bitmap == 0x5F and d < 8):       # shut and close by: it stays shut
            if not s.get("seen"):
                bitmap = target
            elif bitmap != target:
                bitmap += 1 if target > bitmap else -1
        if self.world.hero.trap == 0 and bitmap != 0x5F and self._reached_distance(a, 5):
            self._trap()
        s["bitmap"], s["seen"] = bitmap, True
        self._draw(a, bitmap, 0x10 if bitmap < 0x61 else 0x18 if bitmap < 0x63 else 0x20)

    def _face(self, a: Action) -> None:
        """A face in the rocks (0x88C7): it shows for about a second in
        every ten, and close by catches a hero without a ``book``."""
        if self._cam(a) & 1:
            self._forget(a)
            return
        d = self._dist(a)
        if d > NEAR:
            self._forget(a)
            return
        frames = self._frames()
        if d == NEAR or frames & 0x100 or frames & 0xFF >= 0x33:
            return
        self._draw(a, a.data["bitmap"], 0)
        if d < 5 and "book" not in self.world.carried_tags() and self.world.hero.trap == 0:
            self._trap()

    def _waterfall(self, a: Action) -> None:
        """Falling water (0x6C83), seen looking east or west."""
        if not self._cam(a) & 1:
            self._forget(a)
            return
        d = self._dist(a, axis=0)
        if d > NEAR:
            self._forget(a)
            return
        if d == NEAR:
            return
        a.state["flip"] = not a.state.get("flip", False)
        self._draw(a, 0x54, 8, flip=a.state["flip"] != a.data.get("flip", False))

    def _treasure(self, a: Action) -> None:
        """A place to dig (0xF395). The last thing picked up must be a
        tool; dropping it there hands over the treasure instead."""
        w, s = self.world, a.state
        if s.get("armed") and w.wanted_matched:     # dug up
            self._disarm()
            s.clear()
            self._say(a.data.get("say", ""))
            return
        gift = w.items.get(a.data["gives"])
        if not self._cam(a) & 1 or gift is None or gift.pos or gift.holder:
            self._forget(a)
            return
        d = self._dist(a, axis=0)
        if d >= NEAR:
            self._forget(a)
            return
        if s.get("armed"):
            self._disarm()
            s["armed"] = False
        if d < 5 and w.hero.pockets:
            last = w.items[w.hero.pockets[-1]]
            if "tool" in last.tags and last.gfx is not None:
                self._arm(last.gfx, gift.id)
                s["armed"] = True

    def _seal(self, a: Action) -> None:
        """The Altar of the Seal (0x8DB6), seen looking north."""
        if self._cam(a) != 0:
            self._forget(a)
            return
        if all(not st["gfx"] for st in a.data["stamps"]):
            self._say(a.data.get("say", ""))
            self.bus.publish(QuestCompleted(MAIN_QUEST))
            return
        self._stamp_drops(a, axis=1)

    def _tablet(self, a: Action) -> None:
        """The tablet of Lon Liath (0x8DFC), seen looking west."""
        if self._cam(a) != 3:
            self._forget(a)
            return
        self._stamp_drops(a, axis=0)

    def _stamp_drops(self, a: Action, axis: int) -> None:
        """Within 7 units, watch drops; an object on the list is marked off
        and its letter stamped into the picture (0x8E22)."""
        w, s = self.world, a.state
        d = self._dist(a, axis)
        if d >= NEAR:
            self._forget(a)
            return
        if not s.get("armed"):
            if d < 7:
                self._arm(WANT_ANY)
                s["armed"] = True
            return
        if w.dropped_other:
            w.dropped_other = False
            dropped = w.items.get(w.last_dropped or "")
            for st in a.data["stamps"]:
                if dropped is not None and st["gfx"] and st["gfx"] == dropped.gfx:
                    st["gfx"] = 0
                    if st["letter"]:
                        w.stamps.setdefault(a.data["bitmap"], []).append(
                            (st["letter"], st["offset"]))
                    break
        if d >= 7:
            self._disarm()
            s["armed"] = False

    # ------------------------------------------------------------ the Nathair
    def _nathair(self, a: Action) -> None:
        """The Nathair (0x7834): a serpent that wakes when the hero comes
        within 33 units along its road, unless the torc cloaks him, and
        then lashes two coils 3 units either side of it."""
        w, s = self.world, a.state
        d = self._dist(a)
        if not s.get("awake"):
            s["bitmap"] = 0x1E
            if d < 0x21 and not w.hero_cloaked():
                s.update(awake=True, bitmap=0x1D, timer=0x30, head=_Anim(), coils=[_Anim(), _Anim()])
                self._say(a.data.get("say", ""))
        else:
            s["timer"] -= 1
            if s["timer"] == 0:
                s["bitmap"], s["timer"] = (0x1D, 0x30) if s["bitmap"] == 0x1E else (0x1E, 2)
        if d >= 0x27:
            if d > 0x27:
                self._forget(a)
            return
        cam = self._cam(a)
        if cam == 2:
            self._draw(a, s["bitmap"], 8)
        if s.get("awake"):
            self._nathair_head(a, cam)
            for side, coil in zip((-3, 3), s["coils"], strict=True):
                self._nathair_coil(a, coil, a.point(side), cam)

    def _nathair_head(self, a: Action, cam: int) -> None:
        """The head rears up and down (0x792F)."""
        head: _Anim = a.state["head"]
        head.step(HEAD_FRAMES, rest=0x18)
        if self._dist(a) < 0x21 and cam == 2:
            self._draw(a, head.bitmap, 0x28)

    def _nathair_coil(self, a: Action, coil: _Anim, at: Vec2, cam: int) -> None:
        """A coil thrashes (0x798F); within 3 units it kills."""
        coil.step(COIL_FRAMES, rest=0x40)
        d = self._dist(a, at=at)
        if d < 3 and self.world.hero.trap == 0 and not self.world.hero.busy:
            self.bus.publish(HeroCaught(a.id))
        if d < NEAR and not cam & 1:
            row = 0x1F if coil.frame < 7 else 0x27 if coil.frame < 8 else 0x2F
            self._draw(a, coil.bitmap, row, at=at)

    # ------------------------------------------------------------ caves
    def _wight(self, a: Action) -> None:
        """The cave wight (0x87BF). Asleep it is not drawn. Waking it rises
        out of the ashes (0xBF-0xC3), then watches (0xBC, blinking 0xBD);
        when the hero dies or wards it off it sinks back and is gone."""
        w, s = self.world, a.state
        state = s.get("state", 0)
        if state == 0:
            if not self._hero_at(a, a.data["wakes"]):
                return
            state, bitmap = 1, 0xBF
        elif state == 4:
            return                                  # sunk: gone until next time
        else:
            bitmap = s["bitmap"]
            if state == 1:
                bitmap += 1
                if bitmap >= 0xC4:
                    state, bitmap, s["timer"] = 2, 0xBC, 0x12
            elif state == 2:
                s["timer"] -= 1
                if s["timer"] == 0:
                    bitmap, s["timer"] = (0xBC, 0x12) if bitmap != 0xBC else (0xBD, 1)
            else:                                   # 3: sinking
                bitmap -= 1
                if bitmap == 0xBE:
                    s.update(state=4, bitmap=0)
                    return
            if state in (1, 2) and (w.hero.dead_for > 0 or w.hero.trap == WARD_END):
                state, bitmap = 3, 0xC3             # he died, or warded it off
        s.update(state=state, bitmap=bitmap)
        self._wight_spark(a)
        if self._cam(a) & 1:
            return
        self._draw(a, bitmap, 0x10 if bitmap >= 0xC2 else 0x18 if bitmap >= 0xC1
                   else 0x20 if bitmap >= 0xBF else 0)
        if w.hero.trap == 0 and not w.hero.busy and self._hero_at(a, a.data["bars"]):
            warded = any(i.gfx == a.data["ward_gfx"] for i in w.carried())
            self._trap(warded)
            s["spark"] = {"at": 2, "back": warded}

    def _wight_spark(self, a: Action) -> None:
        """What the wight throws when it catches the hero (0x8D11): it flies
        from 2 to 12 units past the ashes; warded off, it comes back."""
        spark = a.state.get("spark")
        if not spark:
            return
        if spark.get("returning"):
            spark["at"] -= 2
            if spark["at"] <= 2:
                a.state.pop("spark")
                return
        else:
            spark["at"] += 2
            if spark["at"] >= 12:
                if not spark["back"]:
                    a.state.pop("spark")
                    return
                spark.update(at=8, returning=True)
        if not self._cam(a) & 1:
            self._draw(a, 0x30, 0x18, at=a.point(spark["at"]))

    def _cave_face(self, a: Action) -> None:
        """Cernos or Dhomnuil (0x6A61): named on entering, the face speaks
        when the hero comes up (0x84): asks for its object, or greets him
        if the trade is done; then waits for the drop."""
        w, s, say = self.world, a.state, a.data["say"]
        state = s.get("state", 0)
        if state == 0:
            if not s.get("named"):
                s["named"] = True
                self._say(say["name"])
            if self._hero_at(a, a.pos.to_list()):
                s.update(state=1, timer=0x14, eyes=(0xE4, 0x30), talk=None)
                self.bus.publish(Sound("talk"))
            return
        self._cave_face_draw(a)
        s["timer"] -= 1
        if state == 1:
            if s["timer"]:
                return
            gift = w.items.get(a.data["gives"])
            if gift is not None and not gift.pos and not gift.holder:
                self._arm(a.data["wants_gfx"], gift.id)
                s.update(state=2, armed=True)
                self._talk(a, say["ask"])
            else:
                s["state"] = 4
                self._talk(a, say["greet"])
            return
        if s["timer"] == 0:
            self._talk(a, "")
        if state == 2:
            if w.wanted_matched:
                self._disarm()
                s.update(state=4, armed=False)
                self._talk(a, say["thanks"])
            elif w.dropped_other:
                w.dropped_other = False
                self._talk(a, say["wrong"])

    def _talk(self, a: Action, text: str) -> None:
        """The face says ``text``: the mouth moves for three rounds and the
        words stay 200 loops (0x6C2F)."""
        a.state.update(timer=0xC8, talk=[3, 4, 0])
        if text:
            self.bus.publish(Message(text))

    def _cave_face_draw(self, a: Action) -> None:
        """The face fills the sky: the head, blinking eyes, a moving mouth."""
        s = a.state
        self._draw_screen(a, 0xE0, 0x68, 0)
        eyes, timer = s["eyes"]
        timer -= 1
        if timer == 0:
            eyes, timer = (0xE1, 2) if eyes == 0xE4 else (0xE4, 0x30)
        s["eyes"] = (eyes, timer)
        self._draw_screen(a, eyes, 0x68, 0x10)
        talk, frame = s.get("talk"), 0
        if talk:
            rounds, wait, frame = talk
            if rounds:
                wait -= 1
                if wait == 0:
                    wait, frame = 2, frame + 1
                    if frame == 10:
                        frame, rounds = 0, rounds - 1
            s["talk"] = [rounds, wait, frame]
        self._draw_screen(a, MOUTH_FRAMES[frame], 0x70, 0x28)


HEAD_FRAMES = (0x1C, 0x1B, 0x1A, 0x1B, 0x1A, 0x1B, 0x1C)           # 0x7928
COIL_FRAMES = (0xBF, 0xC0, 0xC1, 0xBE, 0xC3, 0xC2, 0xC1, 0xC0, 0xBF)  # 0x7985
MOUTH_FRAMES = (0xE2, 0xE5, 0xE3, 0xE2, 0xE6, 0xE5, 0xE2, 0xE3, 0xE6, 0xE3)  # 0x6A37


class _Anim:
    """A sequence of bitmaps a frame a loop, then a rest (the Nathair's
    head and coils)."""

    def __init__(self) -> None:
        """Start at the first frame, due next loop."""
        self.frame, self.timer, self.bitmap = 0, 1, 0

    def step(self, frames: tuple[int, ...], rest: int) -> None:
        """One loop: show the next frame, or rest after the last."""
        self.timer -= 1
        if self.timer:
            return
        if self.frame == len(frames):
            self.frame, self.timer = 0, rest
            return
        self.bitmap = frames[self.frame]
        self.frame += 1
        self.timer = 1
