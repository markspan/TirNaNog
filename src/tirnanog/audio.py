"""The original's beeper sounds.

The Spectrum original makes every sound with the ROM's BEEPER routine
(0x03B5): a square wave whose pitch is set by HL and whose length, in
cycles, by DE. The game beeps on a warning such as "sidhe!" (0x89BC, via
DisplayWarning 0x89AF), when the hero picks something up (0x7E82) and
when he drops it (0x7E95), when he dies (0x6937), when a new location's
name is printed (0x6256) and when a cave face starts to speak (0x6AB0).
:class:`Beeper` plays the same tones for the matching events; other
systems ask for one by name with :class:`~tirnanog.events.Sound`.

Sound is optional: without an audio device the game stays silent.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass

import pygame

from .config import DEFAULT, Audio
from .events import EventBus, ItemDropped, ItemPicked, SidheWarning, Sound

ROM_CLOCK = 437_500         # the ROM BEEPER's timing constant (3.5 MHz / 8)
ROM_OVERHEAD = 30.125       # T-state overhead of its loop, in HL units


@dataclass(frozen=True)
class Beep:
    """One call of the ROM BEEPER: ``hl`` sets the pitch, ``de`` the
    number of cycles."""

    hl: int
    de: int

    @property
    def frequency(self) -> float:
        """Pitch in Hz (the ROM manual: HL = 437500 / f - 30.125)."""
        return ROM_CLOCK / (self.hl + ROM_OVERHEAD)

    @property
    def duration(self) -> float:
        """Length in seconds (DE = f * t)."""
        return self.de / self.frequency


#: The original's beeps, by what they announce.
WARNING = Beep(0x02BC, 5)       # about 600 Hz for 5 cycles (0x89BC)
PICK_UP = Beep(0x0320, 5)       # about 530 Hz (0x7E82)
DROP = Beep(0x0190, 5)          # about 1 kHz (0x7E95)
DEATH = Beep(0x00FA, 10)        # about 1.6 kHz (0x6937)
LOCATION = Beep(0x015E, 10)     # about 1.2 kHz (0x6256)
TALK = Beep(0x0154, 5)          # about 1.2 kHz (0x6AB0)

#: Beeps by the name a :class:`~tirnanog.events.Sound` event gives.
BEEPS = {"warning": WARNING, "pick_up": PICK_UP, "drop": DROP, "death": DEATH,
         "location": LOCATION, "talk": TALK}


def square_wave(beep: Beep, rate: int, channels: int, volume: float) -> array:
    """Signed 16-bit samples of ``beep`` at ``rate`` Hz, interleaved for
    ``channels`` channels."""
    amplitude = int(32767 * max(0.0, min(1.0, volume)))
    half = rate / beep.frequency / 2            # samples per half cycle
    count = max(1, round(beep.duration * rate))
    samples = array("h")
    for i in range(count):
        level = amplitude if int(i / half) % 2 == 0 else -amplitude
        samples.extend([level] * channels)
    return samples


class Beeper:
    """Plays the original's beeps for game events."""

    def __init__(self, bus: EventBus, settings: Audio = DEFAULT.audio) -> None:
        """Listen on ``bus``; silent if sound is off or no device opens."""
        self.sounds: dict[Beep, pygame.mixer.Sound] = {}
        mixer = self._open(settings) if settings.enabled else None
        if mixer is None:
            return
        rate, _, channels = mixer
        for beep in BEEPS.values():
            wave = square_wave(beep, rate, channels, settings.volume)
            self.sounds[beep] = pygame.mixer.Sound(buffer=wave.tobytes())
        bus.subscribe(Sound, lambda ev: self.play(BEEPS[ev.name]) if ev.name in BEEPS else None)
        bus.subscribe(SidheWarning, lambda _: self.play(WARNING))
        bus.subscribe(ItemPicked, lambda _: self.play(PICK_UP))
        bus.subscribe(ItemDropped, lambda _: self.play(DROP))

    @staticmethod
    def _open(settings: Audio) -> tuple[int, int, int] | None:
        """Open the mixer for signed 16-bit samples; its (rate, format,
        channels), or None if impossible."""
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init(settings.sample_rate, -16, 1)
            mixer = pygame.mixer.get_init()
            return mixer if mixer is not None and mixer[1] == -16 else None
        except pygame.error:
            return None

    def play(self, beep: Beep) -> None:
        """Sound ``beep`` now, if sound is available."""
        sound = self.sounds.get(beep)
        if sound is not None:
            sound.play()
