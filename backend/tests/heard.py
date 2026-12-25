"""Music of the tests that is heard: made on the way by the ``ffmpeg`` of the package,
and nobody's. ``sounds.py`` has files that only look like music."""

import subprocess
from functools import cache

from app.music.measure import ffmpeg

ENCODERS = {
    "mp3": ("-c:a", "libmp3lame", "-f", "mp3"),
    "aac": ("-c:a", "aac", "-f", "adts"),
    "flac": ("-c:a", "flac", "-f", "flac"),
    "wav": ("-f", "wav"),
    "ogg": ("-c:a", "libvorbis", "-f", "ogg"),
    "opus": ("-c:a", "libopus", "-f", "ogg"),
    # A file of its own, not a stream: the index needs a place to go back to.
    "m4a": ("-c:a", "aac", "-movflags", "empty_moov", "-f", "ipod"),
}


@cache
def heard(
    kind: str = "flac",
    seconds: float = 6,
    *,
    lead: float = 0,
    tail: float = 0,
    volume: str = "0dB",
    pitch: int = 440,
    tags: tuple[str, ...] = (),
) -> bytes:
    """``seconds`` of one note between ``lead`` and ``tail`` of silence; ``tags`` are
    ``name=value``. Another ``pitch`` is another file."""
    note = (
        f"sine=frequency={pitch}:sample_rate=48000:duration={seconds},"
        f"volume={volume},adelay={int(lead * 1000)},apad=pad_dur={tail}"
    )
    said = [part for each in tags for part in ("-metadata", each)]
    command = [ffmpeg(), "-v", "error", "-f", "lavfi", "-i", note]
    done = subprocess.run(
        [*command, *said, *ENCODERS[kind], "pipe:1"], check=True, capture_output=True
    )
    return done.stdout
