"""Document-space pen geometry. Rasterization is entirely Krita's job."""

import math
import re

from PyQt5.QtCore import QPointF, QRectF
from PyQt5.QtGui import QPainterPath


class Fault(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(ok, message, code="INVALID"):
    if not ok:
        raise Fault(code, message)


def number(value, minimum=-65536, maximum=65536):
    require(
        type(value) in (float, int) and minimum <= value <= maximum,
        f"Expected a finite number in [{minimum}, {maximum}]",
    )
    return float(value)


def integer(value, minimum, maximum):
    require(
        type(value) is int and minimum <= value <= maximum,
        f"Expected integer in [{minimum}, {maximum}]",
    )
    return value


def name(value):
    require(
        isinstance(value, str)
        and 0 < len(value) <= 128
        and value == value.strip()
        and not any(c in value for c in "/\\\r\n\0"),
        "Invalid name",
    )
    return value


_token = re.compile(r"[MLQCZ]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def path_tokens(text):
    require(
        isinstance(text, str) and 0 < len(text) <= 32768, "Supply a compact absolute M/L/Q/C/Z path"
    )
    pos = 0
    result = []
    for match in _token.finditer(text):
        require(not text[pos : match.start()].strip(", \t\r\n"), "Unsupported path token")
        val = match[0]
        result.append(val if val in "MLQCZ" else number(float(val)))
        pos = match.end()
    require(
        not text[pos:].strip(", \t\r\n") and 3 <= len(result) <= 8192, "Invalid path length or command"
    )
    return result


def path_from_text(text, fill):
    tokens = path_tokens(text)
    path = QPainterPath()
    i, command, moves, closed = 0, "M", 0, False
    while i < len(tokens):
        if isinstance(tokens[i], str):
            command = tokens[i]
            i += 1
        require(
            command and (command == "M" or (moves and not closed)),
            "Begin with M, and restart with M after Z",
        )
        count = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}[command]
        nums = tokens[i : i + count]
        require(
            len(nums) == count and all(isinstance(v, float) for v in nums),
            "Missing coordinates for " + command,
        )
        i += count
        if command == "M":
            moves += 1
            closed = False
            path.moveTo(*nums)
            command = "L"
        elif command == "L":
            path.lineTo(*nums)
        elif command == "Q":
            path.quadTo(*nums)
        elif command == "C":
            path.cubicTo(*nums)
        else:
            path.closeSubpath()
            command, closed = None, True
    require(not path.isEmpty(), "Empty path. Use dot for a single dab.")
    if fill:
        path.closeSubpath()
    return path, moves, closed


def _unit(vector):
    return vector / max(1e-9, abs(vector))


def tapered(path, widths, diameter):
    """One filled ribbon, with sampled arc length and round end caps. No repeated translucent joints."""
    require(
        isinstance(widths, list) and 2 <= len(widths) <= 64, "width needs 2–64 diameter multipliers"
    )
    widths = [number(v, 0, 4) for v in widths]
    require(max(widths) > 0, "All widths are zero")
    steps = min(2048, max(12, int(path.length() / 1.75) + 1))
    pts, dist = [], []
    for i in range(steps + 1):
        pt = path.pointAtPercent(i / steps)
        p = complex(pt.x(), pt.y())
        if not pts or abs(p - pts[-1]) > 0.0001:
            dist.append(dist[-1] + abs(p - pts[-1]) if pts else 0.0)
            pts.append(p)
    require(len(pts) > 1, "Degenerate path")
    normals = []
    for i, p in enumerate(pts):
        f = dist[i] / dist[-1] * (len(widths) - 1)
        k = min(len(widths) - 2, int(f))
        radius = 0.5 * diameter * (widths[k] + (widths[k + 1] - widths[k]) * (f - k))
        tangent = _unit(pts[min(i + 1, len(pts) - 1)] - pts[max(0, i - 1)])
        normals.append(tangent * 1j * radius)
    point = lambda z: QPointF(z.real, z.imag)
    outline = QPainterPath(point(pts[0] + normals[0]))
    for p, n in zip(pts[1:], normals[1:]):
        outline.lineTo(point(p + n))
    for k in range(1, 10):
        a = -math.pi * k / 9
        outline.lineTo(point(pts[-1] + normals[-1] * complex(math.cos(a), math.sin(a))))
    for p, n in zip(pts[-2::-1], normals[-2::-1]):
        outline.lineTo(point(p - n))
    for k in range(1, 10):
        a = -math.pi * k / 9
        outline.lineTo(point(pts[0] - normals[0] * complex(math.cos(a), math.sin(a))))
    outline.closeSubpath()
    return outline


def pressure_segments(path, values, spacing):
    """Sample an open path by arc length. Adjacent brush lines share the same pressure at each knot."""
    require(isinstance(values, list) and 2 <= len(values) <= 64, "Supply 2-64 pressures")
    values = [number(x, 0, 1) for x in values]
    length = path.length()
    require(length > 0, "Empty pressure curve")
    intervals = len(values) - 1
    per = max(1, math.ceil(length / spacing / intervals))
    count = per * intervals
    require(count <= 1536, "Split this long pressure path or increase spacing", "LARGE")
    data = []
    pt = path.pointAtPercent(0)
    left, p0 = (round(pt.x()), round(pt.y())), values[0]
    for i in range(1, count + 1):
        pt = path.pointAtPercent(path.percentAtLength(length * i / count) if i < count else 1.0)
        right = (round(pt.x()), round(pt.y()))
        j = (i - 1) // per
        p1 = values[j] + (values[j + 1] - values[j]) * (i / per - j)
        if right != left:
            data.append((*left, *right, p0, p1))
            left, p0 = right, p1
        elif data and i == count:
            data[-1] = (*data[-1][:-1], p1)
    require(data, "Pressure path is shorter than one pixel")
    return data


def shape(item, size, fill):
    kinds = set(item) & {"path", "line", "dot", "ellipse", "rect"}
    require(len(kinds) == 1, "Use exactly one of path, line, dot, ellipse, rect")
    key = kinds.pop()
    require(
        "pressure" not in item or (key in ("line", "path") and not fill and "width" not in item),
        "Use pressure on a line or open path, separate from width or fill",
    )
    require(
        "spacing" not in item or (key == "path" and "pressure" in item),
        "spacing requires a pressure path",
    )
    require("width" not in item or (key == "path" and not fill), "width needs an open stroke path")
    if key == "path":
        path, moves, closed = path_from_text(item[key], fill)
        if "pressure" in item:
            require(moves == 1 and not closed, "Pressure needs one open path")
            spacing = number(item.get("spacing", max(2, min(6, size / 4))), 1, 64)
            return "pressure", pressure_segments(path, item["pressure"], spacing)
        if "width" in item:
            require(moves == 1 and not closed, "Taper needs one open path")
            path = tapered(path, item["width"], size)
            fill = True
    else:
        data = item[key]
        require(
            isinstance(data, list) and len(data) == (2 if key == "dot" else 4),
            "Wrong number of coordinates",
        )
        values = [number(n) for n in data]
        path = QPainterPath()
        if key == "line":
            require(not fill, "Use paint for a line")
            pressure = item.get("pressure", [1, 1])
            require(isinstance(pressure, list) and len(pressure) == 2, "Expected two pressures")
            endpoints = list(map(round, values))
            require(endpoints[:2] != endpoints[2:], "Use dot for a zero-length line")
            return ("line", endpoints + [number(p, 0, 1) for p in pressure])
        if key == "dot":
            path.addEllipse(QPointF(*values), size / 2, size / 2)
            fill = True
        else:
            require(min(values[2:]) > 0, "Shape dimensions must be positive")
            (path.addEllipse if key == "ellipse" else path.addRect)(QRectF(*values))
    require(not fill or not path.boundingRect().isEmpty(), "Empty fill")
    return ("fill" if fill else "path", path)
