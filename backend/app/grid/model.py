"""The file of the model, and that it is the one: ``python -m app.grid.model`` when the
image is built, and once more when ``grid`` starts.

It is ``final0`` of beat_this, its weights as the authors published them
(``ORIGIN_SHA256``), made into a file for ``onnxruntime`` by ``ci/beat_model.py``. It
lies in the repository: a server is built with nobody's site asked.

LICENSE. The authors release the code and the weights under the MIT License
(``LICENSE.beat_this.txt``), and add that some of the recordings the model was taught on
are under full copyright or limited Creative Commons licenses, and that it is for the
user to judge whether this touches their case (README of CPJKU/beat_this@b95c8ab)."""

import hashlib
import sys
from pathlib import Path

from app.grid.beats import NoModelError

MODEL = Path(__file__).resolve().parent.parent.parent / "model" / "final0.onnx"
MODEL_SHA256 = "60191a68309b711cfb81c6de94d76cc6b379215ea09a4b1ad42cb6a350c3d7cb"
ORIGIN_SHA256 = "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"


def check(path: Path, sha256: str) -> None:
    try:
        with path.open("rb") as file:
            found = hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as error:
        raise NoModelError(f"the model is not read: {type(error).__name__}") from error
    if found != sha256:
        raise NoModelError("the file of the model is not the one of this version")


if __name__ == "__main__":
    try:
        check(MODEL, MODEL_SHA256)
    except NoModelError as wrong:
        sys.exit(str(wrong))
