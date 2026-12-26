"""Krita brush presets and a validated, incrementally executable stroke batch."""

import re

from krita import ManagedColor
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QColor

from .geometry import number, require, shape
from .soft import SoftEllipse

STYLES = {"brush", "size", "opacity", "color", "flow", "erase", "rotation"}
HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")


def color(value, palette):
    require(isinstance(value, str), "Expected #RRGGBB or @paletteKey")
    if value.startswith("@"):
        value = palette.get(value[1:], "")
    require(HEX.fullmatch(value), "Unknown palette key or invalid #RRGGBB")
    return value.upper()


def brush_state(view):
    preset = view.currentBrushPreset()
    return dict(
        brush=preset.name() if preset else None,
        size=view.brushSize(),
        color=view.foregroundColor().colorForCanvas(view.canvas()).name(),
        flow=view.paintingFlow(),
        opacity=view.paintingOpacity(),
        rotation=round(view.brushRotation(), 3) % 360,
        erase=view.eraserMode(),
        pressure=not view.disablePressure(),
        alpha_lock=view.globalAlphaLock(),
        blend=view.currentBlendingMode(),
    )


class Brushes:
    def __init__(self, app, view, palette):
        self.view = view
        self.original = brush_state(view)
        self.foreground = view.foregroundColor()
        self.palette = palette
        self.presets = app.resources("preset")
        self.last = None

    def style(self, options):
        s = {k: self.original[k] for k in STYLES}
        for k in STYLES.intersection(options):
            s[k] = options[k]
        preset = s["brush"]
        require(
            isinstance(preset, str) and preset in self.presets,
            f"Unknown preset {preset}. Search with brushes first.",
            "PRESET",
        )
        require(isinstance(s["erase"], bool), "erase expects a boolean")
        s["color"] = color(s["color"], self.palette)
        for key in ("opacity", "flow"):
            s[key] = number(s[key], 0, 1)
        s["rotation"] = number(s["rotation"], -360, 360)
        s["size"] = number(s["size"], 0.1, 2000)
        return s

    def apply(self, s, restore=False):
        if s == self.last and not restore:
            return
        view = self.view
        if not self.last or self.last["brush"] != s["brush"] or restore:
            if view.currentBrushPreset().name() != s["brush"]:
                view.setCurrentBrushPreset(self.presets[s["brush"]])
                require(
                    view.currentBrushPreset().name() == s["brush"], "Brush activation failed", "PRESET"
                )
        view.setDisablePressure(not s.get("pressure", True))
        view.setEraserMode(False)
        view.setCurrentBlendingMode(s.get("blend", "normal") if not s["erase"] else "normal")
        view.setBrushSize(s["size"])
        view.setBrushRotation(s["rotation"])
        view.setPaintingOpacity(s["opacity"])
        view.setPaintingFlow(s["flow"])
        view.setForeGroundColor(
            self.foreground if restore else ManagedColor.fromQColor(QColor(s["color"]), view.canvas())
        )
        view.setEraserMode(s["erase"])
        self.last = s

    def restore(self):
        self.apply(self.original, True)


class Batch:
    def __init__(self, app, view, doc, node, palette, tool, options):
        self.doc, self.node, self.view = doc, node, view
        self.pen = Brushes(app, view, palette)
        self.done = 0
        self.skipped = []
        self.jobs, self.specs = [], []
        self.segments = 0
        self.soft_pixels = 0
        self.raw_dirty = False
        self.suspended = []
        self.fast = bool(options.get("fast", False)) and not options.get("delay_ms")
        strokes = options.get("strokes")
        require(isinstance(strokes, list) and 1 <= len(strokes) <= 512, "Provide 1–512 strokes")
        self.requested = len(strokes)
        policy = options.get("off_canvas", "error")
        require(policy in ("error", "skip"), "Choose error or skip for off_canvas")
        require(not view.canvas().wrapAroundMode(), "Turn off Wrap-Around mode", "WRAP_AROUND")
        require(not view.globalAlphaLock(), "Global alpha lock is active", "ALPHA_LOCK")
        base = {k: options[k] for k in STYLES.intersection(options)}
        base.setdefault("opacity", 1)
        base.setdefault("flow", 1)
        base.setdefault("erase", False)
        base.setdefault("rotation", 0)
        base.setdefault("size", 5)
        for i, stroke in enumerate(strokes):
            item = {"path": stroke} if isinstance(stroke, str) else stroke
            require(isinstance(item, dict), f"Stroke {i} must be a path string or object")
            require(
                not set(item).difference(
                    STYLES,
                    {"path", "ellipse", "soft_ellipse", "line", "pressure", "spacing", "width", "rect", "dot", "fill"},
                ),
                f"Unexpected key on stroke {i}",
            )
            style = self.pen.style({**base, **item})
            fill = item.get("fill", tool == "fill")
            require(isinstance(fill, bool), "fill expects a boolean")
            if "soft_ellipse" in item:
                kind, fill = "soft_ellipse", True
                data = SoftEllipse(doc, node, item, style, lambda v: color(v, palette))
                if not data.area:
                    if policy == "skip":
                        self.skipped.append(i)
                        continue
                    require(False, f"Stroke {i} misses the entire canvas")
                self.soft_pixels += data.area
                require(self.soft_pixels <= 96000000, "Split large soft ellipses across batches", "LARGE")
                item = {**item, "soft_ellipse": data.spec}
            else:
                kind, data = shape(item, style["size"], fill)
            if kind in ("line", "pressure"):
                segments = [data] if kind == "line" else data
                xs = [s[j] for s in segments for j in (0, 2)]
                ys = [s[j] for s in segments for j in (1, 3)]
                left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
            else:
                bounds = data.boundingRect()
                require(bounds.width() <= 32768 and bounds.height() <= 32768, "Path too large")
                left, top, right, bottom = bounds.left(), bounds.top(), bounds.right(), bounds.bottom()
            # Preserve edge strokes even for presets with a wide brush tip.
            pad = style["size"] if kind != "fill" else 0
            if (
                right + pad < 0
                or bottom + pad < 0
                or left - pad >= doc.width()
                or top - pad >= doc.height()
            ):
                if policy == "skip":
                    self.skipped.append(i)
                    continue
                require(False, f"Stroke {i} misses the entire canvas")
            self.segments += len(data) if kind == "pressure" else 1
            require(self.segments <= 6144, "Split the batch into smaller pressure paths", "LARGE")
            self.jobs.append((style, kind, data))
            self.specs.append({**item, **style, "fill": fill})

    def suspend(self):
        if not self.fast:
            return
        parent = self.node
        while parent and parent.parentNode():
            for n in parent.childNodes():
                if n.type() == "filtermask" and n.visible() and not n.locked():
                    self.suspended.append(n)
                    n.setVisible(False)
            parent = parent.parentNode()

    def resume_filters(self):
        for n in self.suspended:
            n.setVisible(True)

    def step(self):
        style, kind, data = self.jobs[self.done]
        if kind == "soft_ellipse":
            require(self.node.paintAbility() == "PAINT", "Layer cannot be painted", "UNPAINTABLE")
            self.raw_dirty = True
            data.paint(self.doc, self.node)
            self.done += 1
            return
        self.pen.apply(style)
        ready = self.node.paintAbility()
        require(ready == "PAINT", str(ready), "UNPAINTABLE")
        if kind in ("line", "pressure"):
            for x1, y1, x2, y2, p1, p2 in data if kind == "pressure" else [data]:
                self.node.paintLine(QPoint(x1, y1), QPoint(x2, y2), p1, p2, "ForegroundColor")
        elif kind == "fill":
            self.node.paintPath(data, "None", "ForegroundColor")
        else:
            self.node.paintPath(data, "ForegroundColor", "None")
        self.done += 1
