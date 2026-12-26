"""Per-document, local undo for paint batches. All bytes originate in this document."""

import zlib
from collections import defaultdict
from dataclasses import dataclass

from PyQt5.QtCore import QRect

from . import mask_bounds
from .geometry import require


@dataclass
class Entry:
    key: str
    layer: str
    count: int
    profile: tuple
    tiles: list
    cost: int


def profile(doc, node):
    return (
        doc.width(),
        doc.height(),
        node.colorModel(),
        node.colorDepth(),
        node.colorProfile(),
        node.position().x(),
        node.position().y(),
    )


class Ledger:
    # COW snapshot during the batch. Compress only tiles actually changed once it completes.
    def __init__(self):
        self.stacks = defaultdict(lambda: ([], []))
        self.order = []
        self.bytes = 0

    def forget(self, live):
        for key in list(self.stacks):
            if key not in live:
                for stack in self.stacks.pop(key):
                    self.clear(stack)

    def clear(self, stack):
        while stack:
            entry = stack.pop()
            self.bytes -= entry.cost
            self.order.remove(entry)

    def begin(self, batch, enabled):
        node = batch.node
        batch.backup = None
        if not enabled or node.animated() or (node.colorModel(), node.colorDepth()) != ("RGBA", "U8"):
            return
        batch.doc.waitForDone()
        batch.origin = profile(batch.doc, node)
        batch.backup = node.clone()
        require(batch.backup, "Could not snapshot the target layer", "HISTORY")

    def finish(self, doc_id, key, node_id, batch):
        undo, redo = self.stacks[doc_id]
        if batch.done:
            self.clear(redo)
        prior, n = batch.backup, batch.node
        if not prior or not batch.done:
            return False
        if profile(batch.doc, n) != batch.origin:
            return False
        entry = self.delta(key, node_id, batch.done, batch.origin, prior, n)
        return self.push(doc_id, entry) if entry else False

    @staticmethod
    def delta(key, node_id, count, origin, prior, n):
        area = prior.bounds().united(n.bounds())
        if area.width() * area.height() > 90000000:
            return None
        tiles = []
        cost = 0
        for y in range(area.y(), area.y() + area.height(), 256):
            for x in range(area.x(), area.x() + area.width(), 256):
                box = QRect(x, y, 256, 256).intersected(area).getRect()
                a = prior.pixelData(*box)
                b = n.pixelData(*box)
                if a == b:
                    continue
                require(len(a) == len(b) == box[2] * box[3] * 4, "Layer snapshot failed", "HISTORY")
                old, new = zlib.compress(bytes(a), 1), zlib.compress(bytes(b), 1)
                tiles.append((box, old, new))
                cost += len(old) + len(new)
                if cost > 128 * 1024 * 1024:
                    return None
        return Entry(key, node_id, count, origin, tiles, cost) if tiles else False

    def push(self, doc_id, entry):
        undo, redo = self.stacks[doc_id]
        self.clear(redo)
        undo.append(entry)
        self.order.append(entry)
        self.bytes += entry.cost
        while self.bytes > 192 * 1024 * 1024 or len(self.order) > 64:
            victim = self.order.pop(0)
            for stacks in self.stacks.values():
                for stack in stacks:
                    if victim in stack:
                        # Removing a future transition also invalidates older dependents.
                        i = stack.index(victim)
                        stack.pop(i)
                        discard = stack[:i]
                        del stack[:i]
                        self.clear(discard)
            self.bytes -= victim.cost
        return True

    def inspect(self, key):
        def info(stack):
            return [dict(batch=v.key, layer=v.layer, completed=v.count,
                         **({"transaction": True, "layers": v.layers} if v.layer is None else {}))
                    for v in reversed(stack)]

        undo, redo = self.stacks[key]
        return dict(undo=info(undo), redo=info(redo), bytes=self.bytes)

    def restore(self, doc_id, doc, opts, lookup, writable):
        back = opts["action"] == "undo_batch"
        source, dest = self.stacks[doc_id][:: 1 if back else -1]
        require(source, "No batch in that direction", "NO_STEP")
        entry = source[-1]
        require(opts.get("batch", entry.key) == entry.key, "Expected another batch", "STALE")
        if entry.layer is None:
            require("layer" not in opts, "Use batch to target a whole transaction", "STALE")
            entry.restore(doc, back)
            dest.append(source.pop())
            return dict(batch=entry.key, layers=entry.layers, completed=entry.count,
                        action=opts["action"], transaction=True)
        node = lookup(doc, entry.layer)
        if opts.get("layer"):
            require(lookup(doc, opts["layer"]) == node, "Expected another layer", "STALE")
        writable(node)
        doc.waitForDone()
        require(
            not node.animated() and profile(doc, node) == entry.profile,
            "Layer geometry or format changed",
            "HISTORY_CONFLICT",
        )
        before, after = (2, 1) if back else (1, 2)
        for tile in entry.tiles:
            require(
                bytes(node.pixelData(*tile[0])) == zlib.decompress(tile[before]),
                "The affected tiles changed since this batch",
                "HISTORY_CONFLICT",
            )
        done = 0
        try:
            for tile in entry.tiles:
                require(
                    node.setPixelData(zlib.decompress(tile[after]), *tile[0]),
                    "Restore failed",
                    "HISTORY",
                )
                done += 1
            mask_bounds.sync(doc, node)
            doc.refreshProjection()
            doc.waitForDone()
        except Exception:
            for tile in entry.tiles[:done]:
                node.setPixelData(zlib.decompress(tile[before]), *tile[0])
            doc.refreshProjection()
            raise
        dest.append(source.pop())
        doc.setModified(True)
        return dict(batch=entry.key, layer_id=entry.layer, completed=entry.count, action=opts["action"])
