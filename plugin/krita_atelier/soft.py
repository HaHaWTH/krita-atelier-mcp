"""A bounded, selection-aware radial dab. Pixels never come from the MCP caller."""
import math
import re
import sys

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QImage, QPainter, QRadialGradient

from .geometry import number, require


def _pair(value, minimum=-65536, maximum=65536):
    require(isinstance(value, list) and len(value) == 2, "Expected a pair of coordinates")
    return [number(v, minimum, maximum) for v in value]


def _ramp(spec, style, resolve):
    def stop(at, value, opacity):
        return dict(at=number(at, 0, 1), color=resolve(value), opacity=number(opacity, 0, 1))

    if "stops" in spec:
        require(not {"center_color", "edge_color", "center_opacity", "edge_opacity"}.intersection(spec),
                "Choose either stops or center/edge values")
        stops = spec["stops"]
        require(isinstance(stops, list) and 2 <= len(stops) <= 32, "Supply 2–32 radial stops")
        out = []
        for s in stops:
            require(isinstance(s, dict) and {"at", "color"} <= s.keys() <= {"at", "color", "opacity"},
                    "Supply at, color, and optional opacity for each stop")
            out.append(stop(s["at"], s["color"], s.get("opacity", 1)))
        require(all(a["at"] < b["at"] for a, b in zip(out, out[1:])), "Stops must increase")
        return out
    center = spec.get("center_color", style["color"])
    return [stop(0, center, spec.get("center_opacity", 1)),
            stop(1, spec.get("edge_color", center), spec.get("edge_opacity", 0))]


def _curve(kind, t):
    if kind == "linear":
        return t
    if kind == "gaussian":
        return -math.expm1(-4.5 * t * t) / -math.expm1(-4.5)
    return t * t * (3 - 2 * t)


def _gradient(stops, feather, kind):
    gradient = QRadialGradient(0, 0, 1)
    # Interpolate straight sRGB and coverage separately. Sampling the transfer
    # function in the ramp also preserves hue changes towards a transparent rim.
    if not feather:
        stops = [stops[0]]
    colors = []
    for item in stops:
        c = QColor(item["color"])
        colors.append((c.redF(), c.greenF(), c.blueF(), item["opacity"]))
    gradient.setColorAt(0, QColor.fromRgbF(*colors[0]))
    if feather:
        gradient.setColorAt(1 - feather + feather * stops[0]["at"], QColor.fromRgbF(*colors[0]))
        for i, (a, b) in enumerate(zip(stops, stops[1:])):
            width = b["at"] - a["at"]
            count = max(4, math.ceil(width * 96))
            for j in range(1, count + 1):
                t = j / count
                f = _curve(kind, t)
                c = [x + f * (y - x) for x, y in zip(colors[i], colors[i + 1])]
                gradient.setColorAt(min(1., 1 - feather + feather * (a["at"] + width * t)),
                                    QColor.fromRgbF(*c))
    gradient.setColorAt(1, QColor.fromRgbF(*colors[-1]))
    return gradient


class SoftEllipse:
    def __init__(self, doc, node, item, style, resolve):
        spec = item["soft_ellipse"]
        require(not {"path", "rect", "line", "ellipse", "dot", "spacing", "width", "pressure"}.intersection(item),
                "soft_ellipse is a standalone stroke")
        require(isinstance(spec, dict) and {"center", "radii"} <= spec.keys() <= {
            "center", "radii", "rotation", "center_color", "edge_color", "center_opacity",
            "edge_opacity", "stops", "feather", "falloff"}, "Invalid soft_ellipse parameters")
        require(not node.animated() and (node.colorModel(), node.colorDepth(), sys.byteorder)
                == ("RGBA", "U8", "little"), "Soft ellipses require static RGBA/U8 paint", "FORMAT")
        require(not (style["erase"] and node.alphaLocked()), "Cannot erase with alpha lock", "ALPHA_LOCK")
        self.cx, self.cy = _pair(spec["center"])
        self.rx, self.ry = _pair(spec["radii"], .1, 16384)
        self.angle = number(spec.get("rotation", style["rotation"]), -360, 360)
        self.strength = style["opacity"] * style["flow"]
        self.erase = style["erase"]
        feather = number(spec.get("feather", 1), 0, 1)
        kind = spec.get("falloff", "smoothstep")
        require(kind in ("smoothstep", "linear", "gaussian"), "Unknown falloff")
        stops = _ramp(spec, style, resolve)
        self.spec = dict(center=[self.cx, self.cy], radii=[self.rx, self.ry], rotation=self.angle,
                         stops=stops, feather=feather, falloff=kind)
        self.gradient = _gradient(stops, feather, kind)
        c, s = math.cos(math.radians(self.angle)), math.sin(math.radians(self.angle))
        dx = math.hypot(self.rx * c, self.ry * s)
        dy = math.hypot(self.rx * s, self.ry * c)
        self.bounds = QRectF(self.cx - dx, self.cy - dy, dx * 2, dy * 2)
        self.box = self.bounds.toAlignedRect().intersected(QRectF(0, 0, doc.width(), doc.height()).toRect())
        self.area = max(0, self.box.width()) * max(0, self.box.height())
        require(self.area <= 24000000, "Soft ellipse exceeds 24 MP", "LARGE")

    def boundingRect(self):
        return self.bounds

    def _tile(self, node, selection, x, y, w, h):
        # A pale dab over transparency can lose most of its color precision
        # in a premultiplied U8 buffer. Keep 16-bit channels until writeback.
        dab = QImage(w, h, QImage.Format_RGBA64_Premultiplied)
        dab.fill(Qt.transparent)
        p = QPainter(dab)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(self.cx - x, self.cy - y)
            p.rotate(self.angle)
            p.scale(self.rx, self.ry)
            p.setPen(Qt.NoPen)
            p.setOpacity(self.strength)
            p.setBrush(self.gradient)
            p.drawEllipse(QRectF(-1, -1, 2, 2))
            if selection is not None:
                mask = bytes(selection.pixelData(x, y, w, h))
                require(len(mask) == w * h, "Could not read selection", "SELECTION")
                p.resetTransform()
                p.setOpacity(1)
                p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                p.drawImage(0, 0, QImage(mask, w, h, w, QImage.Format_Alpha8))
        finally:
            p.end()
        coverage = dab.convertToFormat(QImage.Format_Alpha8)
        alpha = coverage.constBits().asstring(coverage.byteCount())
        if coverage.bytesPerLine() != w:
            alpha = b"".join(alpha[y0:y0+w] for y0 in range(0, len(alpha), coverage.bytesPerLine()))
        if not any(alpha):
            return
        raw = bytes(node.pixelData(x, y, w, h))
        require(len(raw) == 4 * w * h, "Could not read paint layer", "PAINT")
        img = QImage(raw, w, h, w * 4, QImage.Format_ARGB32).convertToFormat(QImage.Format_RGBA64_Premultiplied)
        p = QPainter(img)
        try:
            if self.erase:
                p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
            elif node.alphaLocked():
                p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            p.drawImage(0, 0, dab)
        finally:
            p.end()
        # Qt's premultiplied blend path can round trip low-alpha pixels. Preserve
        # all bytes outside the dab, including hidden RGB under a zero selection.
        output = img.convertToFormat(QImage.Format_ARGB32)
        result = bytearray(output.constBits().asstring(len(raw)))
        for run in re.finditer(b"\x00+", alpha):
            a, b = run.span()
            result[4*a:4*b] = raw[4*a:4*b]
        if result != raw:
            require(node.setPixelData(bytes(result), x, y, w, h), "Soft ellipse write failed", "PAINT")
            return True
        return False

    def paint(self, doc, node):
        if not self.strength or not self.area:
            return
        doc.waitForDone()
        selection = doc.selection()
        left, top, w, h = self.box.getRect()
        # A stroke is the smallest unit acknowledged by Batch. A failed second
        # tile must leave the first one unchanged, even with batch_history off.
        prior = None
        if w > 1024 or h > 1024:
            prior = node.clone()
            require(prior, "Could not snapshot multi-tile dab", "HISTORY")
        written = []
        try:
            for y in range(top, top + h, 1024):
                for x in range(left, left + w, 1024):
                    box = (x, y, min(1024, left + w - x), min(1024, top + h - y))
                    if self._tile(node, selection, *box):
                        written.append(box)
        except Exception:
            for box in written:
                require(node.setPixelData(prior.pixelData(*box), *box), "Dab rollback failed", "ROLLBACK")
            raise
