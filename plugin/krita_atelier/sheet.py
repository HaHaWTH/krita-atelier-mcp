"""An age comparison sheet rendered entirely off-canvas from the guide coordinates."""

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPen, QTransform

from .construction import Scaffold
from .desk import decorate
from .geometry import integer, require

INK = "#21383F"
DIM = "#50666D"
MUTED = "#64777B"
LINE = "#C5D4D2"
ACCENT = "#CC573D"
PAPER = "#FBFAF4"
HUES = ("#287476", "#316787", "#6A5986", "#955670", "#AD593E", "#2F7260", "#505F87", "#866948")


def plate(a):
    items = a.get("figures") or [dict(age=v) for v in a.get("ages", [14, 15, 16, 17, 18])]
    require(
        1 <= len(items) <= 8 and not ("ages" in a and "figures" in a), "Choose 1–8 ages or 1–8 figures"
    )
    w, h = max(1720, 256 + len(items) * 260), 1080
    limit = integer(a.get("max_side", w), 32, 4096)
    page = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    page.fill(QColor(PAPER))
    p = QPainter(page)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    def text(x, y, txt, size, c=INK, bold=False, center=False, mono=False):
        f = QFont("Consolas" if mono else "Segoe UI")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(c))
        x = x - p.fontMetrics().horizontalAdvance(txt) * 0.5 if center else x
        p.drawText(QPointF(x, y), str(txt))

    def line(x, y, u, v, c=LINE, pen=1):
        p.setPen(QPen(QColor(c), pen))
        p.drawLine(QPointF(x, y), QPointF(u, v))

    def dot(x, y, c, r=4):
        p.setBrush(QColor(c))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(x, y), r, r)

    records = []
    try:
        p.fillRect(0, 0, w, 9, QColor(INK))
        text(47, 51, "KRITA  /  ATELIER     +     FIGURE STUDIES", 18, DIM, True, mono=True)
        text(45, 108, "Proportions at equal height", 42, INK, True)
        text(w - 638, 55, "H   Crown to chin           W   Width of the head", 20, DIM)
        text(w - 638, 99, "Measure joint centers separately from clothing.", 20, DIM)
        left = 212
        span = (w - left - 44) / len(items)
        for y in (137, 212, 698, 870, 922, 974, 1022):
            line(45, y, w - 45, y, INK if y in (137, 1022) else LINE, 1.5)
        for y, txt in (
            (183, "Age"),
            (246, "Shoulder"),
            (286, "Elbow, wrist"),
            (326, "Knee, ankle"),
            (742, "Face, hand"),
            (904, "Height / H"),
            (956, "Span / W"),
            (1007, "Eye level"),
        ):
            text(76, y, txt, 20, INK, y == 183)
        for y, hue in ((239, ACCENT), (279, "#397C93"), (319, "#397C93")):
            dot(54, y, hue)
        text(46, 387, "One tick interval", 16, MUTED)
        text(46, 412, "equals one", 16, MUTED)
        text(46, 437, "head height.", 16, MUTED)
        text(46, 792, "Equal palm", 17, MUTED)
        text(46, 818, "length", 17, MUTED)
        for j, it in enumerate(items):
            x0 = left + j * span
            line(x0, 151, x0, 1011)
            mid = x0 + span * 0.5
            hue = it.get("color", HUES[j])
            label = it.get("label", str(it.get("age", 16)))
            text(mid, 185, label[:12], 24, hue, True, True)
            fig = {
                k: v for k, v in it.items() if k not in ("origin", "height", "joints", "tilt", "label")
            }
            fig.update(origin=[mid + 8, 237], height=430, color=hue)
            layout = Scaffold(
                dict(figures=[fig], labels=False, forms=True, stroke_scale=1617 / w), w, h
            )
            item = layout.result["figures"][0]
            records.append(item)
            joints = item["joints"]
            d = item["style"]
            clip = QRectF(x0 + 1, 214, span - 2, 475)
            for tag in ("crown", "chin", "pelvis", "floor"):
                y = joints[tag][1]
                line(x0 + 14, y, x0 + span - 14, y, "#E1E6E0")
            line(mid + 8, 225, mid + 8, 679, "#E0E6DF")
            decorate(p, layout, QTransform(), clip)
            for side in ("left", "right"):
                for tag in ("Shoulder", "Elbow", "Wrist", "Knee", "Ankle"):
                    pt = joints[side + tag]
                    dot(
                        *pt,
                        ACCENT if tag == "Shoulder" else "#397C93",
                        3.7 if tag == "Shoulder" else 2.55,
                    )
            # A second guide enlarged and clipped at the chin for direct facial comparison.
            half = min(68, span * 0.269)
            center = mid - half
            head = {**fig, "height": d["heads"] * 102, "origin": [center, 728]}
            close = Scaffold(
                dict(figures=[head], forms=True, labels=False, stroke_scale=1462 / w), w, h
            )
            decorate(p, close, QTransform(), QRectF(x0 + 1, 718, span * 0.52, 115))
            eye = 728 + 102 * d["eyes"]
            line(center - 37, eye, center + 37, eye, ACCENT, 1.7)
            palm = mid + half
            guide = Scaffold(
                dict(
                    hands=[
                        dict(
                            wrist=[palm, 840], axis=[palm, 782], side="left", age=item["age"], color=hue
                        )
                    ],
                    labels=False,
                    forms=True,
                    stroke_scale=1118 / w,
                ),
                w,
                h,
            )
            decorate(p, guide, QTransform(), QRectF(mid - 5, 710, span * 0.5 + 3, 149))
            for y, val in ((904, d["heads"]), (956, d["shoulders"]), (1007, d["eyes"])):
                unit = f"{val:.2f}" if y != 1007 else f"{val * 100:.1f}%"
                text(mid, y, unit, 24, hue, True, True, True)
        text(
            46,
            1059,
            "Drawing presets. Calibrate head, shoulder and hip landmarks against the character sheet.",
            18,
            DIM,
        )
        text(w - 282, 1059, "ATELIER   /   02", 18, INK, True, mono=True)
    finally:
        p.end()
    if limit != w:
        page = page.scaledToWidth(limit, Qt.SmoothTransformation)
    return page, records
