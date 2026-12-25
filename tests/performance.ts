/** Live parity check. Only creates new managed canvases and saves under tests/. */
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { Client } from "../examples/client.ts";
import type { Args } from "../src/bridge.ts";

const client = new Client();
const seed = randomUUID();
const digest = (buf: Buffer) => createHash("sha256").update(buf).digest("hex");
let doc = "";
const op = (tool: string, args: Args = {}, error?: string) =>
  client.tool(tool, { doc, ...args }, error);
const preview = async () => digest((await op("preview")).png);
const layer = "Scene/Paint";
const filter = { action: "filter", filter: "gaussian", layer, radius: 8 };
const newCanvas = async () => {
  const result = await client.tool("canvas", {
    action: "new", title: "Mask QA " + seed, width: 1193, height: 893,
  });
  doc = result.doc;
  const created = await op("layers", { action: "ensure", layer });
  await op("layers", { action: "activate", layer });
  return created.layer.id;
};

async function checkpoint(label: string) {
  const file = "tests/mask-" + seed + "-" + label + ".kra";
  const before = await preview();
  await op("checkpoint", { file });
  assert.equal(await preview(), before, "Incremental preview differs from forced refresh at " + label);
  await op("canvas", { action: "close" });
  doc = "";
  return { file, before };
}

async function exercise(scope: "auto" | "canvas") {
  const id = await newCanvas();
  const expected = scope === "auto" ? 1 : 0;
  const trace: string[] = [];
  const dot = (x: number, y: number, opts: Args = {}) =>
    op("fill", { layer, color: "#294DFF", strokes: [{ dot: [x, y], size: 24 }], ...opts });
  const initial = await dot(143, 158, { preview: {} });
  assert.equal(initial.projection_update, "incremental");
  const pristine = digest(initial.png);
  assert.equal(await preview(), pristine);
  const m = await op("effects", { ...filter, ...(scope === "auto" ? {} : { mask_scope: scope }), preview: {} });
  assert.equal(m.mask_scope, scope);
  if (scope === "auto") {
    const [x, y, width, height] = m.mask_region;
    assert(x <= 131 && y <= 146 && x + width > 155 && y + height > 170);
    assert(width < 400 && height < 400);
  }
  const first = digest(m.png);
  assert.notEqual(first, pristine);
  trace.push(first);
  const far = await dot(680, 435, { preview: {}, fast: false });
  assert.equal(far.expanded_masks, expected);
  const second = digest(far.png);
  const edge = await op("palette", { action: "sample", x: 693, y: 435 });
  assert(edge.alpha > 0 && edge.alpha < 1);
  await op("history", { action: "undo_batch", batch: far.op_id });
  assert.equal(await preview(), first);
  await op("history", { action: "redo_batch", batch: far.op_id });
  assert.equal(await preview(), second);
  trace.push(second);
  const snap = await checkpoint(scope);
  doc = (await client.tool("canvas", { action: "open", file: snap.file })).doc;
  assert.equal(await preview(), snap.before);
  const more = await dot(926, 700, { preview: {}, fast: true });
  assert.equal(more.expanded_masks, expected);
  assert.equal(more.deferred_filters, 1);
  trace.push(digest(more.png));
  const copy = await op("layers", { action: "trial", layer: id });
  const trial = await dot(1171, 868, { layer: copy.layer.id });
  assert.equal(trial.expanded_masks, expected, "Copies must have independent regions");
  trace.push(await preview());
  await op("history", { action: "revert", layer: copy.layer.id });
  assert.equal(await preview(), trace[2]);
  const wider = await op("effects", { ...filter, mask: m.node.id, radius: 86, preview: {} });
  assert.equal(wider.expanded_masks, expected);
  trace.push(digest(wider.png));
  await checkpoint(scope + "-done");
  return trace;
}

async function checkSelection() {
  await newCanvas();
  await op("selection", { action: "rect", region: [40, 40, 100, 110] });
  await op("effects", { ...filter, selection: true, mask_scope: "auto" }, "INVALID");
  const masked = await op("effects", { ...filter, selection: true });
  assert.equal(masked.mask_scope, "selection");
  await op("selection", { action: "clear" });
  const outside = await op("fill", {
    layer, color: "#41A606", strokes: [{ rect: [790, 686, 40, 36] }],
  });
  assert.equal(outside.expanded_masks, 0);
  assert.equal((await op("palette", { action: "sample", x: 832, y: 704 })).alpha, 0);
  const scoped = "Scene/New";
  await op("layers", { action: "ensure", layer: scoped });
  const m = await op("effects", { ...filter, layer: scoped });
  assert.deepEqual(m.mask_region, [0, 0, 0, 0]);
  const line = await op("paint", {
    layer: scoped, color: "#D22E40", brush: "b) Basic-1", size: 28,
    strokes: [{ line: [80, 330, 190, 330] }], batch_history: false,
  });
  assert.equal(line.expanded_masks, 1);
  assert(!line.reversible);
  const pixel = await op("palette", { action: "sample", x: 127, y: 345 });
  assert(pixel.alpha > 0 && pixel.alpha < 1);
  await checkpoint("selection");
}

try {
  await client.start();
  const state = await client.tool("studio_state", { action: "launch" });
  assert(!state.paused && !state.busy);
  const auto = await exercise("auto");
  const full = await exercise("canvas");
  assert.deepEqual(auto, full, "Automatic and full masks must give the same preview");
  await checkSelection();
  console.log("Mask QA passed", { comparisons: auto.length, seed });
} finally {
  client.close();
}
