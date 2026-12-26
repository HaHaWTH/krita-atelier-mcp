"""Document and layer operations for the Krita UI thread."""

import base64
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

from krita import InfoObject, Krita, Selection
from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUuid
from PyQt5.QtGui import QColor, QImage

from . import desk, edits, mask_bounds
from .brush import Batch, Brushes, brush_state, color
from .geometry import Fault, integer, name, number, require
from .ledger import Ledger
from .version import VERSION

PALETTE = "atelier-palette-v1"


def reserved(part):
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(part)
    device = part.split(".", 1)[0].rstrip().upper()
    return bool(re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])", device))


BLENDS = {
    "normal",
    "multiply",
    "screen",
    "overlay",
    "addition",
    "darken",
    "lighten",
    "color_dodge",
    "color_burn",
    "soft_light_svg",
    "hard_light",
    "erase",
}


def uid(node):
    return node.uniqueId().toString().strip("{}") if node else None


def layer_info(node, recursive=False):
    info = dict(
        id=uid(node),
        name=node.name(),
        type=node.type(),
        visible=node.visible(),
        locked=node.locked(),
        opacity=round(node.opacity() / 255, 4),
        blend=node.blendingMode(),
        inherit_alpha=node.inheritAlpha(),
        collapsed=node.collapsed(),
    )
    if node.type() in ("paintlayer", "grouplayer", "vectorlayer", "filllayer"):
        info["bounds"] = list(node.bounds().getRect())
    if node.type() == "paintlayer":
        info["alpha_lock"] = node.alphaLocked()
    if recursive and node.childNodes():
        info["children"] = [layer_info(c, True) for c in node.childNodes()]
    return info


def layer(doc, ref):
    require(isinstance(ref, str) and 0 < len(ref) <= 1024, "Supply a layer ID or path")
    key = QUuid(ref)
    if not key.isNull():
        node = doc.nodeByUniqueID(key)
        require(node is not None and node != doc.rootNode(), "Unknown layer UUID", "LAYER")
        return node
    parent = doc.rootNode()
    for part in ref.split("/"):
        matches = [n for n in parent.childNodes() if n.name() == part]
        require(
            len(matches) == 1,
            "Path must resolve to exactly one layer. Use the ID from layers.",
            "LAYER",
        )
        parent = matches[0]
    return parent


def writable(node):
    require(node.type() == "paintlayer", "Choose a paint layer", "LAYER")
    it = node
    while it.parentNode():
        require(not it.locked() and it.visible(), f"Locked or hidden: {it.name()}", "LOCKED")
        it = it.parentNode()


def copyable(node):
    require(
        node.type() in ("paintlayer", "grouplayer", "vectorlayer", "filllayer"), "Use a layer or group"
    )
    edits.unlocked(node)
    require(node.visible(), "Choose a visible source")


def palette(doc):
    if PALETTE not in doc.annotationTypes():
        return {}
    raw = bytes(doc.annotation(PALETTE))
    require(len(raw) < 65536, "Palette data is too large")
    data = json.loads(raw)
    require(isinstance(data, dict), "Malformed document palette")
    return data


def composite_properties(n):
    return n.visible(), n.opacity(), n.blendingMode(), n.inheritAlpha()


def set_properties(n, opts):
    if "collapsed" in opts:
        n.setCollapsed(bool(opts["collapsed"]))
    if "blend" in opts:
        require(opts["blend"] in BLENDS, "Unsupported blend mode")
        n.setBlendingMode(opts["blend"])
        require(n.blendingMode() == opts["blend"], "Krita rejected the blend mode", "BLEND")
    if "opacity" in opts:
        n.setOpacity(round(255 * number(opts["opacity"], 0, 1)))
    for key, fn in (
        ("visible", n.setVisible),
        ("inherit_alpha", n.setInheritAlpha),
        ("alpha_lock", n.setAlphaLocked),
        ("locked", n.setLocked),
    ):
        if key in opts:
            require(type(opts[key]) is bool, "Expected boolean for " + key)
            require(key != "alpha_lock" or n.type() == "paintlayer", "Alpha lock is for paint layers")
            fn(opts[key])


def rect_for(doc, opts):
    w, h = doc.width(), doc.height()
    region = opts.get("region", [0, 0, w, h])
    require(isinstance(region, list) and len(region) == 4, "Expected region [x,y,w,h]")
    x, y, rw, rh = [integer(a, 0, 1000000) for a in region]
    require(0 < rw <= w - x and 0 < rh <= h - y, "Region exceeds the document")
    return x, y, rw, rh


def preview_image(doc, opts, native=False):
    x, y, w, h = rect_for(doc, opts)
    if native:
        require(w * h <= 24000000, "Select an analysis region up to 24 MP", "LARGE")
    limit = integer(opts.get("max_side", 1280), 32, 4096)
    scale = number(opts.get("scale", 1), 0.01, 16)
    factor = min(scale, limit / max(w, h))
    width = max(1, round(w * factor))
    height = max(1, round(h * factor))
    doc.waitForDone()
    if "layer" in opts:
        node = layer(doc, opts["layer"])
        require(
            (node.colorModel(), node.colorDepth(), sys.byteorder) == ("RGBA", "U8", "little"),
            "Isolated previews require 8-bit RGBA. Use composite preview for this document.",
        )
        require(w * h <= 24000000, "Choose a smaller layer crop")
        raw = bytes(node.projectionPixelData(x, y, w, h))
        require(len(raw) == w * h * 4, "Bad layer data")
        img = QImage(raw, w, h, w * 4, QImage.Format_ARGB32).copy()
    elif w * h > 24000000 and "region" not in opts:
        img = doc.thumbnail(width, height)
    else:
        require(w * h <= 24000000, "Choose a smaller preview region")
        img = doc.projection(x, y, w, h)
    require(not img.isNull(), "Krita returned an empty preview", "PREVIEW")
    if not native and (width, height) != (img.width(), img.height()):
        img = img.scaled(
            width,
            height,
            Qt.IgnoreAspectRatio,
            Qt.FastTransformation if factor > 1 else Qt.SmoothTransformation,
        )
    return img, [x, y, w, h]


def _preview_pixels(img):
    """Krita's incremental compositor and full merges disagree on hidden RGB.

    Canonicalize only the disposable PNG, leaving even alpha=1 colors intact.
    RGBA8888 fixes channel order independently of host endianness.
    """
    if not img.hasAlphaChannel():
        return img
    out = img.convertToFormat(QImage.Format_RGBA8888)
    bits = out.bits()
    bits.setsize(out.byteCount())
    pixels = memoryview(bits)
    for start in range(0, len(pixels), 1 << 20):
        part = pixels[start:start + (1 << 20)]
        alpha = bytes(part)[3::4]
        if 0 in alpha:
            for run in re.finditer(b"\x00+", alpha):
                a, b = run.span()
                part[4 * a:4 * b] = bytes(4 * (b - a))
    return out


def encode_png(img):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    require(_preview_pixels(img).save(buf, "PNG"), "Could not encode PNG")
    require(buf.size() <= 14 * 1024 * 1024, "Image too large, reduce max_side")
    return dict(pixels=[img.width(), img.height()], image=base64.b64encode(buf.data()).decode("ascii"))


def png_preview(doc, opts):
    img, box = preview_image(doc, opts)
    mirror = bool(opts.get("mirror"))
    if mirror:
        img = img.mirrored(True, False)
    return dict(region=box, layer=opts.get("layer"), mirror=mirror, **encode_png(img))


class Studio:
    def __init__(self, output, managed_only=False):
        self.managed_only = managed_only
        self.app = Krita.instance()
        self.output = Path(output).resolve()
        self.docs = {}
        self.trials = {}
        self.ledger = Ledger()

    def filename(self, value, suffix):
        require(
            isinstance(value, str) and 0 < len(value) < 230 and value.lower().endswith(suffix),
            f"Use a relative {suffix} filename",
        )
        parts = value.replace("\\", "/").split("/")
        require(
            all(
                p
                and p not in (".", "..")
                and not p.endswith((" ", "."))
                and not any(c in '<>:"|?*' or ord(c) < 32 for c in p)
                and not reserved(p)
                for p in parts
            ),
            "Invalid relative path",
            "PATH",
        )
        destination = self.output.joinpath(*parts).resolve()
        require(
            destination.is_relative_to(self.output) and destination.suffix.lower() == suffix,
            "Only project artwork paths are allowed",
            "PATH",
        )
        return destination

    def record(self, doc):
        rid = uid(doc.rootNode())
        if rid not in self.docs:
            self.docs[rid] = dict(doc=secrets.token_hex(8), revision=0, managed=False)
        return self.docs[rid]

    def summary(self, doc):
        return dict(
            **self.record(doc),
            title=doc.name(),
            width=doc.width(),
            height=doc.height(),
            profile=[doc.colorModel(), doc.colorDepth(), doc.colorProfile()],
            active_layer=uid(doc.activeNode()),
            modified=doc.modified(),
        )

    def current(self, opts):
        doc = self.app.activeDocument()
        require(doc is not None, "No canvas open. Use canvas with action=new.", "NO_DOCUMENT")
        rec = self.record(doc)
        require(
            opts.get("doc") == rec["doc"], "Active canvas changed. Read studio_state.", "WRONG_DOCUMENT"
        )
        require(
            not self.managed_only or rec["managed"],
            "Open or create the document with Atelier first.",
            "UNMANAGED",
        )
        require(
            opts.get("if_revision", rec["revision"]) == rec["revision"],
            "Studio revision changed.",
            "STALE",
        )
        window = self.app.activeWindow()
        view = window.activeView() if window else None
        require(view and view.document() == doc, "Waiting for the canvas view", "NO_VIEW")
        return doc, view

    def state(self):
        docs = self.app.documents()
        self.docs = {uid(d.rootNode()): self.record(d) for d in docs}
        self.ledger.forget({entry["doc"] for entry in self.docs.values()})
        active = self.app.activeDocument()
        out = dict(
            krita=self.app.version(),
            platform=sys.platform,
            output=str(self.output),
            documents=[
                self.summary(d) for d in docs if not self.managed_only or self.record(d)["managed"]
            ],
            current=self.summary(active)
            if active and (not self.managed_only or self.record(active)["managed"])
            else None,
            presets=len(self.app.resources("preset")),
            undo=self.enabled("edit_undo"),
            redo=self.enabled("edit_redo"),
            atelier=VERSION,
            references=str(self.output / "references"),
            managed_only=self.managed_only,
        )
        win = self.app.activeWindow()
        if out["current"] and win and win.activeView():
            out["brush"] = brush_state(win.activeView())
            out["mirror"] = win.activeView().canvas().mirror()
            node = active.activeNode()
            if node:
                out["layer"] = layer_info(node)
            out["selection"] = self.selection_info(active)
            out["palette"] = palette(active)
        return out

    def enabled(self, key):
        action = self.app.action(key)
        return bool(action and action.isEnabled())

    def canvas(self, opts):
        action = opts.get("action")
        if action == "mirror":
            doc, view = self.current(opts)
            canvas = view.canvas()
            canvas.setMirror(opts.get("mirror", not canvas.mirror()))
            return dict(doc=opts["doc"], mirror=canvas.mirror())
        if action == "close":
            doc, _ = self.current(opts)
            key = uid(doc.rootNode())
            require(
                self.record(doc)["managed"] and not doc.modified() and doc.fileName(),
                "Only saved, unmodified Atelier canvases can be closed.",
                "UNSAVED",
            )
            doc.close()
            self.docs.pop(key, None)
            self.ledger.forget({entry["doc"] for entry in self.docs.values()})
            return {"closed": opts["doc"]}
        require(action in ("new", "open"), "Use new, open or close")
        win = self.app.activeWindow()
        require(win, "No active window", "NO_VIEW")
        if action == "new":
            w = integer(opts.get("width", 1920), 8, 16384)
            h = integer(opts.get("height", 1080), 8, 16384)
            require(w * h <= 64000000, "Canvas exceeds 64 MP")
            title = name(opts.get("title", "Atelier"))
            bg = opts.get("background", "transparent")
            if bg != "transparent":
                bg = color(bg, {})
            doc = self.app.createDocument(w, h, title, "RGBA", "U8", "", 72.0)
            require(doc is not None, "Could not create document")
            # createDocument inserts an opaque white layer even with a transparent projection.
            # Only replace this default on a new, still private document.
            initial = doc.topLevelNodes()
            blank = doc.createNode("Paper", "paintlayer")
            require(doc.rootNode().addChildNode(blank, None), "Cannot initialize the paper layer")
            for default in initial:
                doc.rootNode().removeChildNode(default)
            doc.setBackgroundColor(QColor(bg))
            doc.setActiveNode(blank)
            doc.waitForDone()
        else:
            src = self.filename(opts.get("file"), ".kra")
            require(src.is_file(), "Missing KRA file", "PATH")
            require(
                not any(
                    d.fileName() and Path(d.fileName()).resolve() == src for d in self.app.documents()
                ),
                "Already open. Activate this document and read studio_state.",
                "ALREADY_OPEN",
            )
            doc = self.app.openDocument(str(src))
            require(doc is not None, "Failed to open KRA")
        win.addView(doc)
        self.app.setActiveDocument(doc)
        doc.waitForDone()
        self.record(doc)["managed"] = True
        info = self.summary(doc)
        info["layers"] = [layer_info(n, True) for n in doc.topLevelNodes()]
        return info

    def layers(self, doc, opts, transaction=None):
        action = opts.get("action", "list")
        if action == "list":
            return {
                "order": "bottom-to-top",
                "layers": [layer_info(c, True) for c in doc.topLevelNodes()],
            }
        ref = opts.get("layer")
        refresh = False
        if action == "ensure":
            require(isinstance(ref, str) and 0 < len(ref) <= 1024, "Provide group/path/name")
            segments = [name(part) for part in ref.split("/")]
            require(len(segments) <= 16, "Maximum group depth 16")
            n = doc.rootNode()
            created = False
            for i, segment in enumerate(segments):
                group = i < len(segments) - 1 or opts.get("group", False)
                matches = [c for c in n.childNodes() if c.name() == segment]
                require(len(matches) <= 1, "Ambiguous layer path", "LAYER")
                if matches:
                    n = matches[0]
                    require(
                        n.type() == ("grouplayer" if group else "paintlayer"),
                        "Layer type conflict",
                        "LAYER",
                    )
                else:
                    new = (
                        doc.createGroupLayer(segment)
                        if group
                        else doc.createNode(segment, "paintlayer")
                    )
                    if transaction:
                        transaction.adding(n, new)
                    require(n.addChildNode(new, None), "Could not create layer", "LAYER")
                    n = new
                    created = True
            if transaction:
                transaction.changing(n, opts)
            before = composite_properties(n)
            set_properties(n, opts)
            refresh = not created and before != composite_properties(n)
            doc.setActiveNode(n)
        else:
            n = layer(doc, ref)
            if action == "activate":
                doc.setActiveNode(n)
            elif action == "set":
                if transaction:
                    transaction.changing(n, opts)
                before = composite_properties(n)
                if "name" in opts:
                    n.setName(name(opts["name"]))
                set_properties(n, opts)
                refresh = before != composite_properties(n)
            elif action in ("duplicate", "trial"):
                copyable(n)
                trial = n.duplicate()
                trial.setName(
                    name(opts.get("name", n.name() + (" · Trial" if action == "trial" else " · Copy")))
                )
                require(n.parentNode().addChildNode(trial, n), "Unable to attach duplicate")
                doc.waitForDone()
                mask_bounds.copy_tracking(doc, n, trial)
                refresh = True
                if action == "trial":
                    self.trials[(self.record(doc)["doc"], uid(trial))] = uid(n)
                    n.setVisible(False)
                doc.setActiveNode(trial)
                n = trial
            elif action in ("move", "mask", "merge_down", "clip", "release"):
                n = edits.edit_layer(doc, n, opts, layer)
            else:
                raise Fault("INVALID", "Unknown layer action")
        if action != "activate":
            doc.setModified(True)
        # edit_layer synchronizes its own structural edits. Activation, metadata and
        # adding an empty paint layer only need the queued native jobs to finish.
        if transaction:
            transaction.refresh |= refresh
            return {"layer": layer_info(n)}
        doc.waitForDone()
        if refresh:
            doc.refreshProjection()
            doc.waitForDone()
        return {"layer": layer_info(n)}

    def history(self, doc, opts):
        action = opts.get("action")
        if action == "batches":
            return self.ledger.inspect(self.record(doc)["doc"])
        if action in ("undo_batch", "redo_batch"):
            return self.ledger.restore(self.record(doc)["doc"], doc, opts, layer, writable)
        if action in ("undo", "redo"):
            key = "edit_" + action
            require(self.enabled(key), "No " + action + " step available", "NO_STEP")
            self.app.action(key).trigger()
            doc.waitForDone()
            mask_bounds.sync_document(doc)
            doc.refreshProjection()
            return {"action": action, "steps": 1}
        require(action in ("keep", "revert"), "Choose undo, redo, keep or revert")
        trial = layer(doc, opts.get("layer"))
        pair = (self.record(doc)["doc"], uid(trial))
        require(pair in self.trials, "Unknown trial for this session", "NO_TRIAL")
        original = layer(doc, self.trials[pair])
        require(trial.parentNode() == original.parentNode(), "Trial moved to another group")
        original.setVisible(action == "revert")
        trial.setVisible(action == "keep")
        current = trial if action == "keep" else original
        doc.setActiveNode(current)
        doc.refreshProjection()
        doc.waitForDone()
        return {"layer": layer_info(current), "hidden": uid(original if action == "keep" else trial)}

    def selection_info(self, doc):
        sel = doc.selection()
        return [sel.x(), sel.y(), sel.width(), sel.height()] if sel else None

    def selection(self, doc, opts):
        action = opts.get("action", "get")
        if action == "clear":
            if doc.selection():
                self.app.action("deselect").trigger()
                doc.waitForDone()
            require(not doc.selection(), "Deselect did not take effect", "SELECTION")
        elif action == "rect":
            sel = Selection()
            sel.select(*rect_for(doc, opts), 255)
            if opts.get("radius"):
                sel.feather(integer(opts["radius"], 1, 512))
            doc.setSelection(sel)
        elif action in ("invert", "grow", "shrink", "feather"):
            sel = doc.selection()
            require(sel is not None, "Select a region first")
            sel = sel.duplicate()
            r = integer(opts.get("radius", 1), 1, 512)
            if action == "invert":
                sel.invert()
            elif action == "grow":
                sel.grow(r, r)
            elif action == "shrink":
                sel.shrink(r, r, False)
            else:
                sel.feather(r)
            doc.setSelection(sel)
        else:
            require(action == "get", "Unknown selection operation")
        doc.waitForDone()
        return {"selection": self.selection_info(doc)}

    def write_art(self, doc, opts, tool):
        suffix = ".kra" if tool == "checkpoint" else ".png"
        auto = time.strftime("checkpoints/%Y%m%d-%H%M%S-") + secrets.token_hex(3) + suffix
        dst = self.filename(opts.get("file", auto), suffix)
        same = bool(doc.fileName()) and Path(doc.fileName()).resolve() == dst
        require(
            not dst.exists() or (same and tool == "checkpoint" and opts.get("update") is True),
            "Choose a fresh filename, or update the current KRA with update=true.",
            "EXISTS",
        )
        dst.parent.mkdir(parents=True, exist_ok=True)
        doc.waitForDone()
        mask_bounds.sync_document(doc)
        doc.refreshProjection()
        doc.waitForDone()
        was = doc.batchmode()
        doc.setBatchmode(True)
        try:
            if tool == "checkpoint":
                ok = doc.save() if same else doc.saveAs(str(dst))
            else:
                config = InfoObject()
                config.setProperty("alpha", True)
                config.setProperty("forceSRGB", True)
                config.setProperty("compression", 5)
                ok = doc.exportImage(str(dst), config)
            doc.waitForDone()
        finally:
            doc.setBatchmode(was)
        require(ok and dst.is_file() and dst.stat().st_size > 0, "Krita save/export failed", "SAVE")
        return dict(path=str(dst), bytes=dst.stat().st_size)

    def dispatch(self, tool, opts):
        if tool == "canvas":
            return self.canvas(opts)
        if tool == "brushes" and opts.get("action", "list") == "list":
            query = str(opts.get("query", "")).casefold()
            names = sorted(n for n in self.app.resources("preset") if query in n.casefold())
            start = integer(opts.get("offset", 0), 0, 100000)
            return dict(
                count=len(names), presets=names[start : start + integer(opts.get("limit", 48), 1, 128)]
            )
        doc, view = self.current(opts)
        action = opts.get("action")
        if tool in ("reference", "guides"):
            if tool == "guides" and action == "draw":

                def create():
                    ref = opts.get("layer") or "Atelier · " + secrets.token_hex(3)
                    require(isinstance(ref, str), "Supply a new layer path")
                    parent = doc.rootNode()
                    for segment in ref.split("/"):
                        found = [n for n in parent.childNodes() if n.name() == name(segment)]
                        if not found:
                            break
                        parent = found[0]
                    else:
                        raise Fault("EXISTS", "Use a fresh path for the guide layer")
                    info = self.layers(doc, {"action": "ensure", "layer": ref})
                    node = layer(doc, info["layer"]["id"])
                    writable(node)
                    return node

                return desk.draw_guide(doc, view, self.app, opts, create, Batch)
            return desk.compose(doc, self.output, tool, opts, preview_image, encode_png)
        if tool in ("effects", "transform"):
            if tool == "effects":
                n, out = edits.effects(doc, self.app, opts, layer)
            elif action == "patch":
                n, out = edits.local_patch(doc, opts, layer)
                self.trials[(self.record(doc)["doc"], uid(n))] = out["original"]
            else:
                n, out = edits.transform(doc, opts, layer)
            if n:
                out["node"] = layer_info(n)
            if "preview" in opts:
                out.update(png_preview(doc, opts["preview"]))
            return out
        if tool == "brushes":
            if action == "set":
                pen = Brushes(self.app, view, palette(doc))
                pen.apply(pen.style(opts))
            else:
                require(action == "get", "Bad brushes action")
            return {"brush": brush_state(view)}
        if tool in ("paint", "fill"):
            node = layer(doc, opts.get("layer"))
            writable(node)
            batch = Batch(self.app, view, doc, node, palette(doc), tool, opts)
            doc.setActiveNode(node)
            doc.waitForDone()
            return batch
        if tool == "preview":
            return png_preview(doc, opts)
        if tool in ("layers", "selection", "history"):
            return getattr(self, tool)(doc, opts)
        if tool == "palette":
            if action == "sample":
                x = integer(opts.get("x"), 0, doc.width() - 1)
                y = integer(opts.get("y"), 0, doc.height() - 1)
                doc.waitForDone()
                pixel = doc.projection(x, y, 1, 1).pixelColor(0, 0)
                return {"color": pixel.name(), "alpha": pixel.alphaF()}
            values = palette(doc)
            if action == "set":
                entries = opts.get("colors")
                require(isinstance(entries, dict) and entries, "Supply a colors dictionary")
                values.update({name(k): color(v, {}) for k, v in entries.items()})
                require(len(values) <= 256, "Maximum of 256 swatches")
                data = json.dumps(values, ensure_ascii=False).encode("utf-8")
                require(len(data) < 65536, "Palette metadata is too large")
                doc.setAnnotation(PALETTE, "Krita Atelier", QByteArray(data))
                doc.setModified(True)
            else:
                require(action in ("get", None), "Unknown palette operation")
            return {"colors": values}
        if tool in ("checkpoint", "export"):
            return self.write_art(doc, opts, tool)
        raise Fault("INVALID", "Unknown operation")
