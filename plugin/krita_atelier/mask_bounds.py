"""Bound automatic Gaussian masks to the actual paint. Never replace a user's selection."""

import json
import math

from krita import Selection
from PyQt5.QtCore import QByteArray, QRect

from .geometry import require


TAG = "atelier-gaussian-bounds-v1"
TILE = 64


def _id(node):
    return node.uniqueId().toString().strip("{}")


def _read(doc):
    if TAG not in doc.annotationTypes():
        return {}
    try:
        records = json.loads(bytes(doc.annotation(TAG)))
    except (ValueError, RecursionError):
        return None
    return records if isinstance(records, dict) else None


def _save(doc, records):
    if records:
        data = json.dumps(records, separators=(",", ":")).encode("ascii")
        doc.setAnnotation(TAG, "Atelier Gaussian masks", QByteArray(data))
    elif TAG in doc.annotationTypes():
        doc.removeAnnotation(TAG)
    doc.setModified(True)


def _canvas(doc):
    return QRect(0, 0, doc.width(), doc.height())


def _target(doc, node, radius):
    bounds = node.bounds()
    if bounds.isEmpty():
        return QRect()
    # KisGaussianBlurFilter::neededRect expands by twice the half-kernel.
    # Include one spare tile so small strokes do not keep growing the mask.
    pad = 6 * math.ceil(0.3 * radius + 0.3) + TILE
    x, y, w, h = bounds.getRect()
    left = (x - pad) // TILE * TILE
    top = (y - pad) // TILE * TILE
    right = (x + w + pad + TILE - 1) // TILE * TILE
    bottom = (y + h + pad + TILE - 1) // TILE * TILE
    return QRect(left, top, right - left, bottom - top).intersected(_canvas(doc))


def automatic_selection(doc, node, radius):
    """For a first Gaussian on a static paint layer. Other stacks can move pixels."""
    if node.type() != "paintlayer" or node.animated() or node.childNodes():
        return None, None
    if _read(doc) is None:
        return None, None
    doc.waitForDone()
    rect = _target(doc, node, radius)
    sel = Selection()
    if not rect.isEmpty():
        sel.select(*rect.getRect(), 255)
    return sel, rect


def remember(doc, node, mask, rect):
    records = _read(doc)
    if records is not None:
        records[_id(mask)] = [_id(node), doc.width(), doc.height(), list(rect.getRect())]
        _save(doc, records)


def _previous(doc, node, entry):
    if not isinstance(entry, list) or len(entry) != 4:
        return None
    if entry[:3] != [_id(node), doc.width(), doc.height()]:
        return None
    values = entry[3]
    if not isinstance(values, list) or len(values) != 4:
        return None
    if not all(type(v) is int and 0 <= v <= max(doc.width(), doc.height()) for v in values):
        return None
    r = QRect(*values)
    return r if r == QRect() or (r.isValid() and _canvas(doc).contains(r)) else None


def copy_tracking(doc, original, duplicate):
    """Krita assigns fresh UUIDs to copies, including masks on nested paint layers."""
    records = _read(doc)
    if not records:
        return
    added = {}

    def copy_pair(src, dst):
        if src.type() != dst.type():
            return
        if src.type() == "filtermask":
            box = _previous(doc, src.parentNode(), records.get(_id(src)))
            if box is not None:
                added[_id(dst)] = [_id(dst.parentNode()), doc.width(), doc.height(), list(box.getRect())]
            return
        for a, b in zip(src.childNodes(), dst.childNodes()):
            copy_pair(a, b)

    copy_pair(original, duplicate)
    if added:
        _save(doc, {**records, **added})


def _strips(old, new):
    """Disjoint bands of new minus old, in chunks of at most about 1 MiB."""
    x, y, w, h = new.getRect()
    if old.isEmpty():
        bands = [(x, y, w, h)]
    else:
        a, b, c, d = old.getRect()
        bands = [
            (x, y, w, b - y),
            (x, b + d, w, y + h - b - d),
            (x, b, a - x, d),
            (a + c, b, x + w - a - c, d),
        ]
    for left, top, width, height in bands:
        if width > 0 and height > 0:
            step = max(1, 1048576 // width)
            for row in range(top, top + height, step):
                yield left, row, width, min(step, top + height - row)


def _solid(mask, boxes, value):
    for x, y, w, h in boxes:
        raw = bytes(mask.pixelData(x, y, w, h))
        if len(raw) != w * h or raw.count(value) != w * h:
            return False
    return True


def _extend(doc, mask, old, new):
    bands = list(_strips(old, new))
    # Detach on manual edits. Never fill over an edited edge or existing grey value.
    if not _solid(mask, _strips(QRect(), old), 255) or not _solid(mask, bands, 0):
        return False
    written = []
    try:
        for box in bands:
            data = b"\xff" * (box[2] * box[3])
            require(mask.setPixelData(data, *box), "Cannot extend Gaussian mask", "MASK")
            written.append(box)
    except Exception:
        for box in written:
            mask.setPixelData(bytes(box[2] * box[3]), *box)
        doc.refreshProjection()
        raise
    return True


def sync(doc, node, only=None, transaction=None):
    """Expand registered masks after painting or changing a filter. Return the number written."""
    if node.type() != "paintlayer" or node.animated() or node.locked():
        return 0
    records = _read(doc)
    if not records:
        return 0
    changed = 0
    dirty = False
    for mask in ([only] if only is not None else node.childNodes()):
        mid = _id(mask)
        old = _previous(doc, node, records.get(mid))
        if old is None or mask.type() != "filtermask" or mask.locked() or mask.animated():
            continue
        effect = mask.filter()
        gaussian = effect.name() == "gaussian blur"
        if gaussian:
            cfg = effect.configuration()
            radius = max(float(cfg.property(k)) for k in ("horizRadius", "vertRadius"))
            new = old.united(_target(doc, node, radius))
        else:
            # A replacement filter must retain the original full-canvas semantics.
            new = _canvas(doc)
        if new == old and gaussian:
            continue
        if new != old and _extend(doc, mask, old, new):
            if transaction:
                transaction.expanded(mask, old, new)
            changed += 1
            records[mid][3] = list(new.getRect())
        else:
            # The selection was customized outside Atelier.
            del records[mid]
        if not gaussian:
            records.pop(mid, None)
        dirty = True
    if dirty:
        _save(doc, records)
    return changed


def sync_document(doc):
    """Catch native edits when a history operation or a save crosses the bridge."""
    if TAG not in doc.annotationTypes():
        return 0
    pending = list(doc.topLevelNodes())
    count = 0
    while pending:
        node = pending.pop()
        if node.locked():
            continue
        if node.type() == "grouplayer":
            pending.extend(node.childNodes())
        elif node.type() == "paintlayer" and node.childNodes():
            count += sync(doc, node)
    return count
