"""Whitelisted native layer edits. No XML, files or arbitrary filters from clients."""

import math
from xml.etree import ElementTree as ET

from krita import InfoObject, Selection

from . import mask_bounds
from .brush import color
from .geometry import integer, name, number, require


def key(n):
    return n.uniqueId().toString().strip("{}")


def unlocked(node):
    while node and node.parentNode():
        require(not node.locked(), "Locked layer or group", "LOCKED")
        node = node.parentNode()


def selection(doc, use=False):
    if use:
        require(doc.selection() is not None, "Select an area first", "SELECTION")
        return doc.selection().duplicate()
    sel = Selection()
    sel.select(0, 0, doc.width(), doc.height(), 255)
    return sel


def finish(doc, n, refresh=True):
    doc.waitForDone()
    if refresh:
        doc.refreshProjection()
        # Transform masks can schedule a delayed update while processing the refresh.
        doc.waitForDone()
    doc.setModified(True)
    return n


def attach(doc, parent, child, above=None):
    require(child and parent.addChildNode(child, above), "Krita could not attach the new node", "LAYER")
    doc.waitForDone()
    require(
        child.parentNode() and key(child.parentNode()) == key(parent),
        "Layer attachment failed",
        "LAYER",
    )
    return child


def edit_layer(doc, n, a, lookup):
    op = a["action"]
    unlocked(n)
    parent = n.parentNode()
    require(parent is not None, "Missing parent", "LAYER")
    if op == "mask":
        require(
            n.type() in ("grouplayer", "paintlayer", "filllayer", "vectorlayer"),
            "Choose a layer or group",
        )
        mode = a.get("source", "selection")
        require(mode in ("selection", "transparent", "opaque"), "Invalid mask source")
        sel = selection(doc, mode == "selection")
        if (mode == "transparent") != bool(a.get("invert")):
            sel.invert()
        obj = doc.createTransparencyMask(name(a.get("name", "Transparency")))
        obj.setSelection(sel)
        attach(doc, n, obj)
        return finish(doc, obj)
    require(
        n.type()
        in ("grouplayer", "paintlayer", "filllayer", "vectorlayer", "filterlayer", "clonelayer"),
        "Expected layer or group",
        "LAYER",
    )
    if op in ("clip", "release"):
        n.setInheritAlpha(op == "clip")
        return finish(doc, n)
    orig = parent.childNodes()
    source_index = [key(x) for x in orig].index(key(n))
    if op == "merge_down":
        require(source_index > 0, "No lower sibling", "LAYER")
        lower = orig[source_index - 1]
        unlocked(lower)
        require(
            n.visible()
            and lower.visible()
            and n.type() == "paintlayer"
            and lower.type() == "paintlayer",
            "Merge requires two adjacent visible paint layers",
            "LAYER",
        )
        require(not n.animated() and not lower.animated(), "Merge static layers only")
        doc.setActiveNode(n)
        doc.waitForDone()
        n.mergeDown()
        doc.waitForDone()
        children = parent.childNodes()
        require(len(children) == len(orig) - 1, "Krita did not merge this pair", "LAYER")
        node = children[source_index - 1]
        if a.get("name"):
            node.setName(name(a["name"]))
        doc.setActiveNode(node)
        return finish(doc, node)
    require(op == "move", "Unsupported layer edit")
    dest = (
        parent
        if "parent" not in a
        else doc.rootNode()
        if a["parent"] == "/"
        else lookup(doc, a["parent"])
    )
    require(
        key(dest) == key(doc.rootNode()) or dest.type() == "grouplayer", "Destination must be a group"
    )
    unlocked(dest)
    p = dest
    while p:
        require(key(p) != key(n), "Cannot move a group into its descendant", "CYCLE")
        p = p.parentNode()
    items = [x for x in dest.childNodes() if key(x) != key(n)]
    require(not ("above" in a and "index" in a), "Choose index or above")
    if "above" in a:
        other = lookup(doc, a["above"])
        ids = [key(x) for x in items]
        require(key(other) in ids, "Anchor must belong to destination")
        idx = ids.index(key(other)) + 1
    else:
        idx = integer(a.get("index", len(items)), 0, len(items))
    require(
        idx == len(items) or not items[idx].type().endswith("mask") or idx > 0,
        "Use an index above group masks",
    )
    if key(dest) == key(parent) and idx == source_index:
        return n

    # The remove() command recursively detaches sublayers and masks. Preserve
    # the actual subtree and all UUIDs by using libkis's child-list API.
    def descendants(node):
        return [(key(c), descendants(c)) for c in node.childNodes()]

    nested = descendants(n)
    same = key(parent) == key(dest)
    ordered = items[:idx] + [n] + items[idx:]
    doc.waitForDone()
    try:
        if not same:
            parent.setChildNodes([v for v in orig if key(v) != key(n)])
            doc.waitForDone()
        dest.setChildNodes(ordered)
        doc.waitForDone()
        ids = [key(x) for x in dest.childNodes()]
        require(
            ids == [key(x) for x in ordered] and descendants(n) == nested,
            "Krita rejected reordering",
            "LAYER",
        )
    except Exception:
        if not same:
            dest.setChildNodes(items)
        parent.setChildNodes(orig)
        doc.waitForDone()
        raise
    doc.setActiveNode(n)
    return finish(doc, n)


def scalar(parent, tag, value):
    ET.SubElement(parent, tag, type="value", value=str(value))


def xy(parent, tag, pt):
    ET.SubElement(parent, tag, type="pointf", x=str(pt[0]), y=str(pt[1]))


def coord(seq):
    require(isinstance(seq, (list, tuple)) and len(seq) == 2, "Expected a point")
    return [number(t) for t in seq]


def mesh_params(root, doc, node, rect, pins):
    """Native Bézier patches with stationary border nodes and movable handles."""
    x, y, w, h = rect
    extent = node.bounds()
    left, top = min(extent.x(), 0), min(extent.y(), 0)
    right, bottom = max(extent.right() + 1, doc.width()), max(extent.bottom() + 1, doc.height())
    xs, ys = {left, right, x, x + w}, {top, bottom, y, y + h}
    moves = {}
    for pin in pins:
        require(len(pin) == 4, "Expected four pin coordinates")
        u, v = coord(pin[:2])
        dest = coord(pin[2:])
        require(
            x < u < x + w and y < v < y + h and x <= dest[0] <= x + w and y <= dest[1] <= y + h,
            "Keep mesh pins inside the frame",
        )
        require((u, v) not in moves, "Duplicate mesh point")
        xs.add(u)
        ys.add(v)
        moves[u, v] = dest
    xs, ys = sorted(xs), sorted(ys)
    require(
        len(xs) * len(ys) <= 400
        and min(b - a for axis in (xs, ys) for a, b in zip(axis, axis[1:])) >= 1,
        "Space mesh axes a pixel apart and use at most 400 intersections",
    )
    data = ET.SubElement(root, "data", mode="5")
    mesh = ET.SubElement(ET.SubElement(data, "mesh_transform"), "mesh", type="transform-mesh")
    ET.SubElement(mesh, "size", type="size", w=str(len(xs)), h=str(len(ys)))
    ET.SubElement(
        mesh, "srcRect", type="rectf", x=str(left), y=str(top), w=str(right - left), h=str(bottom - top)
    )
    for tag, axis in (("columns", xs), ("rows", ys)):
        array = ET.SubElement(mesh, tag, type="array")
        for j, pos in enumerate(axis):
            scalar(array, "item_" + str(j), (pos - axis[0]) / (axis[-1] - axis[0]))
    nodes = ET.SubElement(mesh, "nodes", type="array")

    def gap(axis, i, d):
        return (axis[i + d] - axis[i]) / 3 if 0 <= i + d < len(axis) else (axis[i] - axis[i - d]) / 3

    for row, v in enumerate(ys):
        for col, u in enumerate(xs):
            p, q = moves.get((u, v), (u, v))
            el = ET.SubElement(nodes, "item_" + str(row * len(xs) + col), type="mesh-node")
            xy(el, "node", (p, q))
            xy(el, "left-control", (p + gap(xs, col, -1), q))
            xy(el, "right-control", (p + gap(xs, col, 1), q))
            xy(el, "top-control", (p, q + gap(ys, row, -1)))
            xy(el, "bottom-control", (p, q + gap(ys, row, 1)))
    return ET.tostring(root, encoding="unicode"), dict(
        mode="mesh", dimensions=[len(xs), len(ys)], region=rect, pins=len(pins)
    )


def params(node, a, doc):
    root = ET.Element("transform_params")
    ET.SubElement(root, "main", id="tooltransformparams")
    if a["action"] == "affine":
        require("pins" not in a and "region" not in a, "Use warp for control points")
        data = ET.SubElement(root, "data", mode="0")
        el = ET.SubElement(data, "free_transform")
        b = node.bounds()
        pivot = coord(a.get("pivot", [b.x() + b.width() / 2, b.y() + b.height() / 2]))
        delta = coord(a.get("move", [0, 0]))
        scale = a.get("scale", 1)
        sx, sy = coord(scale if isinstance(scale, list) else [scale, scale])
        require(0.001 <= sx <= 32 and 0.001 <= sy <= 32, "Scale must be between 0.001 and 32")
        require(
            max(b.width() * sx, b.height() * sy) <= 65536 and b.width() * sx * b.height() * sy <= 128e6,
            "Result too large",
            "LARGE",
        )
        angle = number(a.get("degrees", 0), -360, 360)
        xy(el, "originalCenter", pivot)
        xy(el, "transformedCenter", [p + d for p, d in zip(pivot, delta)])
        xy(el, "rotationCenterOffset", [0, 0])
        ET.SubElement(el, "cameraPos", type="vector3d", x="0", y="0", z="1024")
        for tag, v in dict(
            aX=0,
            aY=0,
            aZ=math.radians(angle),
            scaleX=sx,
            scaleY=sy,
            shearX=0,
            shearY=0,
            boundsRotation=0,
            keepAspectRatio=int(sx == sy),
            transformAroundRotationCenter=0,
            filterId="Bicubic",
        ).items():
            scalar(el, tag, v)
        ET.SubElement(
            el,
            "flattenedPerspectiveTransform",
            type="transform",
            **{"m%d%d" % (i, j): str(int(i == j)) for i in range(1, 4) for j in range(1, 4)},
        )
        details = dict(pivot=pivot, move=delta, degrees=angle, scale=[sx, sy])
    else:
        require(
            a["action"] == "warp" and not {"move", "scale", "pivot", "degrees"}.intersection(a),
            "Use pins for warp",
        )
        rect = a.get("region", [0, 0, doc.width(), doc.height()])
        require(len(rect) == 4, "Invalid warp region")
        x, y, w, h = [integer(v, 0, 65536) for v in rect]
        require(
            w >= 4 and h >= 4 and x + w <= doc.width() and y + h <= doc.height(), "Invalid warp region"
        )
        div = integer(a.get("grid", 3), 1, 10)
        src = []
        dst = []

        def append(u, v):
            require(u not in src and v not in dst, "Conflicting warp pins")
            src.append(u)
            dst.append(v)

        for i in range(div + 1):
            for j in range(div + 1):
                if i in (0, div) or j in (0, div):
                    p = [x + w * i / div, y + h * j / div]
                    append(p, p)
        pins = a.get("pins", [])
        require(1 <= len(pins) <= 80, "Supply 1–80 warp pins")
        if a.get("mode") == "mesh":
            return mesh_params(root, doc, node, rect, pins)
        for pin in pins:
            require(len(pin) == 4, "Warp pin requires four coordinates")
            u, v = coord(pin[:2]), coord(pin[2:])
            if u == v and u in src:
                continue
            require(
                all(x <= p[0] <= x + w and y <= p[1] <= y + h for p in (u, v)),
                "Warp pin outside region",
            )
            append(u, v)
        data = ET.SubElement(root, "data", mode="1")
        el = ET.SubElement(data, "warp_transform")
        scalar(el, "defaultPoints", 0)
        for tag, ps in (("originalPoints", src), ("transformedPoints", dst)):
            group = ET.SubElement(el, tag, type="array")
            for i, pt in enumerate(ps):
                xy(group, "item_" + str(i), pt)
        scalar(el, "warpType", ("affine", "similarity", "rigid").index(a.get("mode", "similarity")))
        scalar(el, "alpha", number(a.get("falloff", 1.5), 0.1, 4))
        details = dict(
            mode=a.get("mode", "similarity"), pins=len(pins), anchors=len(src) - len(pins), region=rect
        )
    return ET.tostring(root, encoding="unicode"), details


def transform(doc, a, lookup):
    parent = lookup(doc, a["layer"])
    mask = lookup(doc, a["mask"]) if "mask" in a else None
    if parent.type() == "transformmask":
        mask, parent = parent, parent.parentNode()
    require(
        parent.type() in ("grouplayer", "paintlayer", "filllayer", "vectorlayer"),
        "Transform requires a layer or group",
    )
    if mask:
        require(
            mask.type() == "transformmask" and key(mask.parentNode()) == key(parent),
            "Mask belongs to another layer",
        )
    if a["action"] == "inspect":
        require(mask, "Choose a transform mask")
        t = mask.finalAffineTransform()
        return mask, dict(
            matrix=[t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy()], parameters=mask.toXML()[:12000]
        )
    unlocked(mask or parent)
    xml, details = params(parent, a, doc)
    created = mask is None
    if created:
        mask = attach(
            doc,
            parent,
            doc.createTransformMask(name(a.get("name", "Warp" if "pins" in a else "Transform"))),
        )
    if not mask.fromXML(xml):
        if created:
            mask.remove()
        require(False, "Transform rejected", "TRANSFORM")
    finish(doc, mask)
    return mask, details


def local_patch(doc, a, lookup):
    """Render a native transform on an isolated copy and commit only the requested crop.

    No source rewrite and no remote pixels. The original and the unmasked trial stay
    as separate sibling nodes. The native warp renderer is free to resample elsewhere.
    """
    src = lookup(doc, a.get("layer"))
    unlocked(src)
    require(
        src.visible()
        and src.type() == "paintlayer"
        and not src.animated()
        and not src.childNodes()
        and not src.alphaLocked()
        and (src.colorModel(), src.colorDepth()) == ("RGBA", "U8"),
        "Patch needs an unmasked visible static RGBA/U8 paint layer",
        "LAYER",
    )
    require("region" in a and "mask" not in a, "Supply region for patch, without mask")
    xml, details = params(src, dict(a, action="warp", mode=a.get("mode", "mesh")), doc)
    box = details["region"]
    require(box[2] * box[3] <= 16000000, "Use a smaller patch")
    parent = src.parentNode()
    trial = src.duplicate()
    trial.setName(name(a.get("name", src.name()[:105] + " · Patch")))
    attach(doc, parent, trial, src)
    try:
        mask = attach(doc, trial, doc.createTransformMask("Atelier · Patch"))
        require(mask.fromXML(xml), "Patch mask rejected")
        finish(doc, mask)
        region = trial.projectionPixelData(*box)
        require(len(region) == box[2] * box[3] * 4, "Patch render failed")
        require(mask.remove(), "Could not detach patch mask")
        doc.waitForDone()
        require(not trial.childNodes() and trial.setPixelData(region, *box), "Could not apply patch")
        finish(doc, trial)
        src.setVisible(False)
        doc.setActiveNode(trial)
        finish(doc, trial)
    except Exception:
        src.setVisible(True)
        trial.setVisible(False)
        doc.setActiveNode(src)
        raise
    return trial, dict(**details, original=key(src), trial=key(trial))


def gradient_config(a):
    start, end = coord(a.get("from")), coord(a.get("to"))
    require(start != end, "Gradient requires distinct endpoints")
    stops = a.get("stops", [])
    require(2 <= len(stops) <= 32, "Supply 2–32 gradient stops")
    root = ET.Element("gradient", type="stop", name="Atelier")
    prev = -1.0
    for item in stops:
        t = number(item["at"], 0, 1)
        require(t > prev, "Stops must be strictly increasing")
        prev = t
        c = color(item["color"], {})
        ch = [str(int(c[i : i + 2], 16) / 255) for i in (1, 3, 5)]
        stop = ET.SubElement(
            root,
            "stop",
            offset=str(t),
            alpha=str(number(item.get("opacity", 1), 0, 1)),
            bitdepth="U8",
            stoptype="0",
        )
        ET.SubElement(stop, "RGB", space="sRGB-elle-V2-srgbtrc.icc", r=ch[0], g=ch[1], b=ch[2])
    shape = a.get("shape", "linear")
    require(shape in ("linear", "radial", "bilinear", "square", "conical"), "Unknown gradient shape")
    cfg = InfoObject()
    for k, v in dict(
        shape=shape,
        repeat="none",
        dither=False,
        reverse=False,
        gradient=ET.tostring(root, encoding="unicode"),
        end_position_coordinate_system="cartesian",
        end_position_x_positioning="absolute",
        end_position_y_positioning="absolute",
    ).items():
        cfg.setProperty(k, v)
    for tag, pt in (("start", start), ("end", end)):
        for axis, v in zip("xy", pt):
            keyname = tag + "_position_" + axis
            cfg.setProperty(keyname, float(v))
            cfg.setProperty(keyname + "_units", "pixels")
    return cfg


def effects(doc, app, a, lookup, transaction=None):
    known = {
        "gaussian": "gaussian blur",
        "hsl": "hsvadjustment",
        "invert": "invert",
        "desaturate": "desaturate",
    }
    available = {k: v for k, v in known.items() if v in app.filters()}
    if a["action"] == "list":
        return None, dict(filters=available, gradient=True)
    node = lookup(doc, a["layer"]) if a.get("layer") and a["layer"] != "/" else doc.rootNode()
    unlocked(node)
    can_auto = (
        a["action"] == "filter"
        and a.get("filter") == "gaussian"
        and not (a.get("selection") or a.get("mask"))
    )
    scope = a.get("mask_scope", "auto")
    require(
        scope in ("auto", "canvas") and ("mask_scope" not in a or can_auto),
        "mask_scope is for new Gaussian masks without a selection",
    )
    info = {}
    refresh = True
    if a["action"] == "gradient":
        cfg = gradient_config(a)
        if node.type() == "filllayer":
            require(
                node.generatorName() == "gradient" and not a.get("selection"),
                "Choose an existing gradient without a new selection",
            )
            require(node.setGenerator("gradient", cfg), "Could not update gradient")
            obj = node
        else:
            require(
                key(node) == key(doc.rootNode()) or node.type() == "grouplayer",
                "Gradient destination is a group or /",
            )
            obj = doc.createFillLayer(
                name(a.get("name", "Gradient")), "gradient", cfg, selection(doc, a.get("selection", False))
            )
            attach(doc, node, obj)
        if "clip" in a:
            obj.setInheritAlpha(a["clip"])
        if "opacity" in a:
            obj.setOpacity(round(255 * number(a["opacity"], 0, 1)))
    else:
        require(
            a["action"] == "filter"
            and key(node) != key(doc.rootNode())
            and node.type() in ("paintlayer", "grouplayer", "vectorlayer", "filllayer"),
            "Supply a filter destination",
        )
        kind = a.get("filter")
        require(kind in available, "Unknown filter preset")
        f = app.filter(available[kind])
        cfg = f.configuration()
        if kind == "gaussian":
            r = float(number(a.get("radius", 6), 0.1, 200))
            cfg.setProperty("horizRadius", r)
            cfg.setProperty("vertRadius", r)
        if kind == "hsl":
            for field, prop, lim in [
                ("hue", "h", 180),
                ("saturation", "s", 100),
                ("lightness", "v", 100),
            ]:
                cfg.setProperty(prop, round(number(a.get(field, 0), -lim, lim)))
            cfg.setProperty("type", 1)
            cfg.setProperty("colorize", False)
        if a.get("mask"):
            obj = lookup(doc, a["mask"])
            require(
                obj.type() == "filtermask"
                and key(obj.parentNode()) == key(node)
                and not a.get("selection"),
                "Choose this layer's filter mask without a new selection",
            )
            unlocked(obj)
            if transaction:
                transaction.changing_filter(obj)
            obj.setFilter(f)
            if not transaction:
                info["expanded_masks"] = mask_bounds.sync(doc, node, obj)
        else:
            sel, rect = (
                mask_bounds.automatic_selection(doc, node, r)
                if can_auto and scope == "auto"
                else (None, None)
            )
            if sel is None:
                sel = selection(doc, a.get("selection", False))
            obj = doc.createFilterMask(name(a.get("name", "Atelier · " + kind)), f, sel)
            if transaction:
                transaction.adding(node, obj)
            attach(doc, node, obj)
            if rect is not None:
                mask_bounds.remember(doc, node, obj, rect)
                info.update(mask_scope="auto", mask_region=list(rect.getRect()))
                refresh = False
            else:
                info["mask_scope"] = "selection" if a.get("selection") else "canvas"
    if transaction:
        transaction.refresh |= refresh
        return obj, info
    return finish(doc, obj, refresh), info
