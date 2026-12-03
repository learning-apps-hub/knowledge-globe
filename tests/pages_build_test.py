#!/usr/bin/env python3
"""Verify the generated GitHub Pages Explore artifact is complete and safe."""
import json
import re
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "_site"
sys.path.insert(0, str(ROOT))

from scripts.build_pages import PUBLIC_MODELS_OFF, _assert_no_private, public_models  # noqa: E402


def require(condition, message):
    if not condition:
        raise AssertionError(message)


index = (SITE / "index.html").read_text(encoding="utf-8")
require('data-static-build="true"' in index, "static mode is not enabled")
require(
    'from "./static/vendor/three.module.min.js"' in index,
    "Three.js import is not Pages-relative",
)
require("./data/graph.json" in index, "static graph snapshot is not wired")
# The live folder (hourly clouds, the day's sea ice): the page names it, and its security rule allows that address.
live = re.search(r'data-live="([^"]*)"', index)
require(live, "the page does not say where its live pictures are")
if live.group(1):
    policy = re.search(r'Content-Security-Policy" content="([^"]*)"', index).group(1)
    for rule in ("img-src", "connect-src"):
        allowed = next(part for part in policy.split(";") if part.strip().startswith(rule)).split()
        require(
            live.group(1) in allowed,
            f"{rule} does not allow the live folder {live.group(1)}",
        )
# 3D animals: every model the page still names is in the bundle; the ones left off the public site are
# neither named by the page nor shipped (Owner 25 Nov: the scaly Velociraptor stays off).
for model_id, name in public_models(index).items():
    require((SITE / "earth" / name).is_file(), f"3D model is missing: {name}")
for model_id in PUBLIC_MODELS_OFF:
    require("for (const id of [" in index and f'"{model_id}"' in index.split("for (const id of [", 1)[1][:200],
            f"the page still offers the {model_id} 3D model")
    require(not list((SITE / "earth" / "models").glob(f"{model_id}*")), f"the {model_id} 3D model is shipped")
# Every list the page fetches is in the bundle, with every picture it names (v1.5.0 shipped without the borders).
lists = sorted(set(re.findall(r'"\./earth/(\w+/\w+\.json)"', index)))
require("borders/borders.json" in lists, "the page's list addresses were not found")
for name in lists:
    require((SITE / "earth" / name).is_file(), f"Earth list is missing: {name}")
    data = json.loads((SITE / "earth" / name).read_text())
    for entry in [e for key in ("years", "eras", "months") for e in data.get(key, []) if isinstance(e, dict)]:
        if entry.get("file"):
            require((SITE / "earth" / entry["file"]).is_file(), f"Earth picture is missing: {entry['file']}")
require((SITE / ".nojekyll").is_file(), ".nojekyll is missing")
require(
    (SITE / "static" / "vendor" / "three.module.min.js").is_file(),
    "Three.js bundle is missing",
)

graph = json.loads((SITE / "data" / "graph.json").read_text())
require(len(graph.get("points", [])) >= 500, "static graph is incomplete")
require(len(graph.get("links", [])) >= 2000, "static graph links are incomplete")
require(graph.get("starts"), "static graph has no starting points")

manifest = json.loads((SITE / "earth" / "manifest.json").read_text())
require(manifest.get("layers"), "Earth credits are missing")
require(
    all(layer.get("credit") and layer.get("licence") for layer in manifest["layers"]),
    "an Earth layer is missing its credit or licence",
)
for name in manifest.get("files", {}).values():
    require((SITE / "earth" / name).is_file(), f"Earth asset is missing: {name}")

require(
    not any(path.is_symlink() for path in SITE.rglob("*")),
    "Pages artifact must not contain symlinks",
)

# No folder named `private` may reach the published artifact.
_assert_no_private(SITE)

# Keep the assertion non-vacuous: prove it rejects a canary private folder.
with tempfile.TemporaryDirectory() as directory:
    probe = Path(directory)
    (probe / "data" / "private").mkdir(parents=True)
    try:
        _assert_no_private(probe)
    except ValueError:
        pass
    else:
        raise AssertionError("private-folder check did not reject its canary")

print(
    f"GitHub Pages artifact verified: {len(graph['points'])} topics, "
    f"{len(graph['links'])} links, no private folder"
)
sys.exit(0)
