# Tool guide

Atelier exposes 16 MCP tools. The [input schemas](../src/schema.ts) define all accepted fields. The first response block is JSON text. When a call produces a preview, the second block is a PNG. The [example client](../examples/client.ts) exercises both over stdio.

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
| `paint` | Draw paths, lines, dots, rectangles, ellipses, and filled shapes with per-stroke overrides. |
| `fill` | Use the same batch structure with filled geometry by default. |
| `selection` | Get, set a rectangle, feather, invert, grow, shrink, or clear the selection. Active selections affect painting. |
| `preview` | Return a composite or isolated layer PNG. Options include `region`, `mirror`, `scale`, and `max_side`. |
| `history` | Inspect batches, undo or redo a batch, use native undo or redo, or keep or revert a trial by its layer ID. |
| `transform` | Add or edit an affine or warp mask, inspect a mask, or apply a bounded patch to a trial of a static paint layer. |
| `effects` | List filters, add or edit Gaussian blur, HSL, invert or desaturation masks, or create an editable gradient fill. |
| `guides` | Preview, measure, draw to a new layer, list presets or render a comparison sheet. See [figure construction](figures.md). |
| `reference` | List, measure, pair, or align local PNG, JPEG, and WebP references. These operations leave the canvas unchanged. |
| `checkpoint` | Save a layered KRA in the artwork directory. |
| `export` | Write a new sRGB PNG with alpha, retaining the document's current filename. |

## Coordinates and batches

Coordinates are in document pixels with the origin at top left. Mirroring leaves coordinates intact. A region, rectangle, or ellipse uses `[x,y,width,height]`. A line uses its two endpoints. A dot uses its center and the brush diameter.

Paths accept absolute `M`, `L`, `Q`, `C` and `Z`. Repeated coordinate pairs after a move become lines. Use `width` on one open path for a filled taper with diameter multipliers. Use `pressure` for brush-engine pressure, sampled along a path or given as two values on a line. The preset controls the visible pressure response.

Each batch contains 1 to 512 entries, with up to 6,144 segments after pressure sampling. `fast: true` groups work and temporarily suspends eligible filter masks. A positive `delay_ms` spaces out strokes. By default a completely off-canvas mark rejects the batch before painting. `off_canvas: "skip"` returns zero-based skipped indices and preserves partially visible marks.

## Gaussian masks on large paintings

For a new Gaussian filter, Atelier defaults to `mask_scope: "auto"`. On a static paint layer with no children, it covers the painted bounds with space for the blur kernel and a spare 64-pixel tile. The result includes `mask_region` in document pixels as `[x, y, width, height]`. A blank layer starts with an empty region. Groups, animated nodes and layers with existing child nodes fall back to canvas coverage.

```json
{"doc":"0123456789abcdef","action":"filter","layer":"Shadows","filter":"gaussian","radius":8,"mask_scope":"auto"}
```

Atelier expands the region as you paint, restore a batch or increase the radius. It keeps the larger region on undo. Copies and trials track their regions independently. The tracking data is saved in a KRA annotation. Unmarked masks stay under manual control. On detecting manual changes in the original white region or a band about to be added, Atelier stops growing that mask and keeps the edits.

Use `mask_scope: "canvas"` for immediate coverage of manual brushwork throughout the canvas. With an automatic mask, native edits outside its bounds are reconciled on the next Atelier batch on that layer, native history request, checkpoint or export. Use `selection: true` alone for an explicit selection. When changing an existing filter, supply its `mask` ID and omit `mask_scope`.

Paint and fill replies report `expanded_masks` and `projection_update`. Normal strokes use Krita's incremental updates. Raw mask writes, resumed filters and interrupted batches trigger a full refresh. Saving and exporting also synchronize the full composite. PNG previews clear hidden RGB at zero alpha for stable comparisons while preserving the original layer data.

Run `npm run performance` with the plugin installed to exercise incremental previews, empty layers, growth, history, copies, explicit selections and KRA round trips on fresh test canvases.

## Corrections and history

Use layer UUIDs or unique paths. `layers` with `action: "trial"` duplicates the original and hides it. Use the trial's ID for `history` with `keep` or `revert`. Both versions remain in the document.

A warp pin is `[fromX,fromY,toX,toY]`. Equal pairs anchor a point. Free warps can influence surrounding pixels. For a strict rectangular edit, choose `patch` and a `region` on a static unmasked paint layer. Inspect the trial before committing to it.

Batch history tracks eligible static RGBA/U8 layers in memory. Check `reversible` and use `history` with `action: "undo_batch"` and the returned `op_id` as `batch`. Conflicting tile edits stop a restore. The ledger is bounded to 64 entries and 192 MiB. Native undo and redo use Krita's separate history.

## Transport and recovery

- Bind each operation to the current `doc`. `if_revision` checks Atelier's revision counter. Manual brushwork may also change the painting, so inspect the canvas when switching control.
- Give a mutation a unique `op_id` to support retries. On interruption, request `studio_state` with `action: "receipt"` and `lookup` set to that ID. The plugin caches up to 512 mutation receipts per session. An identical retry returns the cached result without its preview. Reusing the ID for different input returns `DUPLICATE`.
- After `STOPPED`, check `completed` and `reversible`. After `WRONG_DOCUMENT` or `STALE`, refresh state before planning a new operation.

## Portable replay

Add `record_frame: true` to selected batches. Checkpoint the same document in that session. Use the `session` value returned by `studio_state` and the artwork-relative KRA name.

```powershell
npm.cmd run replay -- "<session>" "studies/First.kra" "First marks"
```

The viewer is written beside the checkpoint as `First-replay.html`. For side-by-side comparison, append `--compare "study.png"` on the first export. That PNG comes from the artwork directory's `references` folder. The exporter refuses to overwrite an existing viewer.

The viewer starts on the last recorded frame. Use Play, the slider, arrow keys, or the speed menu to review the stages. Counts reflect recorded batches. Intervening manual changes appear in the next snapshot. The exporter limits each image to 32 MiB and total image input to 192 MiB.
