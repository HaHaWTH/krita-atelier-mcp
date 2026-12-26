"""Composite references and guides on a transient QImage; never import a reference layer."""

import math
from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QColor,
    QFont,
    QImage,
    QImageReader,
    QPainter,
    QPen,
    QPolygonF,
    QTransform,
)

from .construction import DESIGNS, Scaffold, design, landmarks, metrics
from .edits import coord
from .geometry import integer, number, require

FORMATS = (".png", ".jpg", ".jpeg", ".webp")


def refroot(base):
    root = (base / "references").resolve()
    require(root.is_relative_to(base), "Invalid reference directory", "PATH")
    root.mkdir(exist_ok=True)
    return root


def read_ref(root, filename):
    require(
        isinstance(filename, str)
        and filename
        and ":" not in filename
        and not Path(filename).is_absolute()
        and ".." not in Path(filename).parts,
        "Use a relative reference filename",
        "PATH",
    )
    path = (root / filename).resolve()
    require(
        path.is_relative_to(root) and path.suffix.lower() in FORMATS and path.is_file(),
        "Choose a local image under references/",
        "PATH",
    )
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    require(
        size.isValid() and size.width() * size.height() <= 72000000, "Reference is too large or invalid"
    )
    pic = reader.read()
    require(not pic.isNull(), "Cannot decode reference")
    return pic


def placement(src, dest):
    p, q = map(coord, src)
    u, v = map(coord, dest)
    require(math.dist(p, q) > 0.01 and math.dist(u, v) > 0.01, "Anchor pairs need two distinct points")
    scale = math.dist(u, v) / math.dist(p, q)
    angle = math.degrees(math.atan2(v[1] - u[1], v[0] - u[0]) - math.atan2(q[1] - p[1], q[0] - p[0]))
    matrix = QTransform().translate(*u).rotate(angle).scale(scale, scale).translate(-p[0], -p[1])
    return matrix, dict(scale=scale, degrees=angle, offset=[matrix.dx(), matrix.dy()])


def fit(box, panel):
    ratio = min(panel.width() / box.width(), panel.height() / box.height())
    p, q = panel.center(), box.center()
    return QTransform().translate(p.x(), p.y()).scale(ratio, ratio).translate(-q.x(), -q.y())


def decorate(painter, scene, matrix, clip):
    painter.save()
    painter.setClipRect(clip)
    painter.setRenderHint(QPainter.Antialiasing)
    scale = math.hypot(matrix.m11(), matrix.m12())
    for col, line, sz, alpha in scene.lines:
        painter.setOpacity(alpha)
        painter.setPen(
            QPen(QColor(col), max(0.8, min(8, sz * scale)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        )
        painter.drawPolyline(QPolygonF([matrix.map(QPointF(*p)) for p in line]))
    painter.setOpacity(1.0)
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(max(11, min(21, int(clip.width() / 68))))
    painter.setFont(font)
    fm = painter.fontMetrics()
    for col, pt, text in scene.labels:
        point = matrix.map(QPointF(*pt))
        if not clip.contains(point):
            continue
        span = fm.horizontalAdvance(text) + 14
        x = max(clip.left(), min(clip.right() - span, point.x() + 4))
        y = max(clip.top(), min(clip.bottom() - fm.height() - 4, point.y() - fm.height() * 0.5))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(26, 31, 50, 210))
        painter.drawRoundedRect(QRectF(x, y, span, fm.height() + 4), 4, 4)
        painter.setPen(QColor("#fffaf1"))
        painter.drawText(QPointF(x + 6, y + fm.ascent() + 2), text)
    painter.restore()


def compose(doc, base, kind, a, render, encode):
    action = a.get("action", "pair" if kind == "reference" else "preview")
    if kind == "guides" and action == "presets":
        return dict(
            presets=[dict(age=row[0], **design(row[0])) for row in DESIGNS],
            units="shoulders, hips and neck in head widths; arm and legs in standing heights; eyes measured down from crown",
        )
    if kind == "guides" and action == "sheet":
        from .sheet import plate

        frame, figures = plate(a)
        return dict(figures=figures, **encode(frame))
    if kind == "reference" and action == "list":
        root = refroot(base)
        files = sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.suffix.lower() in FORMATS and p.is_file() and p.resolve().is_relative_to(root)
        )
        return dict(root=str(root), files=files[:256], count=len(files))
    if kind == "reference" and action == "analyze":
        from .analysis import analyze
        ref = read_ref(refroot(base), a["file"]) if "file" in a else None
        return analyze(doc, a, ref, render, encode, fit, placement)
    scene = Scaffold(a, doc.width(), doc.height())
    meta = scene.result
    ref = None
    if kind == "reference":
        rp = landmarks(a.get("landmarks", {}))
        stats = metrics(rp)
        meta["reference_metrics"] = stats
        meta["difference"] = {
            k: round(v - stats[k], 4) for k, v in meta["metrics"].items() if k in stats
        }
        if action != "measure" or a.get("file"):
            ref = read_ref(refroot(base), a.get("file"))
            meta["reference_size"] = [ref.width(), ref.height()]
        refmarks = Scaffold(
            dict(points=rp, labels=a.get("labels", True)), *(meta.get("reference_size", [1, 1]))
        )
    if action == "measure":
        return meta
    require(
        action in (("pair", "overlay") if ref else ("preview",)), "Unknown reference or guide action"
    )
    pair = action == "pair"
    limit = integer(a.get("max_side", 1600), 32, 4096)
    require(not pair or limit >= 70, "Pair view needs max_side >= 70")
    opts = dict(a, max_side=(limit - 6) // 2 if pair else limit, mirror=False)
    canvas, bounds = render(doc, opts)
    crop = QRectF(*bounds)
    w, h = canvas.width(), canvas.height()
    frame = QImage((w * 2 + 6 if pair else w), h, QImage.Format_ARGB32_Premultiplied)
    frame.fill(QColor("#262836") if pair else Qt.transparent)
    mirror = bool(a.get("mirror"))
    panel = QRectF(0, 0, w, h)
    view = (
        QTransform()
        .translate(w if mirror else 0, 0)
        .scale((-1 if mirror else 1) * w / crop.width(), h / crop.height())
        .translate(-crop.x(), -crop.y())
    )
    if ref:
        refbox = QRectF(0, 0, ref.width(), ref.height())
        if "reference_region" in a:
            rect = QRectF(*a["reference_region"])
            require(rect.isValid() and refbox.contains(rect), "Reference crop outside the image")
            refbox = rect
        require(("anchors" in a) == ("target" in a), "Supply both anchors and target")
        if "anchors" in a:
            mapping, meta["alignment"] = placement(a["anchors"], a["target"])
        else:
            mapping = fit(refbox, crop)
    painter = QPainter(frame)
    try:
        painter.drawImage(0, 0, canvas.mirrored(True, False) if mirror else canvas)
        if ref:
            dx = w + 6 if pair else 0
            other = panel.translated(dx, 0)
            matrix = mapping * view * QTransform.fromTranslate(dx, 0)
            painter.save()
            painter.setClipRect(other)
            painter.setOpacity(number(a.get("opacity", 1 if pair else 0.44), 0, 1))
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.setWorldTransform(matrix)
            painter.drawImage(refbox, ref, refbox)
            painter.restore()
            decorate(painter, refmarks, matrix, other)
            meta["panels"] = ["canvas", "reference"] if pair else ["overlay"]
        decorate(painter, scene, view, panel)
    finally:
        painter.end()
    return dict(**meta, region=bounds, mirror=mirror, **encode(frame))


def draw_guide(doc, view, app, a, create, batch_type):
    scene = Scaffold(a, doc.width(), doc.height())
    strokes = []
    for c, pts, sz, alpha in scene.lines:
        path = []
        for p, q in zip(pts, pts[1:]):
            line = clipped(p, q, doc.width(), doc.height())
            if not line:
                continue
            part = " ".join(str(round(u, 3)) for u in line)
            path.append("M " + part)
        if path and alpha > 0:
            strokes.append(dict(path=" ".join(path), size=sz, color=c, opacity=alpha))
    require(
        0 < len(strokes) <= 512, "Guide has no visible segments, or too many. Split into 1–512 strokes."
    )
    require("b) Basic-1" in app.resources("preset"), "Required Basic-1 preset missing", "PRESET")
    require(
        not doc.selection() and not view.canvas().wrapAroundMode() and not view.globalAlphaLock(),
        "Clear selection, wrap mode and global alpha lock first",
    )
    node = create()
    batch = batch_type(
        app, view, doc, node, {}, "paint", dict(strokes=strokes, brush="b) Basic-1", fast=True)
    )
    batch.extra = scene.result
    return batch


def clipped(p, q, w, h):
    # Parametric segment clipping for off-canvas vanishing points and joints.
    x, y = p
    u, v = q[0] - x, q[1] - y
    lo, hi = 0.0, 1.0
    if u == v == 0:
        return
    for direction, edge in ((-u, x), (u, w - x), (-v, y), (v, h - y)):
        if direction == 0:
            if edge < 0:
                return
        elif direction < 0:
            lo = max(lo, edge / direction)
        else:
            hi = min(hi, edge / direction)
    if lo < hi and (hi - lo) * math.hypot(u, v) > 0.01:
        return x + u * lo, y + v * lo, x + u * hi, y + v * hi
