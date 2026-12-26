# Figure construction

![A transient pose overlay with a perspective grid, shoulder ruler and enlarged grip](media/gesture.png)

Run `npm run figures` with Krita connected to generate this overlay, two age comparison sheets, an editable construction layer and a KRA round-trip check. The source is [tests/figures.ts](../tests/figures.ts).

## Place a figure

Use `guides` with the active document token. The default preview is transient. A call with `action: "draw"` writes to a fresh layer.

```json
{
  "doc":"0123456789abcdef",
  "action":"preview",
  "figures":[{
    "age":16, "origin":[407,73], "height":788, "tilt":-8,
    "joints":{"leftElbow":[246,339],"leftWrist":[206,245],
              "rightElbow":[548,399],"rightWrist":[667,382]}
  }],
  "hands":[{
    "wrist":[206,245],"axis":[205,192],"side":"left",
    "pose":"grip","contact":[185,30,214,549],"diameter":15
  }],
  "perspective":{"vanishing":[[-600,493],[2350,493]],"horizon":493,"rays":18},
  "forms":true
}
```

`origin` locates the crown. `height` sets the projected height in pixels. `heads` expresses the figure's height in head lengths. `shoulders` measures joint spacing in head widths, excluding clothing. The age presets are illustration starting points. Use `action: "sheet"` with up to eight `ages` to compare silhouettes or pass custom `figures`. The default sheet spans ages 14 through 18.

## Read a reference

Place a reference image under the artwork directory's `references` folder. Use `reference` with `action: "pair"` to inspect both images. For `overlay`, supply two reference `anchors` and two corresponding canvas `target` points. The preview applies the resulting alignment to the reference.

To check a contour, reuse the same anchor pairs with [`reference` and `action: "analyze"`](tools.md#reference-measurements), set `region` in canvas pixels and choose `visual: "edges"`. Send a finger outline you may revise independently in its own `paint` call with a cropped `preview`.

Measure crown, chin, floor, temples, shoulders, and hips in the same view. Use `calibrate` for projected landmark ratios, then override individual joints where foreshortening or a bent pose changes the silhouette.

For an open hand, `axis` is the middle knuckle. For a grip, `axis` is the grip center and `contact` is the handle centerline. Specify its diameter, check which side the fingers curl toward, and inspect the thumb separately. Use a crop to resolve which contour passes in front of the handle.
