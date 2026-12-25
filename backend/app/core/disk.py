"""The free room of the disk the temporary files are on. In a container it is the disk
of docker, and on a server that is the one disk of everything: of the database and of
the storage too.

Under ``LEAST`` no new file is taken. A file on its way lies on it twice for a moment:
in the temporary directory, and in the storage that is writing it. Whoever asks counts
the first (``coming``); the second is covered by ``LEAST`` itself."""

import logging
import shutil
import tempfile

LEAST = 10 * 2**30

logger = logging.getLogger(__name__)


def free() -> int | None:
    """In bytes; ``None`` -- the system does not say."""
    try:
        return shutil.disk_usage(tempfile.gettempdir()).free
    except OSError:
        logger.warning(
            "how much of the disk is free is not known",
            exc_info=True,
            extra={"event": "disk.unknown"},
        )
        return None


def is_low(coming: int = 0) -> bool:
    """Is it no time for a new file, when ``coming`` bytes are on their way already. Not
    known is no refusal: the administrator is told (``said``)."""
    there = free()
    return there is not None and there - coming < LEAST


def said() -> list[str]:
    """What the administrator is told, for ``warnings`` of ``/health``."""
    there = free()
    if there is None:
        return ["How much of the disk is free is not known: files are taken blindly."]
    if there < LEAST:
        return [
            f"Under {LEAST // 2**30} GB of the disk is free ({there / 2**30:.1f} GB): "
            "no new music is taken. Everything else works."
        ]
    return []
