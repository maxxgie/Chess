"""Offline audio system: synthesized WAV sounds played via QtMultimedia.

Sounds are generated with pure-Python math (no numpy dependency needed) to
self-contained WAV files in the user's data directory, then played through
``QSoundEffect`` so the UI never blocks. If audio devices are unavailable the
system degrades gracefully to a no-op.
"""

from __future__ import annotations

import logging
import math
import struct
import wave
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def _write_wave(path: Path, samples: list[float], sample_rate: int = 22050) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        data = b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples
        )
        w.writeframes(data)


def _envelope(n: int, attack: int = 20, release: int = 200) -> list[float]:
    env: list[float] = []
    for i in range(n):
        if i < attack:
            env.append(i / max(1, attack))
        elif i > n - release:
            env.append(max(0.0, (n - i) / max(1, release)))
        else:
            env.append(1.0)
    return env


def _tone(
    freq_start: float,
    freq_end: float,
    duration: float,
    amplitude: float = 0.5,
    sample_rate: int = 22050,
) -> list[float]:
    n = int(duration * sample_rate)
    env = _envelope(n)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq = freq_start + (freq_end - freq_start) * t
        phase += 2 * math.pi * freq / sample_rate
        # Mix fundamental with a quiet harmonic for a softer "wooden" click
        sample = math.sin(phase) * 0.8 + math.sin(phase * 0.5) * 0.2
        out.append(sample * amplitude * env[i])
    return out


def _silence(duration: float, sample_rate: int = 22050) -> list[float]:
    return [0.0] * int(duration * sample_rate)


def _concat(*parts: list[float]) -> list[float]:
    out: list[float] = []
    for p in parts:
        out.extend(p)
    return out


def _chord(freqs: list[float], duration: float, amplitude: float = 0.4) -> list[float]:
    sample_rate = 22050
    n = int(duration * sample_rate)
    env = _envelope(n, attack=10, release=int(n * 0.6))
    out: list[float] = []
    for i in range(n):
        s = sum(math.sin(2 * math.pi * f * i / sample_rate) for f in freqs) / len(freqs)
        out.append(s * amplitude * env[i])
    return out


SOUND_DEFINITIONS: dict[str, list[float]] = {
    "move": _tone(260, 170, 0.07, 0.45),
    "capture": _concat(_tone(180, 90, 0.05, 0.65), _tone(420, 260, 0.05, 0.35)),
    "check": _concat(_tone(700, 900, 0.08, 0.4), _tone(900, 1100, 0.1, 0.35)),
    "checkmate": _chord([523.25, 659.25, 783.99], 0.5, 0.5),
    "promotion": _concat(_tone(520, 1040, 0.12, 0.45), _tone(780, 1560, 0.12, 0.35)),
    "start": _chord([392.0, 523.25, 659.25], 0.28, 0.35),
    "end": _concat(_tone(440, 330, 0.16, 0.4), _tone(330, 220, 0.24, 0.4)),
    "undo": _tone(330, 220, 0.08, 0.35),
    "redo": _tone(220, 330, 0.08, 0.35),
    "notification": _concat(
        _tone(880, 880, 0.06, 0.3), _silence(0.04), _tone(988, 988, 0.08, 0.3)
    ),
    "illegal": _tone(140, 110, 0.12, 0.4),
    "select": _tone(600, 600, 0.025, 0.15),
}


class AudioManager:
    """Generates and plays synthesized sound effects."""

    def __init__(self, data_dir: str | Path, enabled: bool = True) -> None:
        self.data_dir = Path(data_dir)
        self.sound_dir = self.data_dir / "sounds"
        self.sound_dir.mkdir(parents=True, exist_ok=True)
        self.enabled = enabled
        self._effects: dict[str, Any] = {}
        self._paths: dict[str, Path] = {}
        self._qt_ready = False
        self._generate_all()

    def _generate_all(self) -> None:
        for name, samples in SOUND_DEFINITIONS.items():
            path = self.sound_dir / f"{name}.wav"
            self._paths[name] = path
            if not path.exists() or path.stat().st_size < 100:
                try:
                    _write_wave(path, samples)
                except OSError:
                    log.warning("Could not write sound %s", name, exc_info=True)

    def _ensure_qt(self) -> bool:
        if self._qt_ready:
            return True
        try:
            from PySide6 import QtCore, QtMultimedia

            self._QtCore = QtCore
            self._QtMultimedia = QtMultimedia
            self._qt_ready = True
            return True
        except Exception:
            log.info("Audio backend unavailable; sounds disabled")
            return False

    def preload(self) -> None:
        if not self._ensure_qt():
            return
        for name, path in self._paths.items():
            if not path.exists():
                continue
            try:
                effect = self._QtMultimedia.QSoundEffect()
                effect.setSource(self._QtCore.QUrl.fromLocalFile(str(path)))
                effect.setVolume(0.6)
                self._effects[name] = effect
            except Exception:
                log.warning("Could not preload sound %s", name, exc_info=True)

    def play(self, event: str) -> None:
        if not self.enabled or event not in self._paths:
            return
        if not self._ensure_qt():
            return
        try:
            effect = self._effects.get(event)
            if effect is None:
                path = self._paths[event]
                if not path.exists():
                    return
                effect = self._QtMultimedia.QSoundEffect()
                effect.setSource(self._QtCore.QUrl.fromLocalFile(str(path)))
                effect.setVolume(0.6)
                self._effects[event] = effect
            effect.play()
        except Exception:
            log.debug("Sound playback failed", exc_info=True)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled

    def available_events(self) -> list[str]:
        return list(self._paths)
