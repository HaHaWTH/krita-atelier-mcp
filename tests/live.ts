import assert from "node:assert/strict";
import { randomUUID, createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { Client } from "../examples/client.ts";
import { root, type Args } from "../src/bridge.ts";

const c = new Client();
const run = "tests/qa-" + Date.now(),
  file = run + ".kra";
const hash = (b: Buffer) => createHash("sha256").update(b).digest("hex");
const notes: Args = { run };
const note = (stage: string, value: unknown) => {
  notes[stage] = value;
  console.log(stage, JSON.stringify(value));
};
let doc: string;
const op = (name: string, args: Args = {}, code?: string) => c.tool(name, { doc, ...args }, code);
const sample = (x: number, y: number) => op("palette", { action: "sample", x, y });
const image = async (args: Args = {}) => {
  const r = await op("preview", args);
  assert.equal(r.png.subarray(1, 4).toString(), "PNG");
  assert.equal(r.png.readUInt32BE(16), r.pixels[0]);
  assert.equal(r.png.readUInt32BE(20), r.pixels[1]);
  assert.equal(r.png.subarray(-8, -4).toString(), "IEND");
  return r.png as Buffer;
};
try {
  await c.start();
  const state = await c.tool("studio_state", { action: "launch" });
  assert(!state.paused && !state.busy);
  const presets = await c.tool("brushes", { query: "Basic-5" });
  assert(presets.presets.includes("b) Basic-5 Size"));
  note("runtime", { version: state.krita, presets: state.presets });
  const first = await c.tool("canvas", { action: "new", width: 800, height: 480, title: "Atelier QA" });
  doc = first.doc;
  assert.equal((await sample(2, 2)).alpha, 0);
  const bg = first.active_layer;
  await op("fill", {
    layer: bg,
    strokes: [{ rect: [0, 0, 800, 480], color: "#f3dcbd" }],
    if_revision: first.revision,
  });
  assert.equal((await sample(2, 2)).color, "#f3dcbd");
  await op("palette", { action: "set", colors: { ink: "#38223f", glass: "#247699" } });
  const group = "Painting/Brush test";
  const layer = (await op("layers", { layer: group, action: "ensure" })).layer.id;
  await op("layers", { layer, action: "set", locked: true });
  await op("paint", { layer, strokes: ["20 140 380 220"] }, "LOCKED");
  await op("layers", {
    layer,
    action: "set",
    locked: false,
    opacity: 0.75,
    blend: "multiply",
    alpha_lock: true,
  });
  await op("layers", { layer, action: "set", opacity: 1, blend: "normal", alpha_lock: false });
  await op("layers", { layer: bg, action: "set", locked: true });
  await op("selection", { action: "rect", region: [16, 20, 240, 110] });
  await op("fill", { layer, color: "@glass", strokes: [{ rect: [0, 0, 800, 480] }] });
  assert.equal((await sample(40, 40)).color, "#247699");
  assert.equal((await sample(300, 40)).color, "#f3dcbd");
  await op("history", { action: "undo" });
  assert.equal((await sample(40, 40)).color, "#f3dcbd");
  await op("history", { action: "redo" });
  assert.equal((await sample(40, 40)).color, "#247699");
  await op("selection", { action: "grow", radius: 3 });
  await op("selection", { action: "shrink", radius: 2 });
  await op("selection", { action: "feather", radius: 4 });
  await op("selection", { action: "invert" });
  await op("selection", { action: "clear" });
  await op("history", { action: "undo" });
  assert.ok((await op("selection")).selection);
  await op("history", { action: "redo" });
  assert.equal((await op("selection")).selection, null);
  assert.equal((await sample(40, 40)).color, "#247699");
  note("selection_and_history", "ok");
  const brush = (await op("brushes", { action: "get" })).brush;
  const op_id = randomUUID();
  const drawing = {
    layer: group,
    op_id,
    color: "@ink",
    size: 18,
    brush: "b) Basic-5 Size",
    strokes: [
      "M 24 160 Q 204 95 382 154 C 496 170 547 41 770 60",
      { line: [36, 236, 745, 236], pressure: [0.02, 1] },
      {
        path: "M 38 333 C 234 79 530 531 756 300",
        width: [0, 0.45, 1.1, 0.35, 0],
        color: "#fa6460",
        opacity: 0.8,
      },
      { dot: [45, 406], size: 60 },
      { ellipse: [110, 373, 100, 66], fill: true, color: "#ee6b71" },
      { path: "270 380 370 380 350 436 295 427 Z", fill: true, color: "@glass" },
      { dot: [45, 406], size: 15, erase: true },
    ],
    record_frame: true,
    preview: { region: [0, 260, 800, 200] },
  };
  const strokes = await op("paint", drawing);
  assert.equal(strokes.completed, 7);
  assert.equal(strokes.png.readUInt32BE(20), 200);
  assert.equal((await sample(45, 406)).color, "#f3dcbd");
  const restored = (await op("brushes", { action: "get" })).brush;
  assert.equal(restored.brush, brush.brush);
  assert.equal(restored.color, brush.color);
  assert.equal(restored.pressure, brush.pressure);
  const signature = hash(await image());
  assert.equal((await op("paint", drawing)).replayed_receipt, true);
  assert.equal(hash(await image()), signature);
  assert.equal(
    (await c.tool("studio_state", { action: "receipt", lookup: op_id })).receipt.completed,
    7,
  );
  await op("paint", { ...drawing, opacity: 0.4 }, "DUPLICATE");
  await op("paint", { layer, strokes: ["10 10 120 120", "MAZ"] }, "INVALID");
  await op("paint", { layer, if_revision: 0, strokes: ["10 10 14 14"] }, "STALE");
  await op("paint", { layer, doc: "0000000000000000", strokes: ["14 12 33 120"] }, "WRONG_DOCUMENT");
  await op("export", { file: "../forbidden.png" }, "PATH");
  await op("export", { file: "CON.png" }, "PATH");
  const outside = {
    layer,
    strokes: [
      { dot: [-100, -100] },
      { rect: [-5, 3, 41, 31], fill: true },
      { line: [900, 20, 999, 42] },
      { path: "M912 82 Q881 44 993 31", pressure: [1, 0.4] },
    ],
    size: 8,
    color: "#112233",
  };
  await op("paint", outside, "INVALID");
  assert.equal(hash(await image()), signature);
  const clipped = await op("paint", { ...outside, off_canvas: "skip" });
  assert.deepEqual(clipped.skipped, [0, 2, 3]);
  assert.equal(clipped.completed, 1);
  assert.equal(clipped.requested, 4);
  assert.equal((await sample(3, 7)).color, "#112233");
  await op("history", { action: "undo_batch", batch: clipped.op_id });
  const skipped = await op("paint", { layer, off_canvas: "skip", strokes: [{ dot: [-400, -400] }] });
  assert.equal(skipped.completed, 0);
  assert.deepEqual(skipped.skipped, [0]);
  assert.equal(hash(await image()), signature);
  const trial = await op("layers", { action: "trial", layer });
  await op("fill", { layer: trial.layer.id, strokes: [{ rect: [0, 0, 800, 480] }], color: "#ee0077" });
  assert.equal((await sample(500, 400)).color, "#ee0077");
  await op("history", { action: "revert", layer: trial.layer.id });
  assert.equal(hash(await image()), signature);
  note("protected_trial_and_retry", "ok");
  const before = Date.now();
  const rays = Array.from({ length: 100 }, (_, i) => ({
    line: [400 + i * 3, 387, 408 + i * 3, 420],
    pressure: [1, 0.15],
  }));
  const r = await op("paint", {
    layer,
    size: 2,
    brush: "b) Basic-5 Size",
    strokes: rays,
    preview: { scale: 2, max_side: 1800 },
  });
  note("batch", {
    completed: r.completed,
    msIncludingPreview: Date.now() - before,
    pngBytes: r.png.length,
  });
  assert.equal(r.completed, 100);
  const solo = await image({ layer: group, region: [10, 20, 300, 200], scale: 3 });
  assert.equal(solo.readUInt32BE(16), 900);
  const pauseTrial = (await op("layers", { action: "trial", layer, name: "pause" })).layer.id;
  const work = op("paint", { layer: pauseTrial, size: 3, strokes: rays, delay_ms: 23 }, "STOPPED");
  await delay(175);
  const paused = await c.tool("studio_state", { action: "pause" });
  await delay(80);
  const status = await c.tool("studio_state", {});
  assert.equal(status.completed, paused.completed);
  await c.tool("studio_state", { action: "stop" });
  const stopped = await work;
  await c.tool("studio_state", { action: "resume" });
  assert(stopped.completed > 0 && stopped.completed < 100);
  note("stopped_at", stopped.completed);
  await op("history", { action: "revert", layer: pauseTrial });
  const final = hash(await image());
  const kra = await op("checkpoint", { file });
  await op("checkpoint", { file }, "EXISTS");
  const png = await op("export", { file: run + ".png" });
  await op("canvas", { action: "close" });
  const reopened = await c.tool("canvas", { action: "open", file });
  assert.notEqual(doc, reopened.doc);
  doc = reopened.doc;
  assert.equal(hash(await image()), final);
  assert.equal((await op("palette", { action: "get" })).colors.glass, "#247699");
  assert.equal(hash(await image({ layer, region: [10, 20, 300, 200], scale: 3 })), hash(solo));
  await op("canvas", { action: "close" });
  note("roundtrip", { kraBytes: kra.bytes, pngBytes: png.bytes, hash: final });
  writeFileSync(join(root, ".local/last-live.json"), JSON.stringify(notes, null, 2));
} finally {
  c.close();
}
