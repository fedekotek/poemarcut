"""Generate PoEMarcut's sound cues (run once; the WAV files are committed next to this script).

Standard library only: ``python assets/sounds/make_sounds.py``. Every sound is a few sine partials under a
smooth envelope (raised-cosine fade in and out, so there are no clicks at the edges), 44.1 kHz 16-bit mono.

- tick.wav (F1 copied): a light, high click.
- tock.wav (F3 repriced): a slightly lower, rounder click.
- alert.wav (warning or error): a low double tone, the second a step lower.
"""

import math
import struct
import wave
from pathlib import Path

RATE = 44100
HERE = Path(__file__).resolve().parent


def fade(i: int, n: int, attack: int, release: int) -> float:
    """Return the raised-cosine edge envelope for sample i of n.

    Args:
        i (int): Sample index.
        n (int): Number of samples.
        attack (int): Fade-in length in samples.
        release (int): Fade-out length in samples.

    Returns:
        float: 0..1.

    """
    if i < attack:
        return 0.5 - 0.5 * math.cos(math.pi * i / attack)
    if i >= n - release:
        return 0.5 - 0.5 * math.cos(math.pi * (n - 1 - i) / release)
    return 1.0


def click(freq: float, ms: float, decay_ms: float, level: float, partials: tuple[tuple[float, float], ...]) -> list[float]:
    """Return a short decaying click.

    Args:
        freq (float): Base frequency in Hz.
        ms (float): Length in milliseconds.
        decay_ms (float): Exponential decay time constant in milliseconds.
        level (float): Peak level, 0..1.
        partials (tuple[tuple[float, float], ...]): (frequency multiple, relative level) pairs.

    Returns:
        list[float]: Samples, -1..1.

    """
    n = int(RATE * ms / 1000)
    total = sum(a for _m, a in partials)
    out = []
    for i in range(n):
        t = i / RATE
        tone = sum(a * math.sin(2 * math.pi * freq * m * t) for m, a in partials) / total
        env = math.exp(-t * 1000 / decay_ms) * fade(i, n, int(RATE * 0.0015), int(RATE * 0.006))
        out.append(level * env * tone)
    return out


def tone(freq: float, ms: float, level: float) -> list[float]:
    """Return a soft tone with a little overtone so it carries on small speakers.

    Args:
        freq (float): Frequency in Hz.
        ms (float): Length in milliseconds.
        level (float): Peak level, 0..1.

    Returns:
        list[float]: Samples, -1..1.

    """
    n = int(RATE * ms / 1000)
    partials = ((1, 1.0), (2, 0.35), (3, 0.12))
    total = sum(a for _m, a in partials)
    out = []
    for i in range(n):
        t = i / RATE
        s = sum(a * math.sin(2 * math.pi * freq * m * t) for m, a in partials) / total
        out.append(level * s * fade(i, n, int(RATE * 0.012), int(RATE * 0.035)))
    return out


def silence(ms: float) -> list[float]:
    """Return silence.

    Args:
        ms (float): Length in milliseconds.

    Returns:
        list[float]: Zero samples.

    """
    return [0.0] * int(RATE * ms / 1000)


def write(name: str, samples: list[float]) -> None:
    """Write samples as a 16-bit mono WAV file next to this script.

    Args:
        name (str): File name.
        samples (list[float]): Samples, -1..1.

    Returns:
        None

    """
    frames = b"".join(struct.pack("<h", round(max(-1.0, min(1.0, s)) * 32767)) for s in samples)
    with wave.open(str(HERE / name), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(frames)


def main() -> None:
    """Write all the sounds.

    Returns:
        None

    """
    write("tick.wav", click(1900, 45, 9, 0.30, ((1, 1.0), (2, 0.25))))
    write("tock.wav", click(1150, 70, 15, 0.36, ((1, 1.0), (2, 0.3), (3, 0.08))))
    write("alert.wav", [*tone(330, 95, 0.36), *silence(55), *tone(262, 120, 0.36)])


if __name__ == "__main__":
    main()
