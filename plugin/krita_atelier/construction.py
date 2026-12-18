"""Drawing scaffolds. Stylized design defaults, not population measurements.
Point names left/right are on the viewer's page, y grows down."""

import math

from .brush import color
from .edits import coord
from .geometry import name, number, require

# Age, height in heads, head width/H, shoulder joints/head width, hips/head width,
# leg/height, upper limb to wrist/height, eyeline/H, jaw/head width, neck/head width, finger/palm
DESIGNS = (
    (0, 3.4, 0.91, 1.00, 0.86, 0.34, 0.27, 0.59, 0.72, 0.40, 0.61),
    (3, 4.2, 0.88, 1.08, 0.93, 0.38, 0.29, 0.59, 0.71, 0.39, 0.67),
    (6, 5.0, 0.85, 1.17, 1.0, 0.425, 0.30, 0.58, 0.69, 0.38, 0.73),
    (10, 5.6, 0.83, 1.28, 1.08, 0.45, 0.312, 0.57, 0.68, 0.38, 0.79),
    (12, 6.0, 0.81, 1.38, 1.12, 0.466, 0.316, 0.56, 0.68, 0.39, 0.83),
    (14, 6.4, 0.80, 1.47, 1.17, 0.478, 0.32, 0.552, 0.68, 0.40, 0.86),
    (15, 6.55, 0.79, 1.52, 1.20, 0.484, 0.324, 0.546, 0.67, 0.405, 0.88),
    (16, 6.7, 0.785, 1.57, 1.23, 0.49, 0.328, 0.54, 0.66, 0.41, 0.90),
    (17, 6.85, 0.78, 1.62, 1.26, 0.494, 0.331, 0.534, 0.65, 0.42, 0.92),
    (18, 7.0, 0.77, 1.66, 1.29, 0.497, 0.333, 0.528, 0.64, 0.43, 0.94),
    (22, 7.2, 0.76, 1.77, 1.32, 0.50, 0.335, 0.52, 0.64, 0.45, 0.96),
    (40, 7.3, 0.76, 1.84, 1.34, 0.50, 0.34, 0.51, 0.66, 0.47, 0.97),
    (60, 7.1, 0.77, 1.8, 1.36, 0.49, 0.335, 0.51, 0.68, 0.47, 0.97),
    (80, 6.7, 0.79, 1.69, 1.34, 0.48, 0.33, 0.52, 0.70, 0.45, 0.96),
    (100, 6.4, 0.8, 1.64, 1.32, 0.48, 0.33, 0.52, 0.71, 0.45, 0.96),
)
KEYS = "heads head_width shoulders hips legs arm eyes jaw neck finger_length".split()


def design(age):
    age = number(age, 0, 100)
    for lo, hi in zip(DESIGNS, DESIGNS[1:]):
        if age <= hi[0]:
            t = (age - lo[0]) / (hi[0] - lo[0])
            return {k: round(a + t * (b - a), 5) for k, a, b in zip(KEYS, lo[1:], hi[1:])}


def landmarks(data):
    require(isinstance(data, dict) and len(data) <= 120, "Supply up to 120 named points")
    return {name(k): coord(v) for k, v in data.items()}


def metrics(p):
    fields = {}
    pairs = [
        ("head", "crown", "chin"),
        ("width", "leftTemple", "rightTemple"),
        ("shoulders", "leftShoulder", "rightShoulder"),
        ("hips", "leftHip", "rightHip"),
        ("height", "crown", "floor"),
        ("eyes", "leftEye", "rightEye"),
        ("sleeves", "leftSleeve", "rightSleeve"),
        ("torso", "neck", "pelvis"),
    ]
    for side in ("left", "right"):
        pairs += [
            (side + tag, side + a, side + b)
            for tag, a, b in [
                ("UpperArm", "Shoulder", "Elbow"),
                ("Forearm", "Elbow", "Wrist"),
                ("Thigh", "Hip", "Knee"),
                ("Shin", "Knee", "Ankle"),
                ("Reach", "Shoulder", "Wrist"),
            ]
        ]
    lengths = {}
    for label, a, b in pairs:
        if a in p and b in p:
            x, y = p[a]
            u, v = p[b]
            dist = math.hypot(u - x, v - y)
            lengths[label] = dist
            fields[label] = round(dist, 3)
            fields[label + "Angle"] = round(math.degrees(math.atan2(v - y, u - x)), 2)
    for label, a, b in (
        ("heads", "height", "head"),
        ("shoulderInHeads", "shoulders", "width"),
        ("hipInHeads", "hips", "width"),
        ("shoulderHip", "shoulders", "hips"),
        ("sleeveInHeads", "sleeves", "width"),
        ("eyeSpacing", "eyes", "width"),
    ):
        if a in lengths and lengths.get(b):
            fields[label] = round(lengths[a] / lengths[b], 4)
    return fields


def pointmap(p):
    return {k: [round(x, 2), round(y, 2)] for k, (x, y) in p.items()}


def segment(a, b):
    x, y = a
    dx, dy = b[0] - x, b[1] - y
    return dict(px=round(math.hypot(dx, dy), 3), angle=round(math.degrees(math.atan2(dy, dx)), 2))


class Scaffold:
    def __init__(self, a, w, h):
        self.lines = []
        self.labels = []
        self.w, self.h = w, h
        self.pen = max(1, max(w, h) / 1000) * number(a.get("stroke_scale", 1), 0.25, 5)
        self.forms = a.get("forms", False)
        self.result = dict(figures=[], hands=[], rulers=[])
        self.caption = a.get("labels", True)
        self.strength = number(a.get("strength", 0.94), 0, 1)
        if "perspective" in a:
            spec = a["perspective"]
            for raw in spec["vanishing"]:
                v = coord(raw)
                n = spec.get("rays", 12)
                require(type(n) == int and 2 <= n <= 64, "Invalid number of perspective lines")
                for i in range(n):
                    angle = math.pi * i / n
                    d = 2 * (w + h + abs(v[0]) + abs(v[1]))
                    x, y = d * math.cos(angle), d * math.sin(angle)
                    self.line("#6F9AC5", [(v[0] - x, v[1] - y), (v[0] + x, v[1] + y)], 0.55, 0.5)
                self.mark("#629CDC", v, "VP")
            if "horizon" in spec:
                y = number(spec["horizon"])
                self.line("#F9A643", [(0, y), (w, y)])
        for i, opts in enumerate(a.get("figures", [])):
            self.figure(opts, i)
        for opts in a.get("hands", []):
            self.hand(opts)
        for ruler in a.get("rulers", []):
            s, e = coord(ruler["start"]), coord(ruler["end"])
            info = segment(s, e)
            c = ruler.get("color", "#E66A38")
            self.line(c, [s, e], 1.5)
            self.mark(c, s)
            self.mark(c, e)
            title = ruler.get("label", "")
            self.text(
                c,
                [(s[0] + e[0]) / 2, (s[1] + e[1]) / 2],
                f"{title} {info['px']:.1f}px  {info['angle']:.1f}°",
            )
            self.result["rulers"].append(dict(label=title, **info))
        p = landmarks(a.get("points", {}))
        for k, v in p.items():
            self.mark("#D85466", v, k)
        self.result["metrics"] = metrics(p)

    def text(self, c, p, t):
        if t and self.caption:
            self.labels.append((c, p, t))

    def line(self, c, pts, size=1, alpha=1):
        c = color(c, {})
        self.lines.append((c, pts, self.pen * size, alpha * self.strength))

    def oval(self, c, center, rx, ry, alpha=0.82):
        x, y = center
        self.line(
            c,
            [
                (x + rx * math.cos(i * math.pi / 18), y + ry * math.sin(i * math.pi / 18))
                for i in range(37)
            ],
            1,
            alpha,
        )

    def mark(self, c, p, label=""):
        self.oval(c, p, self.pen * 2.9, self.pen * 2.9)
        self.text(c, p, label)

    def dashed(self, c, p, q, alpha=0.54):
        n = max(3, min(28, int(math.dist(p, q) / (10 * self.pen))))

        def at(t):
            return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))

        for i in range(n):
            self.line(c, [at(i / n), at((i + 0.53) / n)], 1, alpha)

    def limb(self, c, a, b, start, end, bulge):
        length = math.dist(a, b)
        if not self.forms or length < 1:
            return
        vx, vy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        for side in (-1, 1):
            pts = []
            for i in range(13):
                u = i / 12
                radius = side * (start * (1 - u) + end * u + math.sin(u * math.pi) * bulge)
                pts.append((a[0] + vx * length * u - vy * radius, a[1] + vy * length * u + vx * radius))
            self.line(c, pts, 0.84, 0.64)

    def figure(self, o, index):
        age = o.get("age", 16)
        d = design(age)
        if "calibrate" in o:
            ref = metrics(landmarks(o["calibrate"]))
            if ref.get("head") and ref.get("width"):
                d["head_width"] = ref["width"] / ref["head"]
            for k, r in (("heads", "heads"), ("shoulders", "shoulderInHeads"), ("hips", "hipInHeads")):
                if r in ref:
                    d[k] = ref[r]
        for key in KEYS:
            if key in o:
                d[key] = number(o[key], 0.001, 12)
        require(
            1.5 <= d["heads"] <= 12
            and 0.25 <= d["head_width"] <= 2
            and 0.1 <= d["shoulders"] <= 4
            and 0.1 <= d["hips"] <= 4,
            "Check head, shoulder and hip landmarks",
        )
        c = color(o.get("color", ["#267594", "#A95070", "#7760BA"][index % 3]), {})
        x, y = coord(o.get("origin", [self.w / 2, self.h * 0.05]))
        H = number(o.get("height", self.h * 0.88), 1, 65536)
        unit = H / d["heads"]
        width = unit * d["head_width"]
        half = width * d["shoulders"] / 2
        hip = width * d["hips"] / 2
        theta = math.radians(number(o.get("tilt", 0), -180, 180))
        sy = y + unit * (1.115 + 0.155 * min(1, age / 14))
        hy = y + H * (1 - d["legs"])
        p = {
            "crown": [x, y],
            "chin": [x, y + unit],
            "neck": [x, sy - 0.05 * unit],
            "pelvis": [x, hy],
            "floor": [x, y + H],
        }
        for s, n in ((-1, "left"), (1, "right")):
            sh = [x + s * half * math.cos(theta), sy + s * half * math.sin(theta)]
            p.update(
                {
                    n + "Temple": [x + s * width / 2, y + unit * 0.46],
                    n + "Eye": [x + s * width * 0.18, y + unit * d["eyes"]],
                    n + "Shoulder": sh,
                    n + "Elbow": [sh[0] + s * width * 0.18, sh[1] + H * d["arm"] * 0.52],
                    n + "Wrist": [sh[0] + s * width * 0.23, sh[1] + H * d["arm"]],
                    n + "Hip": [x + s * hip, hy],
                    n + "Knee": [x + s * hip * 0.91, hy + H * d["legs"] * 0.48],
                    n + "Ankle": [x + s * hip * 0.85, y + H - unit * 0.19],
                    n + "Toe": [x + s * (hip + 0.19 * width), y + H],
                }
            )
        changes = landmarks(o.get("joints", {}))
        require(set(changes) <= set(p), "Unknown joint: " + ", ".join(sorted(set(changes) - set(p))))
        p.update(changes)
        # A construction jaw with separate cheek and temple widths.
        tx, ty = p["crown"]
        cx, cy = p["chin"]
        down = math.hypot(cx - tx, cy - ty)
        require(down > 0, "Crown and chin must differ")
        nx, ny = (cy - ty) / down, (tx - cx) / down

        def skull(u, v):
            return (tx + (cx - tx) * v + nx * u * width, ty + (cy - ty) * v + ny * u * width)

        for sign, n in ((-1, "left"), (1, "right")):
            if n + "Temple" not in changes:
                p[n + "Temple"] = skull(0.5 * sign, 0.46)
            if n + "Eye" not in changes:
                p[n + "Eye"] = skull(0.18 * sign, d["eyes"])
            arc = [
                skull(sign * 0.5 * math.sin(i * math.pi / 24), 0.46 * (1 - math.cos(i * math.pi / 24)))
                for i in range(12)
            ]
            self.line(
                c,
                arc
                + [
                    p[n + "Temple"],
                    skull(0.44 * sign, 0.72),
                    skull(0.5 * sign * d["jaw"], 0.87),
                    p["chin"],
                ],
                1.3,
            )
            self.line(
                c,
                [
                    skull(0.5 * sign * d["neck"], 0.93),
                    (p["neck"][0] + 0.5 * sign * d["neck"] * width, p["neck"][1]),
                    p[n + "Shoulder"],
                ],
                1.12,
            )
            chain = [
                p[n + item] for item in ["Wrist", "Elbow", "Shoulder", "Hip", "Knee", "Ankle", "Toe"]
            ]
            self.line(c, chain, 1.4)
            self.limb(c, chain[2], chain[1], width * 0.135, width * 0.088, width * 0.032)
            self.limb(c, chain[1], chain[0], width * 0.093, width * 0.061, width * 0.027)
            self.limb(c, chain[3], chain[4], width * 0.216, width * 0.114, width * 0.022)
            self.limb(c, chain[4], chain[5], width * 0.117, width * 0.068, width * 0.043)
            if self.forms:
                wx, wy = chain[0]
                ex, ey = chain[1]
                reach = max(1, math.dist(chain[0], chain[1]))
                tip = (wx + (wx - ex) / reach * unit * 0.37, wy + (wy - ey) / reach * unit * 0.37)
                self.limb(c, chain[0], tip, width * 0.061, 0, width * 0.065)
                self.oval(c, p[n + "Eye"], 0.1 * width, 0.047 * unit)
            for joint in chain[:-1]:
                self.mark(c, joint)
        self.result["figures"].append(
            dict(
                age=age,
                style=d,
                joints=pointmap(p),
                metrics=metrics(p),
                headPx=round(unit, 2),
                standingHeight=H,
            )
        )
        self.line(c, [p["crown"], p["chin"], p["neck"], p["pelvis"]], 0.86, 0.69)
        self.line(c, [p["leftShoulder"], p["rightShoulder"]], 1.65)
        self.line(c, [p["leftHip"], p["rightHip"]], 1.6)
        self.line(
            c, [skull(-0.5, d["eyes"]), p["leftEye"], p["rightEye"], skull(0.5, d["eyes"])], 1, 0.85
        )
        self.oval(
            c,
            [(p["neck"][i] * 0.62 + p["pelvis"][i] * 0.38) for i in (0, 1)],
            half * 0.88,
            abs(hy - sy) * 0.36,
            0.55,
        )
        self.oval(c, p["pelvis"], hip * 1.12, unit * 0.26, 0.65)
        left = x - max(half, hip, width * 0.55) - 0.39 * unit
        self.line(c, [(left, y), (left, y + H)], 0.8, 0.72)
        for i in range(math.ceil(d["heads"]) + 1):
            tick = min(i, d["heads"])
            self.line(
                c,
                [(left - 6 * self.pen, y + tick * unit), (left + 8 * self.pen, y + tick * unit)],
                0.9,
                0.86,
            )
        self.text(c, [left, y + H + 8 * self.pen], o.get("label", f"{age:g}y   {d['heads']:g}H"))

    def hand(self, o):
        start = coord(o["wrist"])
        axis = coord(o["axis"])
        size = math.dist(start, axis)
        require(size >= 3, "Use the middle knuckle as axis")
        side = 1 if o.get("side") == "left" else -1
        c = color(o.get("color", "#AB5477"), {})
        ux, uy = (axis[0] - start[0]) / size, (axis[1] - start[1]) / size
        width = number(o.get("width", 1), 0.25, 2)

        def at(u, v):
            return [
                start[0] + size * (ux * v - uy * u * side * width),
                start[1] + size * (uy * v + ux * u * side * width),
            ]

        grip = o.get("pose", "open") == "grip"
        length = number(o.get("finger_length", design(o.get("age", 16))["finger_length"]), 0.3, 1.8)
        p = dict(
            wrist=start,
            outer=at(0.26, 0),
            inner=at(-0.26, 0),
            thumbBase=at(-0.35, 0.34),
            thumbJoint=at(-0.53 if grip else -0.62, 0.59),
            thumbTip=at(0.025 if grip else -0.79, 0.93 if grip else 0.92),
        )
        chains = []
        for finger, u, v, ratio in [
            ("index", -0.255, 0.935, 0.9),
            ("middle", 0, 1, 1),
            ("ring", 0.205, 0.945, 0.93),
            ("little", 0.395, 0.79, 0.73),
        ]:
            keys = [finger + tag for tag in ("Base", "Pip", "Dip", "Tip")]
            chains.append(keys)
            for key, along, fold, across in zip(
                keys, (0, 0.47, 0.76, 1), (0, 0.34, 0.29, 0.06), (0, 0.02, 0.16, 0.23)
            ):
                p[key] = (
                    at(u * (1 + along * 0.53), v + along * length * ratio)
                    if not grip
                    else at(u - across * length, v + fold * length * ratio)
                )
        changes = landmarks(o.get("joints", {}))
        require(
            set(changes) <= set(p), "Unknown hand joint: " + ", ".join(sorted(set(changes) - set(p)))
        )
        data = dict(palm=round(size, 2))
        on_bar = grip and "contact" in o
        if "contact" in o:
            box = o["contact"]
            a, b = coord(box[:2]), coord(box[2:])
            d = math.dist(a, b)
            require(d > 0, "Handle axis must have length")
            diameter = number(o.get("diameter", size * 0.19), 0.5, 4096)
            tx, ty = (b[0] - a[0]) / d, (b[1] - a[1]) / d
            along = (axis[0] - a[0]) * tx + (axis[1] - a[1]) * ty
            cx, cy = a[0] + along * tx, a[1] + along * ty
            if (start[0] - cx) * tx + (start[1] - cy) * ty < 0:
                tx, ty = -tx, -ty
            nx, ny = ty * side, -tx * side

            def handle(u, v):
                return (cx + nx * u + tx * v, cy + ny * u + ty * v)

            radius = diameter / 2
            span = size * width
            if on_bar:
                # Cross the cylinder at four different heights. Rear phalanges
                # disappear behind the grip. The opposing thumb meets the index.
                data["center"] = [cx, cy]
                for chain, level, reach in zip(
                    chains, (-0.33, -0.105, 0.12, 0.325), (0.94, 1.0, 0.91, 0.75)
                ):
                    s = span * level
                    bend = size * length * reach
                    for k, pt in zip(
                        chain,
                        [
                            handle(radius + 0.46 * bend, s + 0.062 * span),
                            handle(-radius * 0.60, s - 0.03 * span),
                            handle(-radius - 0.11 * bend, s + 0.02 * span),
                            handle(radius * 0.56, s + 0.064 * span),
                        ],
                    ):
                        p[k] = pt
                p["thumbBase"] = handle(radius + 0.15 * size, 0.34 * span)
                p["thumbJoint"] = handle(-radius - 0.13 * size, -0.12 * span)
                p["thumbTip"] = handle(radius * 0.55, -0.43 * span)
                p["inner"] = (start[0] - nx * span * 0.18, start[1] - ny * span * 0.18)
                p["outer"] = (start[0] + nx * span * 0.18, start[1] + ny * span * 0.18)
            for sign in (-1, 1):
                offset = sign * radius
                self.line(
                    "#D08C36",
                    [(x + nx * offset, y + ny * offset) for x, y in (a, b)],
                    1.25,
                    0.58 if on_bar else 0.86,
                )
            self.line("#E39131", [a, b], 0.8, 0.55)
            data["diameter"] = diameter
        p.update(changes)
        data["joints"] = pointmap(p)
        if "contact" in o:
            data["contactDistance"] = {
                k: round(abs((b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0])) / d, 2)
                for k, pt in p.items()
                if k.endswith("Tip")
            }
        if on_bar:
            self.line(c, [p[k] for k in ("inner", "thumbBase", "littleBase", "outer", "inner")], 1.2)
            self.line(c, [p[k] for k in ("littleBase", "ringBase", "middleBase", "indexBase")], 1.2)
            self.dashed(c, p["thumbBase"], p["thumbJoint"])
            self.line("#B77A20", [p["thumbJoint"], p["thumbTip"]], 2)
        else:
            self.line(
                c,
                [
                    p[k]
                    for k in (
                        "inner",
                        "thumbBase",
                        "indexBase",
                        "middleBase",
                        "ringBase",
                        "littleBase",
                        "outer",
                        "inner",
                    )
                ],
            )
            self.line(c, [p[k] for k in ("wrist", "thumbBase", "thumbJoint", "thumbTip")], 2)
        for chain in chains:
            self.line(c, [p[k] for k in (chain[:3] if on_bar else chain)], 1.5)
            if on_bar:
                self.dashed(c, p[chain[2]], p[chain[3]])
            for j in range(1 if on_bar else 3):
                self.limb(
                    c,
                    p[chain[j]],
                    p[chain[j + 1]],
                    size * (0.079 - 0.009 * j),
                    size * (0.072 - 0.008 * j),
                    size * 0.004,
                )
        if not on_bar:
            self.limb(c, p["thumbBase"], p["thumbJoint"], size * 0.125, size * 0.095, size * 0.009)
        self.limb(
            "#B77A20" if on_bar else c,
            p["thumbJoint"],
            p["thumbTip"],
            size * 0.093,
            size * 0.064,
            size * 0.004,
        )
        for k, pt in p.items():
            self.mark("#B77A20" if on_bar and k.startswith("thumb") else c, pt)
        if size > 115 * self.pen:
            self.text(c, p["thumbTip"], "Thumb")
        self.result["hands"].append(data)
