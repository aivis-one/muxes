"""The config of the machine's own nginx for this product, as a server gets it.

    <python of pridem> ci/render_edge.py primer.yaml passport.yaml

Prints one JSON object: ``image`` -- the nginx of the machine by its pinned
digest, ``config`` -- what the machine renders from ``host.routes``. For the
probe of the storage (``probes/chain.py``), which runs it by the python of the
machine's own environment (``PRIDEM_PYTHON``): the probe goes through the config
of a real server, not through one like it.
"""

import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pridem.stacks.passport import load_passport
from pridem.stacks.routes import render
from pridem.stacks.schema import Product, load_primer_yaml
from pridem.steps.edge import NGINX_IMAGE


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print("usage: ci/render_edge.py primer.yaml passport.yaml", file=sys.stderr)
        return 2
    product = load_primer_yaml(Path(argv[0]))
    if not isinstance(product, Product):
        raise TypeError(f"{argv[0]} is no product")
    config = render(product, load_passport(Path(argv[1])), None)
    print(json.dumps({"image": NGINX_IMAGE, "config": config}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
