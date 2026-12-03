"""Make a 3D animal model small enough for a phone (B3 3D trial, Owner 2026-11-21).

The source is a CC0 glTF from Sketchfab (downloaded once with the Owner's account token, kept in
`earth-data/source/models/`, never committed). This writes a smaller copy to
`earth-data/derived/models/<name>.v<N>.glb` without changing how it looks or moves at phone size:

- textures: PNG -> JPEG, the colour and bump pictures at most 1024 px, the roughness picture 512 px;
- mesh: the tangents and the unused second UV set are dropped (three.js works without them); normals as
  bytes, UVs as 16-bit numbers (KHR_mesh_quantization, which three.js reads with no decoder), joints and
  weights as bytes, indices as 16-bit;
- animations: only the clips asked for; a key is dropped when the line (or the turn) between its neighbours
  already lands within a small tolerance of it; turns stored as 16-bit numbers.

Standard library plus numpy and Pillow (the Earth build's venv):

    ../earth-data/.venv/bin/python scripts/build_model.py triceratops-rig.glb triceratops.v1.glb \
        --clips Walk,IdleGround,Roar
"""
import argparse
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
EARTH = os.environ.get("KG_EARTH_DIR") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "earth-data")
SOURCE_DIR = os.path.join(EARTH, "source", "models")
OUT_DIR = os.path.join(EARTH, "derived", "models")

COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
CODES = {np.dtype(v): k for k, v in DTYPES.items()}

TURN_TOLERANCE = np.radians(0.5)   # a dropped key is never more than half a degree off
MOVE_TOLERANCE = 0.0005            # ... or 0.05 % of the model's size off
SCALE_TOLERANCE = 0.001


def read_glb(path):
    data = open(path, "rb").read()
    magic, version, _ = struct.unpack("<III", data[:12])
    if magic != 0x46546C67 or version != 2:
        raise SystemExit(f"{path}: not a glTF 2 binary")
    length, kind = struct.unpack("<II", data[12:20])
    doc = json.loads(data[20:20 + length])
    rest = data[20 + length:]
    bin_length, bin_kind = struct.unpack("<II", rest[:8])
    return doc, rest[8:8 + bin_length]


def metal_rough(doc, blob):
    """Older models (Ferocious Industries, 2026-11-25) use KHR_materials_pbrSpecularGlossiness, which three.js no
    longer reads (they drew grey). Turned into the core metal-rough form: the diffuse picture is the colour, nothing
    is metal, roughness = 1 - glossiness (a picture made from the gloss picture's alpha when there is one)."""
    images = doc.setdefault("images", [])
    views = doc.setdefault("bufferViews", [])
    blob = bytearray(blob)
    for material in doc.get("materials", []):
        sg = material.get("extensions", {}).pop("KHR_materials_pbrSpecularGlossiness", None)
        if sg is None:
            continue
        if not material["extensions"]:
            material.pop("extensions")
        pbr = {"baseColorFactor": sg.get("diffuseFactor", [1, 1, 1, 1]), "metallicFactor": 0.0,
               "roughnessFactor": 1.0}
        if "diffuseTexture" in sg:
            pbr["baseColorTexture"] = sg["diffuseTexture"]
        gloss = sg.get("glossinessFactor", 1.0)
        if "specularGlossinessTexture" in sg:
            source = doc["textures"][sg["specularGlossinessTexture"]["index"]]["source"]
            view = views[images[source]["bufferView"]]
            raw = bytes(blob[view.get("byteOffset", 0):view.get("byteOffset", 0) + view["byteLength"]])
            alpha = np.asarray(Image.open(io.BytesIO(raw)).convert("RGBA"))[:, :, 3].astype(np.float32) / 255
            rough = np.zeros(alpha.shape + (3,), np.uint8)
            rough[:, :, 1] = np.round((1 - alpha * gloss) * 255).astype(np.uint8)   # G = roughness, B = metal 0
            out = io.BytesIO()
            Image.fromarray(rough).save(out, "PNG")
            blob += b"\0" * (-len(blob) % 4)
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(out.getvalue())})
            blob += out.getvalue()
            images.append({"bufferView": len(views) - 1, "mimeType": "image/png"})
            doc["textures"].append({"sampler": 0, "source": len(images) - 1})
            pbr["metallicRoughnessTexture"] = {"index": len(doc["textures"]) - 1}
        else:
            pbr["roughnessFactor"] = round(1 - gloss, 4)
        material["pbrMetallicRoughness"] = pbr
    for key in ("extensionsUsed", "extensionsRequired"):
        if key in doc:
            doc[key] = [e for e in doc[key] if e != "KHR_materials_pbrSpecularGlossiness"]
    return doc, bytes(blob)


def accessor(doc, blob, index):
    """One accessor as a float or integer numpy array of shape (count, components), normalised values as floats."""
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    dtype = np.dtype(DTYPES[acc["componentType"]])
    width = COMPONENTS[acc["type"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride") or dtype.itemsize * width
    raw = np.frombuffer(blob, dtype=np.uint8, count=stride * (acc["count"] - 1) + dtype.itemsize * width, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(acc["count"], dtype.itemsize * width), strides=(stride, 1))
    values = np.ascontiguousarray(rows).view(dtype).reshape(acc["count"], width)
    if acc.get("normalized"):
        values = np.maximum(values / float(np.iinfo(dtype).max), -1.0)
    return values


class Writer:
    """Collects the new binary chunk, its buffer views and accessors."""

    def __init__(self):
        self.blob = bytearray()
        self.views = []
        self.accessors = []

    def view(self, data, target=None):
        while len(self.blob) % 4:
            self.blob.append(0)
        view = {"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data)}
        if target:
            view["target"] = target
        self.blob.extend(data)
        self.views.append(view)
        return len(self.views) - 1

    def add(self, values, kind, normalized=False, target=None, bounds=False):
        values = np.ascontiguousarray(values)
        width = COMPONENTS[kind]
        if width > 1 and values.itemsize * width % 4 and target == 34962:
            raise ValueError("vertex attributes must keep 4-byte rows")
        acc = {"bufferView": self.view(values.tobytes(), target), "componentType": CODES[values.dtype],
               "count": int(values.shape[0]), "type": kind}
        if normalized:
            acc["normalized"] = True
        if bounds:
            flat = values.reshape(values.shape[0], -1)
            acc["min"] = [float(v) for v in flat.min(axis=0)]
            acc["max"] = [float(v) for v in flat.max(axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def snorm(values, dtype):
    top = np.iinfo(dtype).max
    return np.round(np.clip(values, -1, 1) * top).astype(dtype)


def unorm(values, dtype):
    top = np.iinfo(dtype).max
    return np.round(np.clip(values, 0, 1) * top).astype(dtype)


def slerp(a, b, t):
    dot = np.sum(a * b, axis=-1, keepdims=True)
    b = np.where(dot < 0, -b, b)
    dot = np.abs(dot)
    theta = np.arccos(np.clip(dot, -1, 1))
    small = theta < 1e-6
    sin = np.where(small, 1, np.sin(theta))
    wa = np.where(small, 1 - t, np.sin((1 - t) * theta) / sin)
    wb = np.where(small, t, np.sin(t * theta) / sin)
    out = wa * a + wb * b
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def errors(times, values, i, j, path):
    """How far each key between i and j lands from the blend of keys i and j."""
    t = ((times[i + 1:j] - times[i]) / (times[j] - times[i]))[:, None]
    if path == "rotation":
        guess = slerp(np.repeat(values[i:i + 1], len(t), 0), np.repeat(values[j:j + 1], len(t), 0), t)
        dot = np.abs(np.sum(guess * values[i + 1:j], axis=1))
        return 2 * np.arccos(np.clip(dot, -1, 1))
    guess = values[i] + (values[j] - values[i]) * t
    return np.max(np.abs(guess - values[i + 1:j]), axis=1)


def reduce_keys(times, values, path, tolerance):
    """Keep the fewest keys whose straight blends stay within `tolerance` of every original key."""
    if path == "rotation":
        values = values / np.linalg.norm(values, axis=1, keepdims=True)
        for k in range(1, len(values)):  # one hemisphere, so each blend takes the short way round
            if np.dot(values[k], values[k - 1]) < 0:
                values[k] = -values[k]
    if np.all(np.max(np.abs(values - values[0]), axis=0) < (tolerance if path != "rotation" else 1e-5)):
        return times[:1], values[:1]
    keep = [0]
    i = 0
    while i < len(times) - 1:
        j = i + 1
        while j + 1 < len(times) and np.all(errors(times, values, i, j + 1, path) <= tolerance):
            j += 1
        keep.append(j)
        i = j
    return times[keep], values[keep]


def png_alpha(png_bytes, largest):
    """A see-through material's colour picture (Archaeopteryx feathers, 2026-11-26): JPEG has no alpha, so it stays
    PNG, shrunk like the others; fully clear pixels get one colour so the PNG packs smaller."""
    picture = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    if max(picture.size) > largest:
        scale = largest / max(picture.size)
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)
    pixels = np.asarray(picture).copy()
    pixels[pixels[:, :, 3] == 0, :3] = 0
    out = io.BytesIO()
    # 256 colours with their own alpha: feathers are few colours, and this packs to about a quarter.
    Image.fromarray(pixels).quantize(256, method=Image.Quantize.FASTOCTREE).save(out, "PNG", optimize=True)
    return out.getvalue(), picture.size


def jpeg(png_bytes, largest, quality):
    picture = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    if max(picture.size) > largest:
        scale = largest / max(picture.size)
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=quality, optimize=True, progressive=False)
    return out.getvalue(), picture.size


def held_shapes(doc, blob, wanted):
    """Morph shapes a model's moves only HOLD (Ferocious Industries' Velociraptor, 2026-11-25: every move has one key
    setting shape 4 to 1, a fixed pose, nothing animates). Returns {source mesh index: weights} to bake into the
    mesh, since mesh_part copies no morph targets. Refuses when a kept move changes a shape over time, or two kept
    moves hold it differently: that is a real morph move, which this build cannot keep."""
    held = {}
    for i, mesh in enumerate(doc["meshes"]):
        if any(np.abs(mesh.get("weights", [])) > 1e-6):
            held[i] = np.asarray(mesh["weights"], np.float64)
    from_moves = {}
    for anim in doc.get("animations", []):
        name = clip_name(anim, wanted)
        if name is None:
            continue
        for channel in anim["channels"]:
            if channel["target"]["path"] != "weights":
                continue
            mesh = doc["nodes"][channel["target"]["node"]]["mesh"]
            sampler = anim["samplers"][channel["sampler"]]
            count = len(doc["meshes"][mesh]["primitives"][0].get("targets", []))
            values = accessor(doc, blob, sampler["output"]).astype(np.float64).reshape(-1, count)
            if np.abs(values - values[0]).max() > 1e-6:
                raise SystemExit(f"{name}: a move changes morph shapes over time, which this build drops")
            if mesh in from_moves and np.abs(from_moves[mesh] - values[0]).max() > 1e-6:
                raise SystemExit(f"{name}: moves hold morph shapes differently, which this build cannot bake")
            from_moves[mesh] = values[0]
    held.update(from_moves)
    return {i: w for i, w in held.items() if np.abs(w).max() > 1e-6}


def clip_name(anim, wanted):
    """The name a move is kept under, or None when it is not asked for."""
    name = anim.get("name", "")
    key = name if wanted is None or name in wanted else name.split("|")[-1]
    if wanted is None:
        return key
    return wanted.get(key)


def thin_cards(indices, keep, count):
    """Keep every `keep`-th loose card of a part made of many separate small cards (Archaeopteryx: 5,297 feather
    cards, 55k of its 70k triangles, 2026-11-26). A card = the triangles joined through shared corners; every
    `keep`-th one in the maker's own order is kept, so the thinning is even over the body. Returns the kept
    triangles' indices and the old -> new vertex map."""
    parent = np.arange(count)

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    tris = indices.reshape(-1, 3)
    for a, b, c in tris:
        ra, rb, rc = root(a), root(b), root(c)
        parent[rb] = ra
        parent[rc] = ra
    card = np.array([root(t[0]) for t in tris])
    order = {r: n for n, r in enumerate(dict.fromkeys(card.tolist()))}
    kept = tris[np.array([order[r] % keep == 0 for r in card.tolist()])]
    used = np.unique(kept)
    remap = np.full(count, -1)
    remap[used] = np.arange(len(used))
    return remap[kept].reshape(-1), used


def mesh_part(doc, blob, out, prim, shape=None, keep=1):
    """One primitive, made small: normals as bytes, UVs 16-bit, joints/weights as bytes (when it has bones), the
    second UV set dropped;
    `shape` = morph weights baked into the positions and normals (see held_shapes); `keep` > 1 = only every
    keep-th loose card is kept (see thin_cards)."""
    attrs = prim["attributes"]
    material = doc["materials"][prim["material"]] if "material" in prim else {}
    for texture in [material.get("normalTexture"), material.get("occlusionTexture")] + list(
            material.get("pbrMetallicRoughness", {}).get(k) for k in ("baseColorTexture", "metallicRoughnessTexture")):
        if texture and texture.get("texCoord", 0) != 0:
            raise SystemExit("a texture reads the second UV set; it cannot be dropped")
    position = accessor(doc, blob, attrs["POSITION"]).astype(np.float32)
    normal = accessor(doc, blob, attrs["NORMAL"])
    if shape is not None:
        normal = normal.astype(np.float64)
        for weight, target in zip(shape, prim.get("targets", [])):
            if weight:
                position = position + (weight * accessor(doc, blob, target["POSITION"])).astype(np.float32)
                if "NORMAL" in target:
                    normal = normal + weight * accessor(doc, blob, target["NORMAL"])
        normal = normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    uv = accessor(doc, blob, attrs["TEXCOORD_0"])
    skinned = "JOINTS_0" in attrs   # a still model (a building, a ship, a rock) has no bones
    count = len(position)
    joints = accessor(doc, blob, attrs["JOINTS_0"]) if skinned else np.zeros((count, 4), np.uint8)
    weights = accessor(doc, blob, attrs["WEIGHTS_0"]) if skinned else np.ones((count, 4))
    indices = accessor(doc, blob, prim["indices"]).reshape(-1)
    if keep > 1:
        indices, used = thin_cards(indices, keep, len(position))
        position, normal, uv, joints, weights = (a[used] for a in (position, normal, uv, joints, weights))
    quantized_uv = uv.min() >= 0 and uv.max() <= 1
    weights = weights / np.maximum(weights.sum(1, keepdims=True), 1e-9)
    wq = unorm(weights, np.uint8)
    # Bytes must still add up to 255 for each vertex: the rounding remainder goes to its largest weight.
    wq[np.arange(len(wq)), wq.argmax(1)] += (255 - wq.sum(1, dtype=np.int32)).astype(np.uint8)
    normal4 = np.zeros((len(normal), 4), np.int8)
    normal4[:, :3] = snorm(normal, np.int8)  # padded to 4 bytes a row, as vertex rows must be
    new_attrs = {
        "POSITION": out.add(position, "VEC3", target=34962, bounds=True),
        "NORMAL": out.add(normal4, "VEC4", normalized=True, target=34962),
        "TEXCOORD_0": (out.add(unorm(uv, np.uint16), "VEC2", normalized=True, target=34962) if quantized_uv
                       else out.add(uv.astype(np.float32), "VEC2", target=34962)),
    }
    if skinned:
        new_attrs["JOINTS_0"] = out.add(joints.astype(np.uint8 if joints.max() < 256 else np.uint16), "VEC4",
                                        target=34962)
        new_attrs["WEIGHTS_0"] = out.add(wq, "VEC4", normalized=True, target=34962)
    # NORMAL must be VEC3: keep the padded bytes as the view's stride instead of a fourth component.
    normal_acc = out.accessors[new_attrs["NORMAL"]]
    normal_acc["type"] = "VEC3"
    out.views[normal_acc["bufferView"]]["byteStride"] = 4
    new_prim = {"attributes": new_attrs, "mode": prim.get("mode", 4),
                "indices": out.add(indices.astype(np.uint16 if len(position) < 65536 else np.uint32), "SCALAR",
                                   target=34963)}
    if "material" in prim:
        new_prim["material"] = prim["material"]
    return new_prim, len(position), len(indices) // 3


def build(source, target, clips, drop=(), thin=None, max_px=0):
    """`clips`: "Name" or "Source|Name=NewName", comma-separated; `drop`: node names of mesh parts to leave out
    (e.g. a maker's stray helper objects); `thin`: {node name: keep every n-th card} (see thin_cards)."""
    thin = thin or {}
    doc, blob = read_glb(source)
    doc, blob = metal_rough(doc, blob)
    wanted = dict((c.split("=") + [c.split("=")[0].split("|")[-1]])[:2] for c in
                  (c.strip() for c in clips.split(",")) if c) if clips else None
    shapes = held_shapes(doc, blob, wanted)
    out = Writer()
    nodes = [dict(n) for n in doc["nodes"]]
    for node in nodes:
        if node.get("name") in drop:
            node.pop("mesh", None)
            node.pop("skin", None)
    used = sorted({n["mesh"] for n in nodes if "mesh" in n})
    renumber = {old: new for new, old in enumerate(used)}
    for node in nodes:
        if "mesh" in node:
            node["mesh"] = renumber[node["mesh"]]
    kept_positions = [accessor(doc, blob, p["attributes"]["POSITION"])
                      for i in used for p in doc["meshes"][i]["primitives"]]
    every = np.concatenate(kept_positions)
    size = float(np.max(every.max(0) - every.min(0)))
    meshes, vertices, triangles = [], 0, 0
    for i in used:
        prims = []
        for prim in doc["meshes"][i]["primitives"]:
            keep = max([n for name, n in thin.items() if any(
                nd.get("name") == name and nd.get("mesh") == i for nd in nodes)] or [1])
            new_prim, v, f = mesh_part(doc, blob, out, prim, shapes.get(i), keep)
            prims.append(new_prim)
            vertices += v
            triangles += f
        meshes.append({"name": doc["meshes"][i].get("name", "mesh"), "primitives": prims})
    # Keep only the materials, textures and pictures the kept parts still use, numbered afresh.
    used_mats = sorted({p["material"] for m in meshes for p in m["primitives"] if "material" in p})
    mat_no = {old: new for new, old in enumerate(used_mats)}
    for m in meshes:
        for p in m["primitives"]:
            if "material" in p:
                p["material"] = mat_no[p["material"]]
    materials = json.loads(json.dumps([doc["materials"][i] for i in used_mats]))
    slots = []
    for material in materials:
        pbr = material.get("pbrMetallicRoughness", {})
        slots += [s for s in (pbr.get("baseColorTexture"), pbr.get("metallicRoughnessTexture"),
                              material.get("normalTexture"), material.get("occlusionTexture")) if s]
    used_tex = sorted({s["index"] for s in slots})
    tex_no = {old: new for new, old in enumerate(used_tex)}
    for s in slots:
        s["index"] = tex_no[s["index"]]
    used_img = sorted({doc["textures"][i]["source"] for i in used_tex})
    img_no = {old: new for new, old in enumerate(used_img)}
    textures = [{"sampler": 0, "source": img_no[doc["textures"][i]["source"]]} for i in used_tex]

    skin = dict(doc["skins"][0]) if doc.get("skins") else None   # a still model has none
    if skin:
        skin["inverseBindMatrices"] = out.add(accessor(doc, blob, skin["inverseBindMatrices"]).astype(np.float32),
                                              "MAT4")

    images = []
    roles = {}
    for material in materials:
        # A glass-like (transmission) material costs a phone a whole extra drawing pass, for an eye's cornea;
        # the plain see-through colour is kept (2026-11-26, Archaeopteryx).
        material.get("extensions", {}).pop("KHR_materials_transmission", None)
        if "extensions" in material and not material["extensions"]:
            material.pop("extensions")
        pbr = material.get("pbrMetallicRoughness", {})
        see_through = material.get("alphaMode") in ("BLEND", "MASK")
        for key, texture in (("cutout" if see_through else "color", pbr.get("baseColorTexture")), ("normal", material.get("normalTexture")),
                             ("rough", pbr.get("metallicRoughnessTexture")),
                             ("rough", material.get("occlusionTexture"))):
            if texture:
                if see_through and key == "normal":
                    key = "rough"   # a feather card's bump picture: 512 px is plenty
                roles.setdefault(textures[texture["index"]]["source"], key)
    sizes = {"color": (1024, 82), "normal": (1024, 88), "rough": (512, 85)}
    if max_px:   # a model with many pictures (the 13-material longship, row 818b-9f8b): every picture capped
        sizes = {key: (min(px, max_px), q) for key, (px, q) in sizes.items()}
    report = {}
    for index, image in enumerate(doc["images"][i] for i in used_img):
        view = doc["bufferViews"][image["bufferView"]]
        raw = blob[view.get("byteOffset", 0):view.get("byteOffset", 0) + view["byteLength"]]
        if roles.get(index) == "cutout":
            data, px = png_alpha(raw, min(1024, max_px or 1024))
        else:
            largest, quality = sizes[roles.get(index, "rough")]
            data, px = jpeg(raw, largest, quality)
        report[f"image {index} ({roles.get(index)})"] = f"{len(raw)} -> {len(data)} bytes, {px[0]}x{px[1]}"
        images.append({"bufferView": out.view(data), "mimeType": "image/png" if roles.get(index) == "cutout"
                       else "image/jpeg"})

    animations = []
    keys_before = keys_after = 0
    for anim in doc.get("animations", []):
        name = clip_name(anim, wanted)
        if name is None:
            continue
        samplers, channels = [], []
        for channel in anim["channels"]:
            sampler = anim["samplers"][channel["sampler"]]
            if sampler.get("interpolation", "LINEAR") != "LINEAR":
                raise SystemExit(f"{name}: only LINEAR keys are handled")
            path = channel["target"]["path"]
            times = accessor(doc, blob, sampler["input"]).reshape(-1).astype(np.float32)
            values = accessor(doc, blob, sampler["output"]).astype(np.float64)
            if path == "weights":
                continue  # no morph targets are kept: a held shape is baked into the mesh (held_shapes)
            tolerance = {"rotation": TURN_TOLERANCE, "translation": MOVE_TOLERANCE * size}.get(path, SCALE_TOLERANCE)
            kept_t, kept_v = reduce_keys(times, values, path, tolerance)
            keys_before += len(times)
            keys_after += len(kept_t)
            kind = {"rotation": "VEC4", "translation": "VEC3", "scale": "VEC3"}[path]
            output = (out.add(snorm(kept_v, np.int16), kind, normalized=True) if path == "rotation"
                      else out.add(kept_v.astype(np.float32), kind))
            samplers.append({"input": out.add(kept_t.reshape(-1, 1), "SCALAR", bounds=True),
                             "output": output, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": channel["target"]})
        animations.append({"name": name, "samplers": samplers, "channels": channels})
    if wanted and len(animations) != len(wanted):
        raise SystemExit(f"clips not found: {set(wanted.values()) - {a['name'] for a in animations}}")

    new = {
        "asset": {"version": "2.0", "generator": "knowledge-globe scripts/build_model.py",
                  "copyright": doc.get("asset", {}).get("copyright", ""),
                  "extras": doc.get("asset", {}).get("extras", {})},
        "extensionsUsed": ["KHR_mesh_quantization"],
        "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": doc.get("scene", 0),
        "scenes": doc["scenes"],
        "nodes": nodes,
        "meshes": meshes,
        **({"skins": [skin]} if skin else {}),
        "materials": materials,
        "textures": textures,
        "samplers": doc.get("samplers", [{}]),
        "images": images,
        "animations": animations,
        "accessors": out.accessors,
        "bufferViews": out.views,
        "buffers": [{"byteLength": len(out.blob)}],
    }
    head = json.dumps(new, separators=(",", ":")).encode("utf-8")
    head += b" " * (-len(head) % 4)
    body = bytes(out.blob) + b"\0" * (-len(out.blob) % 4)
    total = 12 + 8 + len(head) + 8 + len(body)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(head), 0x4E4F534A) + head)
        fh.write(struct.pack("<II", len(body), 0x004E4942) + body)
    report.update({"source bytes": os.path.getsize(source), "written bytes": total,
                   "clips": [a["name"] for a in animations], "animation keys": f"{keys_before} -> {keys_after}",
                   "vertices": vertices, "triangles": triangles, "model size": round(size, 3),
                   "parts left out": sorted(drop),
                   "morph shapes baked": {doc["meshes"][i].get("name", i): [round(float(x), 3) for x in w]
                                          for i, w in shapes.items()}})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("source", help="file name in earth-data/source/models/")
    parser.add_argument("target", help="file name in earth-data/derived/models/")
    parser.add_argument("--clips", default="",
                        help='comma-separated clips to keep, "Name" or "Source|Name=NewName" (default: all)')
    parser.add_argument("--drop", default="", help="comma-separated node names of mesh parts to leave out")
    parser.add_argument("--thin", default="", help='"Node:N,...": keep every N-th loose card of that part')
    parser.add_argument("--max-px", type=int, default=0,
                        help="cap every picture at this many pixels (0: the usual sizes)")
    args = parser.parse_args(argv)
    thin = {t.split(":")[0].strip(): int(t.split(":")[1]) for t in args.thin.split(",") if ":" in t}
    report = build(os.path.join(SOURCE_DIR, args.source), os.path.join(OUT_DIR, args.target), args.clips,
                   tuple(d.strip() for d in args.drop.split(",") if d.strip()), thin, args.max_px)
    json.dump(report, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
