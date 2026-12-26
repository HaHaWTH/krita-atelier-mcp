# Tool guide

Atelier exposes [17 MCP tools](#tool-index). The [input schemas](../src/schema.ts) define their fields. The first response block is JSON text. When a call produces a preview, the second block is a PNG. The [example client](../examples/client.ts) exercises both over stdio.

## First marks

Start with `studio_state`. If needed, `{"action":"launch"}` starts the configured Krita executable. Wait for `busy: false`. Create a canvas with `canvas`.

```json
{"action":"new","title":"First marks","width":800,"height":480,"background":"#FFF6EC"}
```

Replace the example `doc` token below with the one the call returns. Create a layer with `layers`.

```json
{"doc":"0123456789abcdef","action":"ensure","layer":"Study/Ink"}
```

Use `brushes` with `{"query":"Basic"}` to find a preset. Then call `paint`.

```json
{
  "doc":"0123456789abcdef",
  "layer":"Study/Ink",
  "brush":"b) Basic-1",
  "color":"#18374F",
  "size":16,
  "strokes":[
    {"path":"M84 314 C170 115 530 93 710 300","width":[0,1,0.72,0]},
    {"path":"M146 321 Q370 182 667 322 L592 360 L219 360 Z","fill":true,"color":"#2D7C83"},
    {"dot":[414,204],"size":84,"color":"#FA985D"}
  ],
  "preview":{},
  "record_frame":true
}
```

Use `checkpoint` with the same `doc` and `"file":"studies/First.kra"`. Call `export` with `"file":"studies/First.png"` to create a composite. Each file uses a fresh name under the configured artwork directory. A checkpoint with no filename gets a timestamped name. Updating an existing file requires the current document's KRA name and `update: true`.

## Tool index

| Tool | Actions and behavior |
| --- | --- |
| `studio_state` | Get version, session, busy state, documents, revision and active view. Launch, pause, resume, stop, or look up a receipt. |
| `canvas` | Create an RGBA/U8 document up to 64 megapixels, open an artwork KRA, mirror the active view, or close a saved unmodified managed document. |
| `layers` | List, ensure, activate, set properties, duplicate, make a trial, move, merge down, clip, release, or add a transparency mask. Indices start at the bottom. |
| `brushes` | Search presets with `query`, `offset` and `limit`. Get or set the active brush. A batch restores the prior brush in the same view. |
| `palette` | Set or read named colors stored in the document, or sample the composite at `x` and `y`. Use `@name` for a stored color. |
| `transaction` | Commit ordered layer, paint and filter steps with a shared refresh, preview and history entry. |
| `paint` | Draw paths, lines, dots, rectangles, ellipses, radial `soft_ellipse` dabs and filled shapes with per-stroke overrides. |
| `fill` | Use the same batch structure with filled geometry by default. |
| `selection` | Get, set a rectangle, feather, invert, grow, shrink, or clear the selection. Active selections affect painting. |
| `preview` | Return a composite or isolated layer PNG. Options include `region`, `mirror`, `scale`, and `max_side`. |
| `history` | Inspect batches, undo or redo a batch, use native undo or redo, or keep or revert a trial by its layer ID. |
| `transform` | Add or edit an affine or warp mask, inspect a mask, or apply a bounded patch to a trial of a static paint layer. |
| `effects` | List filters, add or edit Gaussian blur, HSL, invert or desaturation masks, or create an editable gradient fill. |
| `guides` | Preview, measure, draw to a new layer, list presets or render a comparison sheet. See [figure construction](figures.md). |
| `reference` | List, measure, pair, overlay or analyze local PNG, JPEG and WebP references. These operations leave the canvas unchanged. |
| `checkpoint` | Save a layered KRA in the artwork directory. |
| `export` | Write a new sRGB PNG with alpha, retaining the document's current filename. |

## Coordinates and batches

Coordinates are in document pixels with the origin at top left. Mirroring leaves coordinates intact. A region, rectangle, or ellipse uses `[x,y,width,height]`. A line uses its two endpoints. A dot uses its center and the brush diameter.

Paths accept absolute `M`, `L`, `Q`, `C` and `Z`. Repeated coordinate pairs after a move become lines. Use `width` on one open path for a filled taper with diameter multipliers. Use `pressure` for brush-engine pressure, sampled along a path or given as two values on a line. The preset controls the visible pressure response.

Each batch contains 1 to 512 entries, with up to 6,144 segments after pressure sampling. `fast: true` groups work and temporarily suspends eligible filter masks. A positive `delay_ms` spaces out strokes. By default a completely off-canvas mark rejects the batch before painting. `off_canvas: "skip"` returns zero-based skipped indices and preserves partially visible marks.

## Transactions

Choose each call by what you would undo together. `undo_batch` restores the whole reversible call. Multiple `paint` steps inside one `transaction` share that history entry. Keep unrelated edits separate even when combining them would save calls.

- Group a layer, its base color and its filter in a transaction when they form one edit.
- For a small batch, put a few strokes in the `strokes` array of a standalone `paint` or `fill` call. A lock of hair, a fold or a cluster of highlights can each form one batch.
- For an eyelid, lip corner or finger contour you may revise independently, send a single stroke in its own `paint` call with `preview` set to the relevant crop. Review it before continuing.

Call `transaction` with one document token and 1–64 ordered steps. Each step uses a flat `tool` field and that tool's arguments. A unique path can address a layer created earlier in the same call.

```json
{
  "doc":"0123456789abcdef",
  "op_id":"sunset-light-1",
  "steps":[
    {"tool":"layers","action":"ensure","layer":"Sky/Glow","blend":"screen"},
    {"tool":"paint","layer":"Sky/Glow","strokes":[
      {"soft_ellipse":{"center":[290,160],"radii":[180,36],"rotation":-12,
        "center_color":"#FFDEA8","edge_color":"#F96A54","falloff":"gaussian","feather":0.92},
       "opacity":0.6}
    ]},
    {"tool":"effects","action":"filter","filter":"gaussian","radius":3,"layer":"Sky/Glow"},
    {"tool":"layers","action":"set","layer":"Sky/Glow","opacity":0.8}
  ],
  "preview":{"region":[80,60,420,210]}
}
```

- Use `layers.ensure` for groups and paint layers or `layers.set` for opacity, visibility, blend, inherit alpha, alpha lock, collapse and rename. Only unlocked targets and ancestors are eligible. The layer path names the new node in an ensure step. Use `name` when renaming with set.
- Use `paint` and `fill` on static RGBA/U8 paint layers. Totals across steps are limited to 512 strokes and 6,144 sampled segments. `fast` is per paint step. Use `effects.filter` to create a mask or supply `mask` to edit one. The existing mask keeps its selection.
- The outer request owns `if_revision`, `op_id`, `preview` and `record_frame`. A transaction runs synchronously to keep its edits together. Use ordinary paint batches for pacing and pause/stop at stroke boundaries. Submissions share a single revision and at most one explicit projection refresh. Native Krita jobs may still update dirty regions. `projection_refreshes` reports explicit refreshes.
- Soft ellipses on both new and existing layers share the final explicit refresh.
- A change creates one session history entry. Use `history` with `action: "undo_batch"` or `"redo_batch"` and `batch` set to the transaction's `op_id`. Omit `layer`. A no-op returns `reversible: false`. The history budget is 128 MiB per transaction including changed tiles and retained additions. An oversized transaction rolls back. Apply smaller groups of related edits.
- On success, `completed` counts steps and `strokes` counts painted marks. A transaction that only adjusts opacity can complete several steps with zero strokes.
- On a plugin error, `failed_at` can identify `validation`, `step 0` (the first step), `commit` or `preview`. Check `rolled_back` for successful restoration. If `applied_maybe` is true, inspect the document and history before resuming. A `HISTORY_CONFLICT` leaves the document intact.

## Soft ellipses

A `soft_ellipse` is one radial dab in `paint` or `fill`. Give `center` in canvas pixels and `radii` as horizontal and vertical **radii**. Positive degrees rotate clockwise. Qt renders the ramp directly into bounded tiles on static 8-bit RGBA layers. The active selection clips the dab, and `opacity` and `flow` scale its strength. Alpha lock preserves existing coverage. Erasing requires alpha lock to be off. Use sRGB for matching hex colors.

- The center defaults to the stroke color at opacity 1. The rim defaults to the same color at opacity 0. Set `center_color`, `edge_color`, `center_opacity` and `edge_opacity` to change them. Named swatches work throughout.
- For multiple colors supply 2–32 strictly increasing `stops` in place of the center and edge fields. Stop opacity defaults to 1. Set the last stop to opacity 0 for a transparent edge.
- `falloff` controls each interval. Choose `smoothstep` (default), `linear` or `gaussian`. `feather` sets the fraction of the radius occupied by the gradient. At 1 the ramp starts at the center, at 0.25 the inner 75% is solid and at 0 the whole ellipse is solid.
- Intermediate compositing uses 16 bits per channel before the 8-bit write. The clipped bounding rectangle is limited to 24 MP per dab and 96 MP per batch or transaction.

```json
{"soft_ellipse":{"center":[170,90],"radii":[80,50],"stops":[
  {"at":0,"color":"#FFFFDE"},{"at":0.42,"color":"#FFAC64","opacity":0.5},
  {"at":1,"color":"#F66A6E","opacity":0}
]}}
```

## Reference measurements

Use `reference` with `action: "analyze"`. With no file, this returns canvas or isolated-layer statistics and samples. A file adds an aligned comparison. All reads stay within the configured reference directory. The operation leaves the canvas, active view, revision and history intact.

```json
{
  "doc":"0123456789abcdef","action":"analyze","file":"study.png",
  "region":[100,60,300,180],"samples":[[135,95],[200,120]],
  "points":{"rim":[242,185]},"sample_radius":2,"visual":"both"
}
```

- Default alignment fits the full reference to the full canvas, preserving aspect ratio. `region` restricts the measured canvas area, up to 24 MP. Set `reference_region` to fit a particular source crop into that area. An `anchors` and `target` pair overrides fitting with a similarity transform. Only overlap counts. `mirror` flips the output panels independently.
- `samples` then named `points` give up to 128 canvas locations. Each reports a native pixel or alpha-weighted square mean within radius 0–32 in each source's own pixels. Sample deltas use straight RGB. A point outside the reference has `reference: null`.
- `canvas` and `reference` give mean RGB, Rec. 709 luma (0–255), HSV saturation (0–100) and noise. Statistics and differences use a white matte on a grid of up to 262,144 pixels. `analysis_size` reports its dimensions. Panel count, zoom and display limits leave these numbers unchanged. Signed differences are canvas minus reference.
- `visual` selects `both` (default with a file), `heatmap`, `edges` or `none`. The heatmap uses CIE76 in sRGB/D65, from deep blue through cyan and yellow to red at `heat_max` (default 30). Read `difference.delta_e76` for mean, maximum and p95. The contour panel uses Sobel luma edges. Pink marks canvas-only edges, cyan marks reference-only edges and light gray marks matches. `edge_threshold` defaults to 24 and `edge_tolerance` to one analysis pixel. `edges` includes precision, recall and F1.
- Noise uses the center luma minus the mean of its four immediate neighbours on native opaque pixels. `sigma_luma` is the median absolute residual scaled for independent Gaussian noise. `residual_rms` includes texture and outlines. Compare similar flat patches. `samples` and `stride` describe the sampling grid. Empty valid sets yield null measurements.

## Gaussian masks on large paintings

For a new Gaussian filter, Atelier defaults to `mask_scope: "auto"`. On a static paint layer with no children, it covers the painted bounds with space for the blur kernel and a spare 64-pixel tile. The result includes `mask_region` in document pixels as `[x, y, width, height]`. A blank layer starts with an empty region. Groups, animated nodes and layers with existing child nodes fall back to canvas coverage.

```json
{"doc":"0123456789abcdef","action":"filter","layer":"Shadows","filter":"gaussian","radius":8,"mask_scope":"auto"}
```

Atelier expands the region as you paint, restore a batch or increase the radius. Undoing a standalone `paint` or `fill` keeps the larger region. Undoing a `transaction` also restores the mask bands and tracking data changed by that transaction. Copies and trials track their regions independently. The tracking data is saved in a KRA annotation. Unmarked masks stay under manual control. On detecting manual changes in the original white region or a band about to be added, Atelier stops growing that mask and keeps the edits.

Use `mask_scope: "canvas"` for immediate coverage of manual brushwork throughout the canvas. With an automatic mask, native edits outside its bounds are reconciled on the next Atelier batch on that layer, native history request, checkpoint or export. Use `selection: true` alone for an explicit selection. When changing an existing filter, supply its `mask` ID and omit `mask_scope`.

Paint and fill replies report `expanded_masks` and `projection_update`. Normal strokes use Krita's incremental updates. Soft ellipses, raw mask writes, resumed filters and interrupted batches trigger a full refresh. Saving and exporting also synchronize the full composite. PNG previews clear hidden RGB at zero alpha for stable comparisons while preserving the original layer data.

Run `npm run performance` with the plugin installed to exercise incremental previews, empty layers, growth, history, copies, explicit selections and KRA round trips on fresh test canvases.

## Corrections and history

Use layer UUIDs or unique paths. `layers` with `action: "trial"` duplicates the original and hides it. Use the trial's ID for `history` with `keep` or `revert`. Both versions remain in the document.

A warp pin is `[fromX,fromY,toX,toY]`. Equal pairs anchor a point. Free warps can influence surrounding pixels. For a strict rectangular edit, choose `patch` and a `region` on a static unmasked paint layer. Inspect the trial before committing to it.

Check `reversible` and inspect `history` with `action: "batches"`. Each document has undo and redo lists, newest eligible entry first. The optional `batch` field checks the next entry's `op_id`. A different ID returns `STALE`. Conflicting edits return `HISTORY_CONFLICT`. For a transaction, omit `layer`.

Standalone `paint` and `fill` track eligible static RGBA/U8 layers in memory by default. Set `batch_history: false` on a standalone call to skip its history entry. The shared ledger holds up to 64 entries and 192 MiB. Native undo and redo use Krita's separate history.

## Transport and recovery

- Bind each operation to the current `doc`. `if_revision` checks Atelier's revision counter. Manual brushwork may also change the painting, so inspect the canvas when switching control.
- Give a mutation a unique `op_id` to support retries. On interruption, request `studio_state` with `action: "receipt"` and `lookup` set to that ID. The plugin caches up to 512 mutation receipts per session. An identical retry returns the cached result without its preview. Reusing the ID for different input returns `DUPLICATE`.
- After `STOPPED`, check `completed` and `reversible`. After `WRONG_DOCUMENT` or `STALE`, refresh state before planning a new operation.

## Portable replay

Add `record_frame: true` to selected `paint`, `fill` or `transaction` calls. A transaction records one frame for the whole call and reuses its preview, including any crop or mirror. Omit `preview` or use `preview: {}` for a full-canvas frame. Checkpoint the same document in that session. Use the `session` value returned by `studio_state` and the artwork-relative KRA name.

```powershell
npm.cmd run replay -- "<session>" "studies/First.kra" "First marks"
```

The viewer is written beside the checkpoint as `First-replay.html`. For side-by-side comparison, append `--compare "study.png"` on the first export. That PNG comes from the artwork directory's `references` folder. The exporter refuses to overwrite an existing viewer.

The viewer starts on the last recorded frame. Use Play, the slider, arrow keys, or the speed menu to review the stages. The counter sums strokes from recorded calls. A recorded opacity adjustment adds a frame and leaves the stroke count unchanged. Intervening manual changes appear in the next snapshot. The exporter limits each image to 32 MiB and total image input to 192 MiB.
