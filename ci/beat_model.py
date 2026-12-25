"""The file of the model for ``onnxruntime``, of the weights the authors published, and
the numbers the tests hold us to:

    python ci/beat_model.py model <final0.ckpt> backend/model/final0.onnx
    python ci/beat_model.py tiny backend/tests/tiny.onnx
    python ci/beat_model.py numbers <final0.ckpt> <DJMUXES> backend/tests/grids.json

Run by hand, when the model or the measure is another; nothing of it runs in CI or on a
server. It wants what the product has not: ``beat-this==1.1.0``, ``torch==2.16.0``,
``torchaudio``, ``onnx``, ``onnxscript``, and all of ``backend/requirements-dev.lock``.

The weights are written in half precision, and are single again before anything is
computed. THE FILE IS NOT BELIEVED: it is asked beside the authors' own model, at every
length a piece may have, and is not written unless the answers are one. It is no form:
the older exporter of torch (``dynamo=False``), and the newer one while the turns of the
attention are cached, give a file that runs and answers something else.

``numbers`` asks the code of the show itself, server/grid.py of aivis-one/DJMUXES with
its own libraries, for the tunes of ``backend/tests/tunes.py``.

Afterwards: both sums ``model`` prints go into ``backend/app/grid/model.py``, and
``VERSION`` of ``judge.py`` is one more."""

import hashlib
import json
import os
import sys
from importlib import import_module
from pathlib import Path

os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # before the library is there

import numpy as np
import onnx
import onnxruntime
import torch
from beat_this.inference import load_model
from onnx import TensorProto, helper, numpy_helper

PIECE, BANDS = 1500, 128
LENGTHS = (1500, 1499, 777, 300, 62)
SAME = 0.05
"""So much may a logit differ; a beat is where one is over 0 and over those round it."""


class Asked(torch.nn.Module):
    """The model with its two answers in an order."""

    def __init__(self, model: torch.nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, spect: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        said = self.model(spect)
        return said["beat"], said["downbeat"]


def halved(model: onnx.ModelProto) -> onnx.ModelProto:
    """Every large weight in half precision, and a cast back beside it. Where a line of
    torch lies on this disk is not of the model: without it every run gives one file."""
    graph = model.graph
    for each in (model, graph, *graph.node, *graph.value_info, *graph.initializer):
        each.doc_string = ""
        del each.metadata_props[:]
    casts = []
    for each in graph.initializer:
        if each.data_type != TensorProto.FLOAT or np.prod(each.dims) < 1024:
            continue
        name, whole = each.name, numpy_helper.to_array(each)
        small = numpy_helper.from_array(whole.astype(np.float16), f"{name}.half")
        each.CopyFrom(small)
        to = {"to": TensorProto.FLOAT}
        casts.append(helper.make_node("Cast", [small.name], [name], **to))
    nodes = [*casts, *graph.node]
    del graph.node[:]
    graph.node.extend(nodes)
    onnx.checker.check_model(model)
    return model


def differs(theirs: Asked, path: Path) -> float:
    """The most any answer differs from the authors' own."""
    ours = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    chance, most = torch.Generator().manual_seed(21), 0.0
    for length in LENGTHS:
        # Loud and quiet by turns, as music is: a beat about twice a second.
        beat = 1 + torch.cos(torch.arange(length) * 2 * torch.pi / 25)[:, None]
        spect = (torch.rand(length, BANDS, generator=chance) * 2 + 2 * beat)[None]
        with torch.inference_mode():
            wanted = theirs(spect)
        answers = ours.run(None, {"spect": spect.numpy()})
        for one, other in zip(wanted, answers, strict=True):
            most = max(most, float(np.abs(one.numpy() - other).max()))
    return most


def model(weights: str, target: str) -> int:
    whole = load_model(weights)
    for part in whole.modules():
        if type(part).__name__ == "RotaryEmbedding":
            part.cache_if_possible = False
    asked, made = Asked(whole).eval(), Path(f"{target}.made")
    length = torch.export.Dim("length", min=16, max=PIECE)
    torch.onnx.export(
        asked,
        (torch.rand(1, PIECE, BANDS),),
        str(made),
        input_names=["spect"],
        output_names=["beat", "downbeat"],
        opset_version=18,
        dynamo=True,
        external_data=False,
        dynamic_shapes={"spect": {1: length}},
    )
    print("whole precision differs by", differs(asked, made))
    onnx.save(halved(onnx.load(str(made))), str(made))
    most = differs(asked, made)
    print("half precision differs by", most)
    if most > SAME:
        made.unlink()
        print("REFUSED: it does not answer as the authors' model")
        return 1
    made.replace(target)
    for name in (weights, target):
        print(hashlib.sha256(Path(name).read_bytes()).hexdigest(), name)
    return 0


def tiny(target: str) -> int:
    """One convolution: a beat where the low bands grow louder, a downbeat where the
    high ones do."""
    weights = np.zeros((2, BANDS, 3), np.float32)
    for row, first, end in ((0, 0, 8), (1, 100, 125)):
        weights[row, first:end, 1] = 1 / (end - first)
        weights[row, first:end, 0] = -1 / (end - first)
    nodes = [
        helper.make_node("Transpose", ["spect"], ["x"], perm=[0, 2, 1]),
        helper.make_node("Conv", ["x", "w", "b"], ["y"], pads=[1, 1]),
        helper.make_node("Split", ["y"], ["p", "q"], axis=1, num_outputs=2),
        helper.make_node("Squeeze", ["p", "ax"], ["beat"]),
        helper.make_node("Squeeze", ["q", "ax"], ["downbeat"]),
    ]

    def named(name: str, *shape: int) -> onnx.ValueInfoProto:
        return helper.make_tensor_value_info(name, TensorProto.FLOAT, [1, "t", *shape])

    constants = {
        "w": weights,
        "b": np.array([-0.6, -0.6], np.float32),
        "ax": np.array([1]),
    }
    graph = helper.make_graph(
        nodes,
        "tiny",
        [named("spect", BANDS)],
        [named("beat"), named("downbeat")],
        [numpy_helper.from_array(value, name) for name, value in constants.items()],
    )
    opsets = [helper.make_opsetid("", 18)]
    made = helper.make_model(graph, opset_imports=opsets, ir_version=10)
    onnx.checker.check_model(made)
    onnx.save(made, target)
    return 0


def numbers(weights: str, show: str, target: str) -> int:
    os.environ["MUXES_BEAT_MODEL"] = str(Path(weights).resolve())
    sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "backend"), show]
    grid, tunes = import_module("server.grid"), import_module("tests.tunes")
    listens = grid.load_model()
    found: dict[str, dict[str, object]] = {"by the model": {}, "by hand": {}}
    for name, tune in tunes.every().items():
        file = Path(f"{target}.wav")
        file.write_bytes(tunes.wav(tune.at(tunes.RATE)))
        found["by the model"][name] = grid.analyse(file, listens)
        file.unlink()
        beats, downbeats, sound = tunes.by_hand(name)
        found["by hand"][name] = grid.judge(sound, beats, downbeats)
    text = json.dumps(found, indent=1, sort_keys=True)
    Path(target).write_text(f"{text}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    asked = {"model": model, "tiny": tiny, "numbers": numbers}
    sys.exit(asked[sys.argv[1]](*sys.argv[2:]))
