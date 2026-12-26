"""Read-only, aligned canvas/reference measurements. No NumPy or temporary files."""
import math
from functools import lru_cache
from statistics import median

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QImage, QPainter, QTransform

from .geometry import integer, number, require

_LINEAR = tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
                for x in (i / 255 for i in range(256)))


def _component(t):
    return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116


def _lab(r, g, b):
    r, g, b = _LINEAR[r], _LINEAR[g], _LINEAR[b]
    x = _component((.4124564 * r + .3575761 * g + .1804375 * b) / .95047)
    y = _component(.2126729 * r + .7151522 * g + .0721750 * b)
    z = _component((.0193339 * r + .1191920 * g + .9503041 * b) / 1.08883)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def _y(r, g, b):
    return .2126 * r + .7152 * g + .0722 * b


def _saturation(r, g, b):
    hi = max(r, g, b)
    return 100 * (hi - min(r, g, b)) / hi if hi else 0.


def _sample(img, x, y, radius, bounds):
    if not bounds.contains(QPointF(x + .5, y + .5)):
        return None
    left = max(x - radius, int(bounds.left()))
    top = max(y - radius, int(bounds.top()))
    right = min(x + radius + 1, int(bounds.right()))
    bottom = min(y + radius + 1, int(bounds.bottom()))
    r = g = b = a = 0
    for v in range(top, bottom):
        for u in range(left, right):
            cr, cg, cb, ca = img.pixelColor(u, v).getRgb()
            r += cr * ca
            g += cg * ca
            b += cb * ca
            a += ca
    count = (bottom - top) * (right - left)
    rgb = [round(c / a) for c in (r, g, b)] if a else None
    return dict(rgb=rgb, hex="#%02X%02X%02X" % tuple(rgb) if a else None,
                alpha=round(a / (255 * count), 4), pixels=count)


def _sample_points(opts, crop, canvas, ref, refbox, inverse):
    points = opts.get("points", {})
    samples = opts.get("samples", [])
    require(isinstance(points, dict) and isinstance(samples, list) and len(samples) + len(points) <= 128,
            "Use up to 128 sample locations")
    radius = integer(opts.get("sample_radius", 0), 0, 32)
    result = []
    for label, coords in [(None, p) for p in samples] + list(points.items()):
        require(isinstance(coords, list) and len(coords) == 2, "Each sample needs x and y")
        x, y = [math.floor(number(v)) for v in coords]
        require(crop.contains(QPointF(x + .5, y + .5)), "Sample outside analysis region")
        u, v = int(x - crop.x()), int(y - crop.y())
        source = _sample(canvas, u, v, radius, QRectF(canvas.rect()))
        item = dict(at=[x, y], canvas=source)
        if label is not None:
            item["label"] = label
        if ref is not None:
            p = inverse.map(QPointF(x + .5, y + .5))
            rx, ry = math.floor(p.x()), math.floor(p.y())
            target = _sample(ref, rx, ry, radius, refbox)
            item.update(reference_at=[rx, ry], reference=target)
            if target and target["rgb"] and source["rgb"]:
                a, b = source["rgb"], target["rgb"]
                item.update(delta_rgb=[i - j for i, j in zip(a, b)],
                            delta_e76=round(math.dist(_lab(*a), _lab(*b)), 3))
        result.append(item)
    return result


def _noise(img, box, allowed=None):
    """Native four-neighbour high-pass. Stride affects sample density only."""
    left, top = int(box.left()) + 1, int(box.top()) + 1
    right, bottom = int(box.right()) - 1, int(box.bottom()) - 1
    stride = max(1, math.ceil(math.sqrt(max(0, right - left) * max(0, bottom - top) / 24576)))
    residuals = []
    # Skip transparency boundaries and sample native neighbours one pixel apart,
    # even when the two analysis panels are displayed at a very small size.
    pixel = img.pixelColor
    for y in range(top, bottom, stride):
        for x in range(left, right, stride):
            if allowed and not allowed(x, y):
                continue
            values = []
            for u, v in ((x, y), (x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                c = pixel(u, v)
                if c.alpha() != 255:
                    break
                values.append(_y(c.red(), c.green(), c.blue()))
            if len(values) == 5:
                residuals.append(abs(values[0] - sum(values[1:]) / 4))
    n = len(residuals)
    if not n:
        return dict(samples=0, stride=stride, sigma_luma=None, residual_rms=None)
    return dict(samples=n, stride=stride,
                sigma_luma=round(median(residuals) / (.67448975 * math.sqrt(1.25)), 3),
                residual_rms=round(math.sqrt(sum(v*v for v in residuals) / n), 3))


def _bytes(img):
    out = img.convertToFormat(QImage.Format_RGBA8888)
    return out.constBits().asstring(out.byteCount())


def _aligned(ref, box, matrix, w, h):
    target = QImage(w, h, QImage.Format_ARGB32)
    target.fill(Qt.transparent)
    validity = QImage(w, h, QImage.Format_RGB32)
    validity.fill(Qt.black)
    # The separate validity plane distinguishes actual transparent pixels from
    # letterboxing, rotation corners and empty space outside the reference crop.
    for image in (target, validity):
        p = QPainter(image)
        try:
            p.setWorldTransform(matrix)
            if image is target:
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                p.setCompositionMode(QPainter.CompositionMode_Source)
                p.drawImage(box, ref, box)
            else:
                p.fillRect(box, Qt.white)
        finally:
            p.end()
    return target, _bytes(validity)[::4]


def _matte(r, g, b, a):
    if a == 255:
        return r, g, b
    return tuple(255 - ((255 - c) * a + 127) // 255 for c in (r, g, b))


def _statistics(raw, valid):
    total = [0., 0., 0., 0., 0.]
    lum = [0.] * len(valid)
    for i, ok in enumerate(valid):
        if not ok:
            continue
        r, g, b = _matte(*raw[i*4:i*4+4])
        lum[i] = y = _y(r, g, b)
        total[0] += r
        total[1] += g
        total[2] += b
        total[3] += y
        total[4] += _saturation(r, g, b)
    n = len(valid) - valid.count(0)
    means = [round(v / n, 3) for v in total]
    return dict(mean_rgb=means[:3], luma=means[3], saturation=means[4]), lum


def _heat_palette():
    colors = [(13, 20, 47), (51, 83, 163), (41, 200, 203), (254, 222, 106), (245, 66, 52)]
    table = []
    for i in range(256):
        j = min(3, i // 64)
        t = 4 * i / 255 - j
        table.append(bytes([round(c + t * (d - c)) for c, d in zip(colors[j], colors[j+1])] + [255]))
    return table


def _differences(a, b, valid, width, height, limit, show):
    lab = lru_cache(maxsize=8192)(_lab)
    table = _heat_palette()
    raster = bytearray(len(a)) if show else None
    total = peak = 0.
    hist = [0] * 4001
    n = 0
    for i, ok in enumerate(valid):
        if not ok:
            continue
        j = 4*i
        left, right = a[j:j+4], b[j:j+4]
        delta = 0. if left == right else math.dist(lab(*_matte(*left)), lab(*_matte(*right)))
        n += 1
        total += delta
        peak = max(peak, delta)
        hist[min(len(hist) - 1, round(delta * 10))] += 1
        if show:
            raster[j:j+4] = table[min(255, round(delta * 255 / limit))]
    acc = 0
    for index, count in enumerate(hist):
        acc += count
        if acc >= .95 * n:
            break
    stats = dict(mean=round(total / n, 3), maximum=round(peak, 3), p95=index / 10)
    return stats, _image(raster, width, height) if show else None


def _image(data, w, h):
    return QImage(bytes(data), w, h, w * 4, QImage.Format_RGBA8888).copy()


def _edges(values, w, h, valid, threshold):
    edges = set()
    threshold2 = (4 * threshold) ** 2
    for y in range(1, h - 1):
        for i in range(y*w + 1, (y+1)*w - 1):
            a, b = i - w, i + w
            if not (valid[a-1] and valid[a+1] and valid[b-1] and valid[b+1]):
                continue
            dx = values[a+1] + 2*values[i+1] + values[b+1] - values[a-1] - 2*values[i-1] - values[b-1]
            dy = values[b-1] + 2*values[b] + values[b+1] - values[a-1] - 2*values[a] - values[a+1]
            if dx*dx + dy*dy >= threshold2:
                edges.add(i)
    return edges


def _dilate(indices, w, h, radius):
    # Separable square neighbourhood, clipped at row boundaries.
    mask = bytearray(w * h)
    if not radius:
        for i in indices:
            mask[i] = 1
        return mask
    for i in indices:
        x = i % w
        left = i - min(radius, x)
        right = i + min(radius + 1, w - x)
        mask[left:right] = b"\1" * (right - left)
    out = mask.copy()
    for i, val in enumerate(mask):
        if val:
            for j in range(i-w*radius, i+w*(radius+1), w):
                if 0 <= j < len(mask):
                    out[j] = 1
    return out


def _contours(a, b, valid, w, h, threshold, tol, show):
    left = _edges(a, w, h, valid, threshold)
    right = _edges(b, w, h, valid, threshold)
    refzone = _dilate(right, w, h, tol)
    paintzone = _dilate(left, w, h, tol)
    extra = {i for i in left if not refzone[i]}
    missing = {i for i in right if not paintzone[i]}
    precision = 1 - len(extra) / len(left) if left else float(not right)
    recall = 1 - len(missing) / len(right) if right else float(not left)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.
    stats = dict(canvas=len(left), reference=len(right), canvas_only=len(extra), reference_only=len(missing),
                 precision=round(precision, 5), recall=round(recall, 5), f1=round(f1, 5),
                 threshold=threshold, tolerance_px=tol)
    if not show:
        return stats, None
    raster = bytearray(4*w*h)
    for i, ok in enumerate(valid):
        if ok:
            gray = 14 + int(a[i] * .18)
            raster[i*4:i*4+4] = bytes((gray, gray+3, gray+10, 255))
    for indices, color in ((left | right, "#D1D4E0"), (extra, "#FF5679"), (missing, "#29DFDF")):
        raw = bytes(QColor(color).getRgb())
        for i in indices:
            raster[i*4:i*4+4] = raw
    stats["legend"] = {"canvas_only": "#FF5679", "reference_only": "#29DFDF", "matched": "#D1D4E0"}
    return stats, _image(raster, w, h)

def analyze(doc, opts, ref, render, encode, fit, placement):
    """Compare only common coverage. Sampling/noise always run before resizing."""
    paired = ref is not None
    visual = opts.get("visual", "both" if paired else "none")
    require(visual in ("none", "heatmap", "edges", "both"), "Unknown analysis view")
    require(paired or (visual == "none" and not {"anchors", "target", "reference_region"}.intersection(opts)),
            "Comparison requires a reference file")
    require(("anchors" in opts) == ("target" in opts), "Provide both anchors and target")
    threshold = number(opts.get("edge_threshold", 24), 1, 255)
    tolerance = integer(opts.get("edge_tolerance", 1), 0, 4)
    heat_max = number(opts.get("heat_max", 30), .1, 200)
    limit = integer(opts.get("max_side", 1024), 32, 4096)
    scale = number(opts.get("scale", 1), .01, 16)
    canvas, bounds = render(doc, opts, native=True)
    crop = QRectF(*bounds)
    x, y, cw, ch = bounds
    # Bound UI-thread work independently of the source resolution and PNG size.
    # Keep numeric reports independent of panel count, zoom and preview limits.
    factor = min(1, math.sqrt(262144 / (cw*ch)), 4096 / max(cw, ch))
    w, h = max(1, int(cw*factor)), max(1, int(ch*factor))
    out = dict(region=bounds, layer=opts.get("layer"), analysis_size=[w, h], visual=visual,
               units=dict(luma="Rec.709 Y' 0-255", saturation="HSV S 0-100", delta_e76="sRGB D65",
                          noise="native opaque pixels, robust high-pass sigma and RMS in luma levels",
                          alpha="statistics over white, native samples use straight RGB"))
    refbox = inverse = None
    if paired:
        refbox = QRectF(ref.rect())
        out["reference_size"] = [ref.width(), ref.height()]
        if "reference_region" in opts:
            rect = QRectF(*opts["reference_region"])
            require(rect.isValid() and refbox.contains(rect), "Reference crop outside the image")
            refbox = rect
        if "anchors" in opts:
            mapping, alignment = placement(opts["anchors"], opts["target"])
            out["alignment"] = dict(mode="anchors", **alignment)
        else:
            local = "reference_region" in opts
            mapping = fit(refbox, crop if local else QRectF(0, 0, doc.width(), doc.height()))
            out["alignment"] = dict(mode="region" if local else "canvas", scale=mapping.m11(),
                                    degrees=0., offset=[mapping.dx(), mapping.dy()])
        inverse, ok = mapping.inverted()
        require(ok, "Cannot invert reference alignment")
        view = QTransform().scale(w/cw, h/ch).translate(-x, -y)
        # Use the same downsampler for a native 1:1 crop on both sides. Qt's
        # transformed painter uses bilinear taps even for severe minification.
        source = inverse.mapRect(crop)
        if (abs(mapping.m11() - 1) < 1e-8 and abs(mapping.m12()) < 1e-8
                and refbox.contains(source) and source == QRectF(source.toRect())):
            panel = ref if source == QRectF(ref.rect()) else ref.copy(source.toRect())
            if (cw, ch) != (w, h):
                panel = panel.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            valid = b"\xff" * (w*h)
        else:
            panel, valid = _aligned(ref, refbox, mapping * view, w, h)
    else:
        valid = b"\xff" * (w*h)
    n = len(valid) - valid.count(0)
    require(n, "Reference does not overlap this region", "NO_OVERLAP")
    out["compared_pixels"] = n
    out["samples"] = _sample_points(opts, crop, canvas, ref, refbox, inverse)
    a = _bytes(canvas if (w, h) == (cw, ch) else canvas.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    stats, lum = _statistics(a, valid)
    clip = (lambda u, v: refbox.contains(inverse.map(QPointF(u+x+.5, v+y+.5)))) if paired else None
    stats["noise"] = _noise(canvas, QRectF(canvas.rect()), clip)
    out["canvas"] = stats
    if not paired:
        return out
    b = _bytes(panel)
    ref_stats, ref_lum = _statistics(b, valid)
    roi = inverse.mapRect(crop).intersected(refbox)
    ref_stats["noise"] = _noise(ref, roi, lambda u, v: crop.contains(mapping.map(QPointF(u+.5, v+.5))))
    out["reference"] = ref_stats
    diff = dict(direction="canvas minus reference",
                mean_rgb=[round(i-j, 3) for i, j in zip(stats["mean_rgb"], ref_stats["mean_rgb"])],
                luma=round(stats["luma"] - ref_stats["luma"], 3),
                saturation=round(stats["saturation"] - ref_stats["saturation"], 3))
    diff["delta_e76"], heat = _differences(a, b, valid, w, h, heat_max, visual in ("heatmap", "both"))
    out["difference"] = diff
    out["edges"], edges = _contours(lum, ref_lum, valid, w, h, threshold, tolerance, visual in ("edges", "both"))
    if visual == "none":
        return out
    panels = [(name, img) for name, img in (("heatmap", heat), ("edges", edges)) if img is not None]
    out["panels"] = [name for name, _ in panels]
    out["mirror"] = bool(opts.get("mirror", False))
    if heat is not None:
        out["heat_scale"] = dict(minimum=0, maximum=heat_max, low="#0D142F", high="#F54234")
    available = limit - 6 * (len(panels) - 1)
    zoom = min(scale, available / (w * len(panels)), limit / h)
    pw, ph = max(1, int(w * zoom)), max(1, int(h * zoom))
    frame = QImage(pw * len(panels) + 6 * (len(panels)-1), ph, QImage.Format_ARGB32)
    frame.fill(Qt.transparent)
    painter = QPainter(frame)
    try:
        for i, (_, img) in enumerate(panels):
            if (pw, ph) != (w, h):
                img = img.scaled(pw, ph, Qt.IgnoreAspectRatio,
                                 Qt.SmoothTransformation if zoom < 1 else Qt.FastTransformation)
            painter.drawImage(i*(pw+6), 0, img.mirrored(True, False) if out["mirror"] else img)
    finally:
        painter.end()
    return dict(**out, **encode(frame))
