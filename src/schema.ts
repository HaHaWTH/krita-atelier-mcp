import { z } from "zod";

const key = z.string().regex(/^[A-Za-z0-9._:-]{1,100}$/);
const id = z.string().regex(/^[a-f0-9]{16}$/);
const op = key
  .describe(
    "Reuse the same op_id with identical inputs after a transport error to avoid painting twice.",
  )
  .optional();
const ref = z.string().min(1).max(1024).describe("Layer UUID or unique group/subgroup/name path.");
const unit = z.number().min(0).max(1);
const num = z.number().min(-65536).max(65536);
const point = z.array(num).length(2);
const box = z.array(num).length(4);
const region = z
  .array(z.int().nonnegative())
  .length(4)
  .describe("[x,y,width,height] in document pixels, inside the canvas");
const swatch = z.string().regex(/^#[0-9A-Fa-f]{6}$/);
const text = z.string().trim().min(1).max(128);
const file = z
  .string()
  .min(1)
  .max(229)
  .describe("Relative to studio_state.output. Use subfolders and a fresh filename.");
const target = { doc: id, if_revision: z.int().nonnegative().optional(), op_id: op };
const style = {
  brush: text.optional().describe("Exact installed preset name from brushes. Default is current."),
  size: z.number().min(0.1).max(2000).optional().describe("Diameter in px. Default 5 for batches."),
  color: z
    .string()
    .regex(/^(#[0-9A-Fa-f]{6}|@.{1,128})$/)
    .optional(),
  opacity: unit.optional(),
  flow: unit.optional(),
  rotation: z.number().min(-360).max(360).optional(),
  erase: z.boolean().optional(),
};
const geometry = z
  .string()
  .min(3)
  .max(32768)
  .describe("Absolute M x y, L, Q, C and Z. Extra pairs become L.");
const softEllipse = z.strictObject({
  center: point, radii: z.array(z.number().min(0.1).max(16384)).length(2),
  rotation: z.number().min(-360).max(360).optional().describe("Clockwise degrees. Defaults to stroke rotation."),
  center_color: style.color, edge_color: style.color,
  center_opacity: unit.optional(), edge_opacity: unit.optional().describe("Default 0, transparent rim."),
  falloff: z.enum(["smoothstep", "linear", "gaussian"]).optional(),
  feather: unit.optional().describe("Outer fraction occupied by the ramp, default 1. Zero makes a solid center color."),
  stops: z.array(z.strictObject({ at: unit, color: style.color.unwrap(), opacity: unit.optional() }))
    .min(2).max(32).optional().describe("Increasing radial stops instead of center and edge values."),
});
const stroke = z.strictObject({
  soft_ellipse: softEllipse.optional().describe("Rotated radial color dab with independent radii on static RGBA/U8."),
  path: geometry.optional(),
  width: z
    .array(z.number().min(0).max(4))
    .min(2)
    .max(64)
    .optional()
    .describe("Diameter multipliers along one open path. [0,1,0] creates a tapered filled silhouette."),
  line: box.optional().describe("Native line [x1,y1,x2,y2]."),
  pressure: z
    .array(unit)
    .min(2)
    .max(64)
    .optional()
    .describe(
      "2 endpoint pressures on a line, or a pressure curve sampled by distance along a single open path.",
    ),
  spacing: z
    .number()
    .min(1)
    .max(64)
    .optional()
    .describe("Maximum segment length in px on a pressure path."),
  dot: point.optional().describe("Solid circle centered at [x,y], diameter=size."),
  rect: box.optional(),
  ellipse: box.optional(),
  fill: z.boolean().optional(),
  ...style,
});
const preview = {
  region: region.optional(),
  layer: ref.optional(),
  max_side: z.int().min(32).max(4096).optional(),
  scale: z
    .number()
    .min(0.01)
    .max(16)
    .optional()
    .describe("Output magnification, limited by max_side (1280 default)."),
  mirror: z
    .boolean()
    .optional()
    .describe("Mirror the returned crop horizontally without touching the canvas."),
};
const batch = z.strictObject({
  ...target,
  layer: ref,
  ...style,
  strokes: z
    .array(z.union([geometry, stroke]))
    .min(1)
    .max(512)
    .describe("Each item is a path string or one geometry with optional style overrides."),
  delay_ms: z
    .int()
    .min(0)
    .max(100)
    .optional()
    .describe("Optional visible interval per stroke. Zero draws in responsive chunks."),
  fast: z
    .boolean()
    .optional()
    .describe("Group submissions and suspend visible filter masks until the batch finishes."),
  off_canvas: z
    .enum(["error", "skip"])
    .optional()
    .describe(
      "Default error. Use skip to omit fully off-canvas strokes, retaining partially visible ones. Returns zero-based skipped indices.",
    ),
  batch_history: z
    .boolean()
    .optional()
    .describe("Keep one reversible MCP history entry per batch, default true on static RGBA/U8 layers."),
  preview: z
    .strictObject(preview)
    .optional()
    .describe("Return a PNG after drawing. {} for whole composite."),
  record_frame: z
    .boolean()
    .optional()
    .describe("Record a progress PNG with this batch in the project journal."),
});
const points = z.record(text, point);
const ruler = z.strictObject({
  start: point,
  end: point,
  label: text.optional(),
  color: swatch.optional(),
});
const figure = z.strictObject({
  age: z
    .number()
    .min(0)
    .max(100)
    .optional()
    .describe("Art preset, interpolated with individual designs for ages 14–18."),
  origin: point.optional().describe("Crown center on canvas"),
  height: z.number().min(30).max(65536).optional(),
  heads: z.number().min(1.5).max(12).optional(),
  head_width: z.number().min(0.35).max(1.8).optional(),
  shoulders: z
    .number()
    .min(0.4)
    .max(4)
    .optional()
    .describe("Joint-to-joint breadth in head WIDTHS, excluding clothes."),
  hips: z.number().min(0.35).max(4).optional(),
  legs: z.number().min(0.22).max(0.72).optional(),
  arm: z.number().min(0.15).max(0.56).optional(),
  eyes: unit.optional(),
  jaw: z.number().min(0.25).max(1).optional(),
  neck: z.number().min(0.12).max(1.2).optional(),
  tilt: z.number().min(-180).max(180).optional(),
  joints: points
    .optional()
    .describe("Override absolute joint positions, e.g. leftShoulder, leftElbow, leftWrist, leftHip."),
  color: swatch.optional(),
  label: text.optional(),
  calibrate: points
    .optional()
    .describe(
      "Reference landmarks for projected ratios. Use crown, chin, floor, left/rightTemple, left/rightShoulder and left/rightHip.",
    ),
});
const hand = z.strictObject({
  wrist: point,
  axis: point.describe("Middle knuckle for open pose; grip center when gripping a handle."),
  side: z
    .enum(["left", "right"])
    .describe(
      "For an upward hand, left places the thumb to the left. For a grip along a vertical pole, left means fingers curl left.",
    ),
  pose: z.enum(["open", "grip"]).optional(),
  age: z.number().min(0).max(100).optional(),
  color: swatch.optional(),
  width: z.number().min(0.25).max(2).optional(),
  finger_length: z.number().min(0.3).max(1.8).optional(),
  contact: box.optional().describe("Handle centerline [x1,y1,x2,y2]"),
  diameter: z.number().positive().max(4096).optional(),
  joints: points.optional(),
});
const guideFields = {
  figures: z.array(figure).max(12).optional(),
  hands: z.array(hand).max(12).optional(),
  rulers: z.array(ruler).max(48).optional(),
  points: points.optional(),
  perspective: z
    .strictObject({
      vanishing: z.array(point).min(1).max(3),
      horizon: num.optional(),
      rays: z.int().min(2).max(64).optional(),
    })
    .optional(),
  labels: z.boolean().optional(),
  strength: unit.optional(),
  forms: z.boolean().optional().describe("Draw tapered limb envelopes and palm planes."),
  stroke_scale: z.number().min(0.25).max(5).optional(),
};
const pair = z.array(point).length(2);
const stamp = z.strictObject({ at: unit, color: swatch, opacity: unit.optional() });
const viewOpts = z.strictObject(preview).optional();
const transaction = z.strictObject({
  ...target,
  steps: z.array(z.union([
    z.strictObject({
      tool: z.literal("layers"), action: z.enum(["ensure", "set"]), layer: ref,
      group: z.boolean().optional(), name: text.optional(), visible: z.boolean().optional(),
      opacity: unit.optional(), inherit_alpha: z.boolean().optional(), alpha_lock: z.boolean().optional(),
      collapsed: z.boolean().optional(), blend: z.enum(["normal", "multiply", "screen", "overlay",
        "addition", "darken", "lighten", "color_dodge", "color_burn", "soft_light_svg", "hard_light", "erase"]).optional(),
    }),
    z.strictObject({ tool: z.enum(["paint", "fill"]), layer: ref, ...style,
      strokes: batch.shape.strokes, fast: batch.shape.fast }),
    z.strictObject({
      tool: z.literal("effects"), action: z.literal("filter"), layer: ref,
      filter: z.enum(["gaussian", "hsl", "invert", "desaturate"]),
      name: text.optional(), mask: ref.optional(), selection: z.boolean().optional(),
      mask_scope: z.enum(["auto", "canvas"]).optional(),
      radius: z.number().min(0.1).max(200).optional(), hue: z.number().min(-180).max(180).optional(),
      saturation: z.number().min(-100).max(100).optional(), lightness: z.number().min(-100).max(100).optional(),
    }),
  ])).min(1).max(64).describe("One undo group, up to 512 total strokes. Use paths to address newly ensured layers."),
  preview: z.strictObject(preview).optional(), record_frame: z.boolean().optional(),
});
const analysisFields = {
  samples: z.array(z.array(z.int().nonnegative()).length(2)).min(1).max(128).optional()
    .describe("Native canvas pixel locations. Named points are also accepted."),
  sample_radius: z.int().min(0).max(32).optional().describe("Box-mean radius in source pixels, default 0."),
  visual: z.enum(["none", "heatmap", "edges", "both"]).optional()
    .describe("analyze with a file: difference maps. Default both. Omit file for canvas stats only."),
  edge_threshold: z.number().min(1).max(255).optional().describe("Gradient magnitude in luma levels, default 24."),
  edge_tolerance: z.int().min(0).max(4).optional().describe("Contour matching radius in analysis pixels, default 1."),
  heat_max: z.number().min(0.1).max(200).optional().describe("Heatmap saturation in CIE76 units, default 30."),
};
export const schemas = {
  transaction,
  studio_state: z.strictObject({
    action: z.enum(["get", "launch", "pause", "resume", "stop", "receipt"]).optional(),
    lookup: key.optional(),
  }),
  canvas: z.strictObject({
    action: z.enum(["new", "open", "close", "mirror"]),
    title: text.optional(),
    mirror: z.boolean().optional(),
    width: z.int().min(8).max(16384).optional(),
    height: z.int().min(8).max(16384).optional(),
    background: z.union([swatch, z.literal("transparent")]).optional(),
    file: file.optional(),
    doc: id.optional(),
    op_id: op,
  }),
  layers: z.strictObject({
    ...target,
    action: z
      .enum([
        "list",
        "ensure",
        "set",
        "activate",
        "duplicate",
        "trial",
        "move",
        "merge_down",
        "clip",
        "release",
        "mask",
      ])
      .optional(),
    parent: ref
      .optional()
      .describe("For move: group UUID/path or / for document root, defaults to current parent."),
    above: ref.optional(),
    index: z.int().min(0).optional().describe("Position after removal, bottom is zero."),
    source: z.enum(["selection", "opaque", "transparent"]).optional(),
    invert: z.boolean().optional(),
    collapsed: z.boolean().optional(),
    layer: ref.optional(),
    group: z.boolean().optional(),
    name: text.optional(),
    visible: z.boolean().optional(),
    locked: z.boolean().optional(),
    alpha_lock: z.boolean().optional(),
    inherit_alpha: z.boolean().optional(),
    opacity: unit.optional(),
    blend: z
      .enum([
        "normal",
        "multiply",
        "screen",
        "overlay",
        "addition",
        "darken",
        "lighten",
        "color_dodge",
        "color_burn",
        "soft_light_svg",
        "hard_light",
        "erase",
      ])
      .optional(),
  }),
  brushes: z.strictObject({
    action: z.enum(["list", "get", "set"]).optional(),
    doc: id.optional(),
    query: z.string().max(128).optional(),
    offset: z.int().nonnegative().optional(),
    limit: z.int().min(1).max(128).optional(),
    op_id: op,
    ...style,
  }),
  palette: z.strictObject({
    ...target,
    action: z.enum(["get", "set", "sample"]).optional(),
    colors: z.record(text, swatch).optional(),
    x: z.int().nonnegative().optional(),
    y: z.int().nonnegative().optional(),
  }),
  paint: batch,
  fill: batch,
  selection: z.strictObject({
    ...target,
    action: z.enum(["get", "rect", "clear", "invert", "grow", "shrink", "feather"]).optional(),
    region: region.optional(),
    radius: z.int().min(1).max(512).optional(),
  }),
  preview: z.strictObject({ doc: id, ...preview }),
  history: z.strictObject({
    ...target,
    action: z.enum(["undo", "redo", "keep", "revert", "undo_batch", "redo_batch", "batches"]),
    layer: ref.optional(),
    batch: key
      .optional()
      .describe("Optional expected last batch ID. Conflicts leave the layer untouched."),
  }),
  transform: z.strictObject({
    ...target,
    layer: ref,
    action: z.enum(["affine", "warp", "patch", "inspect"]),
    mask: ref.optional(),
    pivot: point.optional(),
    move: point.optional(),
    degrees: z.number().min(-360).max(360).optional(),
    scale: z
      .union([z.number().positive().max(32), z.array(z.number().positive().max(32)).length(2)])
      .optional(),
    pins: z
      .array(box)
      .min(1)
      .max(80)
      .optional()
      .describe("Warp pin [fromX,fromY,toX,toY]. A pin with equal points stays still."),
    region: region.optional().describe("Surround warp pins with fixed anchors around this rectangle."),
    grid: z.int().min(1).max(10).optional(),
    mode: z
      .enum(["affine", "similarity", "rigid", "mesh"])
      .optional()
      .describe(
        "Mesh uses fixed outer cells. Similarity/affine/rigid are smooth falloff warps, not a hard boundary.",
      ),
    falloff: z.number().min(0.1).max(4).optional(),
    name: text.optional(),
    preview: viewOpts,
  }),
  effects: z.strictObject({
    ...target,
    action: z.enum(["list", "filter", "gradient"]),
    layer: ref.optional(),
    filter: z.enum(["gaussian", "hsl", "invert", "desaturate"]).optional(),
    mask: ref.optional(),
    mask_scope: z.enum(["auto", "canvas"]).optional().describe(
      "For new Gaussian masks without an explicit selection. Auto bounds a static paint layer's first mask to its ink and grows it on Atelier edits. Canvas keeps a fixed full selection.",
    ),
    name: text.optional(),
    radius: z.number().min(0.1).max(200).optional(),
    hue: z.number().min(-180).max(180).optional(),
    saturation: z.number().min(-100).max(100).optional(),
    lightness: z.number().min(-100).max(100).optional(),
    selection: z.boolean().optional(),
    from: point.optional(),
    to: point.optional(),
    shape: z.enum(["linear", "radial", "bilinear", "square", "conical"]).optional(),
    stops: z.array(stamp).min(2).max(32).optional(),
    opacity: unit.optional(),
    clip: z.boolean().optional(),
    preview: viewOpts,
  }),
  guides: z.strictObject({
    ...target,
    action: z.enum(["preview", "measure", "draw", "presets", "sheet"]).optional(),
    ...guideFields,
    ages: z
      .array(z.number().min(0).max(100))
      .min(1)
      .max(8)
      .optional()
      .describe(
        "Age comparison plate, default 14–18. For custom plates pass up to eight figures instead.",
      ),
    mirror: z.boolean().optional(),
    region: region.optional(),
    max_side: preview.max_side,
    scale: preview.scale,
    layer: ref.optional().describe("draw creates a new editable guide layer; preview is ephemeral."),
  }),
  reference: z.strictObject({
    doc: id,
    action: z.enum(["list", "pair", "overlay", "measure", "analyze"]).optional(),
    ...analysisFields,
    file: file
      .optional()
      .describe("Local PNG, JPEG or WebP relative to the references/ directory in artwork root."),
    anchors: pair
      .optional()
      .describe("Two reference pixels paired with target anchors in canvas pixels."),
    target: pair.optional(),
    opacity: unit.optional(),
    reference_region: region.optional(),
    landmarks: points.optional(),
    ...preview,
    ...guideFields,
  }),
  checkpoint: z.strictObject({ ...target, file: file.optional(), update: z.boolean().optional() }),
  export: z.strictObject({ ...target, file }),
};

export const descriptions: Record<keyof typeof schemas, string> = {
  transaction: "Use for edits that should be undone together, such as creating, painting and filtering one layer. undo_batch reverts the whole transaction. Submit independent details separately. Up to 64 ordered layers.ensure/set, paint/fill or effects.filter steps on one document. One revision and optional preview. Rolls back failed edits. Static RGBA/U8 paint only.",
  studio_state:
    "Read active doc token, layer, brush, palette, revision and progress. Explicit launch starts Krita. Pause/resume/stop affect painting at stroke boundaries. receipt uses lookup=op_id.",
  canvas:
    "New RGBA/U8 sRGB canvas, open project KRA, close saved Atelier doc, or mirror the interactive view. Does not flip pixels.",
  layers:
    "List bottom-to-top with bounds, ensure, activate, set, duplicate, trial, reorder or reparent (move), merge_down, clip/release via alpha inheritance, or add a transparency mask from selection/opaque/transparent.",
  brushes:
    "Search installed preset names with list and query. Get or set brush parameters on an active doc. Batch style may override per stroke.",
  palette:
    "Get or set named #RRGGBB swatches embedded in the KRA, or sample a composite pixel at x,y. Use @name in strokes.",
  paint:
    "Use a separate call for a single stroke you may redo, such as an eyelid, lip corner or finger contour. Preview small batches of related marks before continuing. Use path + pressure for native brush curves, width for filled tapers, soft_ellipse for radial color, or lines, dots, rects and ellipses. Use fast:true for dense batches.",
  fill: "Fill paths, rectangles, ellipses and dots within the active selection. Use [x,y,width,height] for rectangles and ellipses. Same batch format as paint. Split shapes into separate calls when they may need independent undo.",
  selection:
    "Read current selection, create rect from region with optional feather radius, clear, invert, grow, shrink or feather the selection.",
  preview:
    "Render a whole document or region directly to PNG, optionally isolating a layer by ID/path. Does not change the view or zoom.",
  history:
    "batches lists session history. undo_batch/redo_batch restore one entire reversible paint, fill or transaction call, including all its strokes. Use the transaction op_id as batch and omit layer. Conflicts are rejected. Native undo/redo use Krita's separate history. keep/revert switches a trial.",
  transform:
    "Editable native affine or warp mask on layer/group. Use patch for a strict rectangular edit on a new static paint-layer trial (no masks): supply region and pins. Revert with history. Pass mask to replace mask parameters; inspect reads mask.",
  effects:
    "Native adjustable filter mask (Gaussian blur, HSL, invert, desaturate) or editable gradient fill layer in a group. Supports selections. list returns installed choices.",
  guides:
    "Measure landmarks, sketch age-adjustable figures, hand joints/grip, head rulers and vanishing lines. Preview or sheet (age comparison) is transient. presets lists design ratios; draw writes only to a fresh layer. Ratios use projected coordinates.",
  reference:
    "Read-only local comparisons. List, measure, pair or overlay. Use analyze for native samples, luma, saturation, noise, CIE76 heatmap and contours. Default alignment fits the full canvas. Pass reference_region for local fitting or anchors with target.",
  checkpoint:
    "Save layered KRA. Omit file for a new timestamped checkpoint. update=true only allows updating the same open KRA.",
  export: "Write a new composite PNG under the artwork root. Does not change the KRA filename.",
};
