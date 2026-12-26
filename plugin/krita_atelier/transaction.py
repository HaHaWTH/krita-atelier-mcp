"""One bounded, reversible edit on the Krita UI thread. No nested RPC or file operations."""
import hashlib
import zlib

from PyQt5.QtCore import QCoreApplication, QEvent, QRect, QUuid

from . import edits, mask_bounds
from .brush import Batch, STYLES
from .geometry import Fault, number, require
from .ledger import Ledger, profile
from .studio import BLENDS, layer, palette, png_preview, uid, writable

_PROPS = {
    "name": ("name", "setName"),
    "opacity": ("opacity", "setOpacity"),
    "visible": ("visible", "setVisible"),
    "blend": ("blendingMode", "setBlendingMode"),
    "inherit_alpha": ("inheritAlpha", "setInheritAlpha"),
    "alpha_lock": ("alphaLocked", "setAlphaLocked"),
    "collapsed": ("collapsed", "setCollapsed"),
}
_LIMIT = 128 * 1024 * 1024


def _validate(opts):
    require(opts.keys() <= {"doc", "if_revision", "op_id", "steps", "preview", "record_frame"},
            "Unexpected transaction field")
    steps = opts.get("steps")
    require(isinstance(steps, list) and 1 <= len(steps) <= 64, "Supply 1–64 steps")
    total = 0
    for i, step in enumerate(steps):
        require(isinstance(step, dict) and isinstance(step.get("layer"), str)
                and 0 < len(step["layer"]) <= 1024, f"Missing layer at step {i}")
        tool, action = step.get("tool"), step.get("action")
        allowed = {"tool", "layer"}
        if tool == "layers":
            require(action in ("ensure", "set"), "Expected layers.ensure or layers.set")
            allowed.update(_PROPS, ["action"])
            if action == "ensure":
                allowed.remove("name")
                allowed.add("group")
            if "opacity" in step:
                number(step["opacity"], 0, 1)
            if "blend" in step:
                require(step["blend"] in BLENDS, "Unsupported blend mode")
        elif tool in ("paint", "fill"):
            allowed.update(STYLES, ["strokes", "fast"])
            strokes = step.get("strokes")
            require(isinstance(strokes, list) and strokes, "Missing strokes")
            total += len(strokes)
            require(total <= 512, "A transaction accepts up to 512 strokes", "LARGE")
        elif tool == "effects":
            require(action == "filter" and step.get("filter") in ("gaussian", "hsl", "invert", "desaturate"),
                    "Expected effects.filter with a supported filter")
            allowed.update(["action", "name", "mask", "filter", "selection", "mask_scope",
                            "radius", "hue", "saturation", "lightness"])
            require(not ("mask" in step and ("name" in step or "selection" in step or "mask_scope" in step)),
                    "An existing filter keeps its name and selection")
        else:
            raise Fault("INVALID", f"Unsupported transaction step {i}")
        require(step.keys() <= allowed, f"Unexpected field at step {i}")
        for field in {"visible", "inherit_alpha", "alpha_lock", "collapsed", "group", "selection", "fast"} & step.keys():
            require(type(step[field]) is bool, f"Expected boolean for {field}")


def _read(n, fields):
    return {k: getattr(n, _PROPS[k][0])() for k in fields}


def _write(n, props):
    for k, v in props.items():
        getattr(n, _PROPS[k][1])(v)


def _guard(condition):
    require(condition, "Transaction targets changed since this edit", "HISTORY_CONFLICT")


def _node(doc, key):
    node = doc.rootNode() if key == uid(doc.rootNode()) else doc.nodeByUniqueID(QUuid(key))
    _guard(node is not None)
    n = node
    while n.parentNode():
        _guard(not n.locked())
        n = n.parentNode()
    return node


def _children(parent):
    return tuple(uid(n) for n in parent.childNodes())


def _filter_state(f):
    return f.name(), f.configuration().properties()


def _signature(doc, n):
    """Fingerprint an added subtree before detaching it, including customized masks."""
    fields = set(_PROPS)
    if n.type() != "paintlayer":
        fields.discard("alpha_lock")
    state = [uid(n), n.type(), n.locked(), _read(n, fields), n.animated()]
    cost = 4096
    if n.type() == "grouplayer":
        state.append(n.passThroughMode())
    elif n.type() in ("paintlayer", "filtermask"):
        is_mask = n.type() == "filtermask"
        box = QRect(0, 0, doc.width(), doc.height()) if is_mask else n.bounds()
        channels = 1 if is_mask else 4
        state.extend([box.getRect(), profile(doc, n)])
        if is_mask:
            state.append(_filter_state(n.filter()))
        require(box.width() * box.height() * channels <= _LIMIT,
                "Layer exceeds transaction history budget", "LARGE")
        digest = hashlib.sha256()
        for strip in mask_bounds._strips(QRect(), box):
            raw = bytes(n.pixelData(*strip))
            require(len(raw) == strip[2] * strip[3] * channels, "Incomplete node snapshot", "HISTORY")
            digest.update(raw)
            # Account for ink and active selection tiles, not the whole projection.
            if is_mask:
                for j in range(0, len(raw), 4096):
                    block = raw[j:j+4096]
                    if block.count(0) != len(block):
                        cost += len(block)
            else:
                cost += len(raw)
        state.append(digest.digest())
    else:
        raise Fault("HISTORY_CONFLICT", "Created layer gained an unexpected child")
    for child in n.childNodes():
        desc, size = _signature(doc, child)
        state.append(desc)
        cost += size
    return state, cost


def _restore_snapshot(n, prior):
    area = n.bounds().united(prior.bounds())
    for box in mask_bounds._strips(QRect(), area):
        old = prior.pixelData(*box)
        if n.pixelData(*box) != old:
            require(n.setPixelData(old, *box), "Rollback paint failed", "ROLLBACK")


def _children_set(doc, parent, ordered):
    # Node.remove() recursively destroys child masks. Reorder by identity instead.
    parent.setChildNodes(ordered)
    doc.waitForDone()
    require(_children(parent) == tuple(map(uid, ordered)), "Layer tree update failed", "HISTORY")


class Transition:
    """Only changed fields, paint tiles, detached additions and Gaussian bands survive commit."""
    layer = None

    def __init__(self, doc, key, count):
        self.key, self.count = key, count
        self.layers = []
        self.cost = 0
        self.geometry = doc.width(), doc.height(), doc.colorModel(), doc.colorDepth(), doc.colorProfile()
        self.active = [uid(doc.activeNode()), None]
        self.props = {}
        self.paint = {}
        self.filters = {}
        self.groups = {}
        self.signatures = {}
        self.bands = {}
        self.annotations = {}

    def check(self, doc, side):
        _guard((doc.width(), doc.height(), doc.colorModel(), doc.colorDepth(), doc.colorProfile()) == self.geometry)
        for key, (before, after, added) in self.groups.items():
            parent = _node(doc, key)
            _guard(_children(parent) == (before, after)[side])
            for child in added:
                _guard((uid(child.parentNode()) == key) if side else child.parentNode() is None)
                if side:
                    _guard(_signature(doc, _node(doc, uid(child)))[0] == self.signatures[uid(child)])
        for key, pair in self.props.items():
            expected = pair[side]
            _guard(_read(_node(doc, key), expected) == expected)
        for key, pair in self.filters.items():
            n = _node(doc, key)
            _guard(n.type() == "filtermask" and _filter_state(n.filter()) == _filter_state(pair[side]))
        for key, delta in self.paint.items():
            n = _node(doc, key)
            _guard(n.type() == "paintlayer" and not n.animated() and profile(doc, n) == delta.profile)
            for tile in delta.tiles:
                _guard(bytes(n.pixelData(*tile[0])) == zlib.decompress(tile[1 + side]))
        if self.annotations:
            records = mask_bounds._read(doc)
            _guard(records is not None and all(records.get(k) == pair[side] for k, pair in self.annotations.items()))
        for key, bands in self.bands.items():
            _guard(mask_bounds._solid(_node(doc, key), bands, 255 * side))

    def apply(self, doc, side):
        # Reapply either complete endpoint, including on a partial native-write failure.
        for key, (before, after, added) in self.groups.items():
            parent = _node(doc, key)
            order = (before, after)[side]
            if _children(parent) != order:
                children = {uid(n): n for n in parent.childNodes() + added}
                _children_set(doc, parent, [children[k] for k in order])
        for key, pair in self.props.items():
            _write(_node(doc, key), pair[side])
        for key, pair in self.filters.items():
            _node(doc, key).setFilter(pair[side])
        for key, delta in self.paint.items():
            n = _node(doc, key)
            for tile in delta.tiles:
                require(n.setPixelData(zlib.decompress(tile[1 + side]), *tile[0]), "Restore paint failed", "HISTORY")
        for key, bands in self.bands.items():
            n = _node(doc, key)
            for box in bands:
                require(n.setPixelData(bytes([255 * side]) * (box[2] * box[3]), *box),
                        "Restore mask failed", "HISTORY")
        if self.annotations:
            records = mask_bounds._read(doc)
            for key, pair in self.annotations.items():
                if pair[side] is None:
                    records.pop(key, None)
                else:
                    records[key] = pair[side]
            mask_bounds._save(doc, records)
        if self.active[side]:
            target = doc.nodeByUniqueID(QUuid(self.active[side]))
            if target:
                doc.setActiveNode(target)
        doc.refreshProjection()
        doc.waitForDone()

    def restore(self, doc, back):
        doc.waitForDone()
        self.check(doc, int(back))
        try:
            self.apply(doc, int(not back))
        except Exception:
            self.apply(doc, int(back))
            raise
        doc.setModified(True)

class Transaction:
    def __init__(self, studio, doc, view, key, steps):
        self.studio, self.doc, self.view = studio, doc, view
        self.entry = Transition(doc, key, len(steps))
        self.modified = doc.modified()
        self.tracking = mask_bounds._read(doc)
        self.created = set()
        self.before = {}
        self.prior = {}
        self.filters = {}
        self.dirty = {}
        self.refresh = False
        self.strokes = self.segments = self.pixels = 0
        self.expansions = 0
        self.results = []
        self.resolved = []

    def adding(self, parent, n):
        edits.unlocked(parent)
        require(n and len(self.created) < 128, "Too many new layers in transaction", "LARGE")
        self.created.add(uid(n))
        if uid(parent) not in self.created:
            groups = self.entry.groups
            if uid(parent) not in groups:
                groups[uid(parent)] = [_children(parent), None, []]
            groups[uid(parent)][2].append(n)

    def changing(self, n, opts):
        edits.unlocked(n)
        fields = set(_PROPS).intersection(opts)
        require("alpha_lock" not in fields or n.type() == "paintlayer", "Alpha lock requires a paint layer")
        if uid(n) not in self.created and fields:
            saved = self.before.setdefault(uid(n), {})
            saved.update(_read(n, fields.difference(saved)))

    def changing_filter(self, mask):
        require(not mask.animated(), "Animated mask", "FORMAT")
        if uid(mask) not in self.created:
            self.filters.setdefault(uid(mask), mask.filter())
        self.dirty[uid(mask.parentNode())] = mask.parentNode()

    def expanded(self, mask, old, new):
        if uid(mask) not in self.created:
            self.entry.bands.setdefault(uid(mask), []).extend(mask_bounds._strips(old, new))

    def paint(self, step):
        doc = self.doc
        node = layer(doc, step["layer"])
        writable(node)
        require(not node.animated() and (node.colorModel(), node.colorDepth()) == ("RGBA", "U8"),
                "Transaction paint needs static RGBA/U8", "FORMAT")
        batch = Batch(self.studio.app, self.view, doc, node, palette(doc), step["tool"], step)
        self.segments += batch.segments
        self.pixels += batch.soft_pixels
        require(self.segments <= 6144 and self.pixels <= 96000000, "Split this transaction", "LARGE")
        doc.setActiveNode(node)
        doc.waitForDone()
        require(uid(doc.activeNode()) == uid(node), "Krita rejected paint target", "TARGET_CHANGED")
        key = uid(node)
        if key not in self.created and key not in self.prior:
            snapshot = node.clone()
            require(snapshot, "Could not back up paint layer", "HISTORY")
            self.prior[key] = snapshot, profile(doc, node)
        try:
            batch.suspend()
            while batch.done < len(batch.jobs):
                batch.step()
        finally:
            doc.waitForDone()
            batch.resume_filters()
            if batch.pen.last is not None:
                batch.pen.restore()
        doc.waitForDone()
        self.dirty[key] = node
        self.refresh |= bool(batch.raw_dirty or batch.suspended)
        self.strokes += batch.done
        self.resolved.append({**step, "strokes": batch.specs})
        return dict(layer_id=key, completed=batch.done, segments=batch.segments)

    def run_step(self, step):
        tool = step["tool"]
        if tool == "layers":
            info = self.studio.layers(self.doc, step, transaction=self)
            result = dict(layer_id=info["layer"]["id"])
        elif tool == "effects":
            mask, info = edits.effects(self.doc, self.studio.app, step, layer, transaction=self)
            result = dict(layer_id=uid(mask), **info)
        else:
            result = self.paint(step)
        if tool in ("layers", "effects"):
            self.resolved.append(step)
        self.results.append(dict(tool=tool, **result))

    def seal(self):
        doc, entry = self.doc, self.entry
        doc.waitForDone()
        for node in self.dirty.values():
            self.expansions += mask_bounds.sync(doc, node, transaction=self)
        self.refresh |= bool(self.expansions)
        for key, (prior, origin) in self.prior.items():
            node = _node(doc, key)
            require(profile(doc, node) == origin, "Layer format changed", "HISTORY")
            delta = Ledger.delta(entry.key, key, self.strokes, origin, prior, node)
            require(delta is not None, "Paint exceeds transaction history budget", "LARGE")
            if delta:
                entry.paint[key] = delta
                entry.cost += delta.cost
        for key, old in self.before.items():
            new = _read(_node(doc, key), old)
            fields = {k for k in old if old[k] != new[k]}
            if fields:
                entry.props[key] = [{k: data[k] for k in fields} for data in (old, new)]
        for key, original in self.filters.items():
            current = _node(doc, key).filter()
            if _filter_state(original) != _filter_state(current):
                entry.filters[key] = original, current
        for parent, group in entry.groups.items():
            group[1] = _children(_node(doc, parent))
            for added in group[2]:
                sig, size = _signature(doc, added)
                entry.signatures[uid(added)] = sig
                entry.cost += size
        current = mask_bounds._read(doc)
        if self.tracking is not None and current is not None:
            for key in self.tracking.keys() | current.keys():
                if self.tracking.get(key) != current.get(key):
                    entry.annotations[key] = self.tracking.get(key), current.get(key)
        entry.layers = list(dict.fromkeys([r["layer_id"] for r in self.results]))
        entry.cost += 1024 * len(entry.layers)
        require(entry.cost <= _LIMIT, "Split the transaction to stay within 128 MiB history", "LARGE")
        entry.active[1] = uid(doc.activeNode())
        if self.refresh:
            doc.refreshProjection()
        doc.waitForDone()
        return bool(entry.groups or entry.paint or entry.props or entry.filters or entry.bands or entry.annotations)

    def rollback(self):
        doc, entry = self.doc, self.entry
        doc.waitForDone()
        for key, (prior, _) in self.prior.items():
            _restore_snapshot(_node(doc, key), prior)
        for key, fields in self.before.items():
            _write(_node(doc, key), fields)
        for key, f in self.filters.items():
            _node(doc, key).setFilter(f)
        for key, bands in entry.bands.items():
            mask = _node(doc, key)
            for box in bands:
                require(mask.setPixelData(bytes(box[2] * box[3]), *box), "Rollback mask failed", "ROLLBACK")
        for key, (before, _, added) in entry.groups.items():
            parent = _node(doc, key)
            if _children(parent) != before:
                ids = {uid(n) for n in added}
                _children_set(doc, parent, [n for n in parent.childNodes() if uid(n) not in ids])
        if self.tracking is not None and self.tracking != mask_bounds._read(doc):
            mask_bounds._save(doc, self.tracking)
        if entry.active[0]:
            active = doc.nodeByUniqueID(QUuid(entry.active[0]))
            if active:
                doc.setActiveNode(active)
        if self.before or self.filters or self.prior or self.created:
            doc.refreshProjection()
            doc.waitForDone()
        self.restore_modified()

    def restore_modified(self):
        # Native layer signals post queued slots after waitForDone. Flush those
        # slots before restoring a clean flag, without taking new input events.
        if not self.modified:
            QCoreApplication.sendPostedEvents(None, QEvent.MetaCall)
        self.doc.setModified(self.modified)


def execute(studio, opts, key):
    _validate(opts)
    doc, view = studio.current(opts)
    doc.waitForDone()
    tx = Transaction(studio, doc, view, key, opts["steps"])
    stage = "commit"
    try:
        for idx, step in enumerate(opts["steps"]):
            stage = f"step {idx}"
            tx.run_step(step)
        stage = "commit"
        changed = tx.seal()
        result = dict(completed=len(tx.results), steps=tx.results, strokes=tx.strokes,
                      segments=tx.segments, expanded_masks=tx.expansions, reversible=changed,
                      projection_update="full" if tx.refresh else "incremental",
                      projection_refreshes=int(tx.refresh))
        if "preview" in opts:
            stage = "preview"
            result.update(png_preview(doc, opts["preview"]))
        if changed:
            doc.setModified(True)
            studio.ledger.push(opts["doc"], tx.entry)
        else:
            tx.restore_modified()
        return result, tx.resolved
    except Exception as err:
        try:
            tx.rollback()
        except Exception as restore:
            raise Fault("ROLLBACK", f"{stage}: {err}. Rollback failed: {restore}") from restore
        failure = Fault(getattr(err, "code", "KRITA"), f"Rolled back at {stage}: {err}")
        failure.rolled_back = True
        failure.stage = stage
        raise failure from err
