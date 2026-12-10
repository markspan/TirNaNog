"""Tunable parameters, grouped by concern and passed to the systems.

Every number that shapes how the game plays or looks lives here, in a
frozen dataclass per concern. :class:`Settings` bundles them; the game
uses :data:`DEFAULT` unless it is handed another one, so a variant (a
faster hero, a gentler Sidhe, a bigger window) is one ``replace`` call::

    from dataclasses import replace
    from tirnanog.config import DEFAULT

    easy = replace(DEFAULT, sidhe=replace(DEFAULT.sidhe, vanish_time=10.0))
    Simulation(world, settings=easy)

Facts about the original game (memory addresses, its screen layout) are
not tunables; they live as named constants next to the code that uses
them.

Units: lengths are world units (one world unit is 8 of the original's
map units), times are seconds, speeds are world units per second.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

ORIGINAL_SPEED = 12.5 / 8
"""The original hero's walking speed: a map unit every game loop of 4 TV
frames, 12.5 map units a second (measured under emulation)."""


@dataclass(frozen=True)
class Display:
    """The window. The game draws on a Spectrum-sized canvas and scales it
    up by a whole number so the pixels stay crisp."""

    width: int = 256            # logical canvas, the Spectrum's resolution
    height: int = 192
    scale: int = 4              # window size = canvas size * scale
    fps: int = 50               # PAL frame rate, as on the original; one game step a frame
    max_catch_up: float = 0.25  # seconds of game a slow frame may make up at most
    title: str = "Tir Na Nog (remake)"
    play_height: int = 136      # rows above the status panel


@dataclass(frozen=True)
class MapWindow:
    """The live map window (key M, ``render.mapview``)."""

    width: int = 720            # initial window size, pixels (it can be resized)
    height: int = 720
    title: str = "Tir Na Nog: map"
    gap: int = 8                # pixels between the game window and the map beside it
    margin: int = 16            # pixels around the place shown
    max_scale: float = 16.0     # pixels per world unit at most, so a small cave stays small
    road_width: float = 0.25    # world units, at least one pixel
    door_length: int = 6        # pixels, at least
    hero_size: int = 9          # pixels from the hero's centre to his tip
    label_scale: int = 2        # area names at this multiple of the game font
    reveal_all: bool = False    # the whole map, not only what the hero has seen
    show_items: bool = False    # objects lying about (gives puzzles away)
    show_creatures: bool = False


@dataclass(frozen=True)
class Audio:
    """The beeper sounds (``audio.Beeper``)."""

    enabled: bool = True
    volume: float = 0.25        # 0..1 of full scale
    sample_rate: int = 44100    # used if the mixer is not open yet


@dataclass(frozen=True)
class Perspective:
    """The fallback perspective renderer, used for maps without the
    original art (see ``render.perspective``)."""

    px_per_unit: float = 24.0   # horizontal pixels per world unit on the hero's road
    view_depth: float = 10.0    # how far beyond the road scenery is still drawn
    near_depth: float = -0.8    # how far in front of the road (negative depth)
    focal: float = 3.0          # perspective strength; larger is flatter
    horizon_y: int = 70         # canvas row where the ground meets the sky
    path_y: int = 120           # canvas row the hero walks on


@dataclass(frozen=True)
class HeroRules:
    """How the hero moves, carries and recovers."""

    speed: float = 2 * ORIGINAL_SPEED   # twice the original, Mark's choice
    reach: float = 0.9          # radius for picking up and thrusting
    pockets: int = 4            # the original's carrying limit
    shade_regen: float = 0.02   # shade regained per second (full shade is 1.0)
    thrust_time: float = 5 * 4 / 50   # a thrust lasts 5 game loops (0x68DF)
    junction_snap: float = 0.4  # rotating snaps onto a node this close


@dataclass(frozen=True)
class CreatureRules:
    """Ordinary creatures of hand-made maps (the original's Sidhe follow
    :class:`SidheRules` instead)."""

    speed: float = 1.6
    sight: float = 5.0          # how far along a road they see the hero
    flee_factor: float = 1.3    # speed multiplier while daunted
    daunt_time: float = 6.0     # how long a struck creature keeps away
    attack_cooldown: float = 1.2
    hit_damage: float = 0.25    # shade lost per blow
    stop_gap: float = 0.6       # hostile creatures stop this far from the hero
    guard_gap: float = 0.8      # a guard bars the way this far ahead of it
    trade_reach: float = 1.35   # how close a wanted item must be dropped


@dataclass(frozen=True)
class SidheRules:
    """The original's Sidhe (code at 0x82F6..0x85E0, documented in
    docs/reverse-engineering.md). Distances come from the original's map
    units divided by 8."""

    speed_ratio: float = 0.5    # a step every other game loop, the hero one a loop
    warn_distance: float = 20 / 8      # "sidhe!" within this on both axes
    touch_distance: float = 6 / 8      # closer than this on both axes kills
    thrust_reach: float = 8 / 8        # the thrust lands this far ahead ...
    thrust_window: float = 3 / 8       # ... give or take this much
    thrust_power: int = 2       # carried weapon power needed (attr & 3, summed)
    vanish_time: float = 4.8    # 30 Sidhe steps = 60 game loops of 4 TV frames


@dataclass(frozen=True)
class EloRules:
    """The rated combat model (``systems.combat.RpgModel``) and the
    fixed-odds one (``ClassicModel``) for ordinary creatures."""

    k: float = 32.0             # rating gained for an even win is k / 2
    loss_factor: float = 0.0    # 0: experience never decays
    min_rating: float = 600.0
    attack_points: float = 50.0     # rating points per point of weapon attack
    defence_points: float = 40.0    # rating points per point of carried defence
    classic_strength: float = 250.0  # classic model: rating per point of strength


@dataclass(frozen=True)
class EditorSettings:
    """The level editor (``level_editor``): its window, the map view and
    the sizes of what it lays out for you."""

    width: int = 1440           # window, pixels
    height: int = 880
    fps: int = 60
    palette_width: int = 128    # tool buttons on the left
    panel_width: int = 360      # properties and problems on the right
    font_size: int = 16
    zoom: float = 24.0          # pixels per world unit when a map opens
    min_zoom: float = 0.25
    max_zoom: float = 200.0
    zoom_step: float = 1.2      # per mouse-wheel notch
    grid_steps: tuple[float, ...] = (1.0, 0.5, 0.125)   # snap choices (G cycles)
    pick_radius: int = 9        # pixels: how close a click must be to pick a thing
    road_snap: float = 1.0      # things placed this near a road go onto it
    cave_length: float = 13.0   # the road of a new one-room cave
    interior_size: tuple[float, float] = (32.0, 24.0)   # a new interior area
    room_margin: float = 1.0    # region border around a room's road
    room_gap: float = 8.0       # between rooms in the strip of subspaces
    strip_gap: float = 40.0     # from the bottom of the map to that strip
    undo_depth: int = 200


@dataclass(frozen=True)
class Settings:
    """Everything tunable, one section per concern."""

    display: Display = field(default_factory=Display)
    audio: Audio = field(default_factory=Audio)
    map_window: MapWindow = field(default_factory=MapWindow)
    perspective: Perspective = field(default_factory=Perspective)
    hero: HeroRules = field(default_factory=HeroRules)
    creatures: CreatureRules = field(default_factory=CreatureRules)
    sidhe: SidheRules = field(default_factory=SidheRules)
    elo: EloRules = field(default_factory=EloRules)
    editor: EditorSettings = field(default_factory=EditorSettings)
    message_time: float = 4.0   # how long a status-panel message stays
    loop_time: float = 4 / 50   # the original's game loop: every 4 TV frames
    respawn_time: float = 4.8   # a dead hero lies 60 loops before he reforms (0x6913)

    @property
    def sidhe_speed(self) -> float:
        """The Sidhe's walking speed, tied to the hero's as in the original."""
        return self.hero.speed * self.sidhe.speed_ratio


DEFAULT = Settings()
"""The settings the game plays with."""

ORIGINAL_TIMING = replace(DEFAULT, hero=replace(DEFAULT.hero, speed=ORIGINAL_SPEED))
""":data:`DEFAULT` with the original's walking speed: a map unit a game
loop, the timing the original's per-loop tests were written for."""
