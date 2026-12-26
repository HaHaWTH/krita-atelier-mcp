import { test } from "node:test";
import assert from "node:assert/strict";
import { schemas } from "../src/schema.ts";

const doc = "0123456789abcdef";
const layer = "Light/Rim";
const dab = { center: [101.5, 84], radii: [110, 18], rotation: -45, center_color: "@sun" };
const ink = { tool: "paint", layer, strokes: [{ soft_ellipse: dab }] };
const ensure = { tool: "layers", layer, action: "ensure" };
const filter = { tool: "effects", action: "filter", layer, filter: "gaussian", radius: 6 };

test("Transaction has one document, revision, preview, and bounded edit surface", () => {
  const schema = schemas.transaction;
  const steps = [ensure, ink, filter, { ...ensure, action: "set", opacity: 0.5 }];
  assert(schema.safeParse({ doc, steps, preview: {}, if_revision: 2, op_id: "a.2" }).success);
  assert(schema.safeParse({ doc, steps: [{ ...filter, mask: "Light/Rim/Blur" }] }).success);
  for (const bad of [
    [], Array(65).fill(ensure), [{ ...ink, preview: {} }], [{ ...ink, doc }],
    [{ ...ink, batch_history: false }], [{ ...ink, op_id: "repeat" }], [{ ...filter, file: "x" }],
    [{ ...ensure, action: "merge_down" }], [{ ...ensure, locked: false }], [{ tool: "transaction", steps }],
    [{ tool: "canvas", action: "close" }], [{ tool: "checkpoint" }], [{ tool: "export", file: "a.png" }],
  ]) assert(!schema.safeParse({ doc, steps: bad }).success);
});

test("Soft ellipse colors, radii, transfer functions and stop limits are typed", () => {
  const stops = [{ at: 0, color: "@sun" }, { at: 1, color: "#333399", opacity: 0 }];
  const ok = (soft_ellipse: unknown) => schemas.fill.safeParse({ doc, layer, strokes: [{ soft_ellipse }] }).success;
  for (const falloff of ["linear", "smoothstep", "gaussian"]) assert(ok({ ...dab, falloff, feather: 0.5 }));
  assert(ok({ center: [8, 20], radii: [3, 4], stops }));
  for (const invalid of [
    { radii: [0, 6] }, { radii: [1, -1] }, { radii: [1, 17000] }, { feather: 4 },
    { rotation: 370 }, { falloff: "script" }, { stops: [stops[0]] }, { pixels: "base64" },
    { center: [3] }, { edge_color: "red" }, { stops: Array(33).fill(stops[0]) },
  ]) assert(!ok({ ...dab, ...invalid }));
});

test("Read-only analysis accepts aligned probes and bounds work", () => {
  const request = { action: "analyze", file: "study.png", doc, region: [10, 0, 256, 300],
    samples: [[22, 34], [28, 17]], sample_radius: 4, points: { swatch: [40, 52] } };
  for (const visual of ["none", "heatmap", "edges", "both"]) {
    assert(schemas.reference.safeParse({ ...request, visual }).success);
  }
  for (const bad of [
    { samples: [[0, 4.1]] }, { samples: Array(129).fill([10, 1]) }, { sample_radius: 33 },
    { visual: "edit" }, { edge_tolerance: -1 }, { heat_max: 0 }, { edge_threshold: 256 },
    { steps: [ensure] }, { op_id: "write" }, { pixels: "data" },
  ]) assert(!schemas.reference.safeParse({ ...request, ...bad }).success);
});
