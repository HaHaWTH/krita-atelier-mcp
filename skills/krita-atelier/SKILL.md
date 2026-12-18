---
name: krita-atelier
description: Paint, inspect, or revise layered illustrations in Krita through the Krita Atelier MCP tools. Use for native brushwork, figure construction, perspective, reference alignment, editable masks, targeted retouching, and layered painting delivery.
---

# Krita Atelier

## Establish the canvas

1. Read `studio_state`. If the bridge is offline and a live painting session is intended, use `studio_state` with `action: "launch"`. Respect a paused session.
2. Bind calls to the active `doc`. For new work use `canvas` with `action: "new"` and explicit dimensions. For revisions inspect the existing layer tree, locks, selection, and a composite `preview` first.
3. Use the returned layer UUID when names repeat. Use `if_revision` for edits planned against a known Atelier revision. A document switch or unexpected change calls for a fresh preview.
4. Coordinates are document pixels measured from the upper left. A mirrored view changes only the display. A crop is `[x, y, width, height]`. Convert observations in a resized crop back to full canvas coordinates.

## Compose before detailing

- Pick a focal point, a clear silhouette, and three value groups. Check them in a small composite. A larger canvas often needs fewer, wider marks at this stage.
- If a reference is available, use `reference` with `action: "pair"` for visual comparison. For `overlay`, match two widely separated anchors to canvas targets. Use a third landmark to judge perspective and pose drift. Keep transient guides separate from painted layers.
- For figures, locate the line of action, rib cage, pelvis, support foot, and contacts. Measure head height from crown to chin and compare shoulder joints in head widths. Calibrate with visible landmarks. Clothing, perspective, and foreshortening change the projected outline.
- For hands, place the wrist and palm plane first. Mark the grip axis and diameter, then alternate visible fingers and occluded edges around the object. Inspect each contact at high magnification.
- Use `guides` in preview mode for checks. Use `draw` only when an editable construction layer belongs in the painting.

## Make a pass

Create a named layer with `layers` and `action: "ensure"`. Separate silhouettes, shadows, and accents by the edits they may need. Set named swatches with `palette`. Search `brushes` for an installed preset before selecting it.

Use `fill` for closed shapes and `paint` for open contours. The following strokes illustrate a solid shape, a tapered mark, and a pressure curve in a `paint` batch.

```json
[
  {"path":"M80 168 Q144 52 232 144 L160 204 Z","fill":true,"color":"#264861"},
  {"path":"M82 164 Q146 60 230 141","width":[0,1,0.35,0],"size":9,"color":"#FFE3AA"},
  {"path":"M98 185 C140 165 163 191 201 159","pressure":[0.1,0.85,0.05],"size":6,"color":"#6AB1AD"}
]
```

`width` creates a filled contour with predictable ends. `pressure` drives the brush engine and depends on the preset. Apply each to a single open path. Keep batches coherent enough to undo together. Inspect `completed`, `skipped`, and `reversible`. Use `fast` for dense work and `preview` on the last batch of each pass.

## Critique and revise

- Alternate a small mirrored composite with crops at the intended display size. Judge balance, negative space, tangencies, lost edges, and light direction. Revise the largest visible issue first.
- Use an editable affine or warp mask for broad corrections. Anchor surrounding landmarks. For a bounded change on a static paint layer, use `transform` with `action: "patch"` and inspect the edges of the region.
- Compare trial layers with their originals before `history` with `keep` or `revert`. For a reversible batch use `undo_batch` with its batch ID. A native undo steps through Krita history separately.
- After an interrupted request, check `studio_state` with `action: "receipt"` and `lookup` set to the original `op_id`. Inspect the canvas before resuming. An identical retry uses the same ID. A changed request gets a fresh ID.

## Deliver

Match the requested format. Use `checkpoint` for an editable KRA and `export` for a flattened PNG. Use a new name for each milestone. Leave other documents and existing layers intact. When progress playback is wanted, set `record_frame` on selected painting batches and checkpoint the same document in that session. Confirm the final composite, including the borders and visibility of construction layers.
