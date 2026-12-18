/**
 * Exercise v2 through the real stdio server. Only new QA documents and fresh file names.
 * Reopen the same KRA and check editable masks, content and previews, not just API replies.
 */
import { Client } from "../examples/client.ts";
import { version } from "../src/version.ts";
import { root, type Args } from "../src/bridge.ts";
import { createHash, randomUUID } from "node:crypto";
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
const c = new Client();
const run = "studio-" + Date.now(),
  file = "tests/" + run + ".kra";
const hash = (b: Buffer) => createHash("sha256").update(b).digest("hex");
let doc = "";
const op = (name: string, args: Args = {}, code?: string) => c.tool(name, { doc, ...args }, code);
const img = async (args: Args = {}) => (await op("preview", args)).png as Buffer;
const sample = async (x: number, y: number) => op("palette", { action: "sample", x, y });
const clearAt = async (x: number, y: number) => assert.equal((await sample(x, y)).alpha, 0);
const log: Record<string, unknown> = { run };
const note = (s: string, val: unknown = "ok") => {
  log[s] = val;
  console.log(s, JSON.stringify(val));
};
const layer = "Figure/ink",
  group = "Figure",
  dot = { dot: [100, 70] },
  origin = { layer, brush: "b) Basic-1", size: 22, color: "#F43E56" };
const tree = async () => (await op("layers")).layers as any[];
async function fresh() {
  const r = await c.tool("canvas", {
    action: "new",
    title: "Atelier 2 QA · " + run,
    width: 800,
    height: 520,
  });
  doc = r.doc;
}
const finish = () => c.tool("canvas", { action: "close", doc });
const layerOp = (action: string, layer: string, a: Args = {}, err?: string) =>
  op("layers", { action, layer, ...a }, err);
const saveProof = (name: string, png: Buffer) => writeFileSync(join(root, ".local", name + ".png"), png);
try {
  await c.start();
  const state = await c.tool("studio_state", { action: "launch" });
  assert.equal(state.atelier, version);
  assert(!state.busy && !state.paused);
  const { tools } = await c.request("tools/list");
  assert.equal(tools.length, 16);
  await fresh();
  const empty = hash(await img());
  await layerOp("ensure", layer);
  const batch = randomUUID();
  const q = await op("paint", {
    ...origin,
    op_id: batch,
    strokes: [
      dot,
      {
        path: "M170 155 C270 156 339 44 410 120 Q483 210 532 152",
        pressure: [0.05, 1, 0.03],
        brush: "b) Basic-5 Size",
      },
      {
        path: "M150 220 L560 220",
        pressure: [0.05, 1, 0.05],
        brush: "b) Basic-5 Size",
        size: 38,
        spacing: 6,
      },
    ],
    preview: {},
    fast: true,
  });
  assert(q.reversible && q.completed === 3 && q.segments > 85);
  assert.equal((await sample(100, 70)).color, "#f43e56");
  await clearAt(151, 207);
  assert((await sample(355, 207)).alpha > 0.5);
  const first = hash(q.png);
  assert.equal(hash(await img()), first);
  await op("history", { action: "undo_batch", batch: "wrong" }, "STALE");
  await op("history", { action: "undo_batch", batch });
  assert.equal(hash(await img()), empty);
  await op("history", { action: "redo_batch", batch });
  assert.equal(hash(await img()), first);
  assert.equal((await op("history", { action: "batches" })).undo[0].batch, batch);
  const z = await op("paint", {
    ...origin,
    strokes: [{ dot: [105, 70], color: "#22CACA" }],
    batch_history: false,
  });
  assert(!z.reversible);
  await op("history", { action: "undo_batch", batch }, "HISTORY_CONFLICT");
  await op("history", { action: "undo" });
  assert.equal(hash(await img()), first);
  note("pressure and guarded history", { segments: q.segments });
  const sign = await img({ mirror: true });
  assert.notEqual(hash(sign), first);
  assert.equal((await c.tool("canvas", { doc, action: "mirror", mirror: true })).mirror, true);
  assert.equal(hash(await img()), first);
  assert.equal((await c.tool("canvas", { doc, action: "mirror", mirror: false })).mirror, false);
  const ref = "tests/" + run + ".png";
  await op("export", { file: "references/" + ref });
  const points = {
    crown: [100, 80],
    chin: [100, 160],
    floor: [100, 600],
    leftTemple: [68, 120],
    rightTemple: [132, 120],
    leftShoulder: [52, 190],
    rightShoulder: [148, 190],
    leftSleeve: [25, 190],
    rightSleeve: [175, 190],
  };
  const landmarks = { ...points, rightShoulder: [164, 190] };
  const measure = await op("reference", { action: "measure", points, landmarks });
  assert.equal(measure.metrics.heads, 6.5);
  assert.equal(measure.metrics.shoulderInHeads, 1.5);
  assert.equal(measure.difference.shoulderInHeads, -0.25);
  const calibrated = await op("guides", {
    action: "measure",
    figures: [{ age: 15, calibrate: landmarks }],
  });
  assert.equal(calibrated.figures[0].style.heads, 6.5);
  assert.equal(calibrated.figures[0].style.shoulders, 1.75);
  assert.equal(
    (await op("guides", { action: "presets" })).presets.filter((p: any) => p.age >= 14 && p.age <= 18)
      .length,
    5,
  );
  const pair = await op("reference", { action: "pair", file: ref, points, landmarks, max_side: 1100 });
  assert(pair.pixels[0] <= 1100 && pair.panels.length === 2);
  const aligned = await op("reference", {
    action: "overlay",
    file: ref,
    anchors: [
      [30, 0],
      [50, 0],
    ],
    target: [
      [30, 0],
      [50, 0],
    ],
    opacity: 1,
  });
  assert.equal(aligned.alignment.scale, 1);
  assert.equal(hash(await img()), first);
  await op("reference", { file: "../tests/not-here.png" }, "PATH");
  const g = await op("guides", {
    figures: [
      { age: 14, origin: [120, 25], height: 461 },
      { age: 18, origin: [310, 25], height: 461 },
    ],
    hands: [
      {
        side: "right",
        pose: "grip",
        wrist: [600, 422],
        axis: [635, 296],
        contact: [643, 154, 650, 507],
      },
    ],
    perspective: {
      vanishing: [
        [-160, 220],
        [931, 220],
      ],
      horizon: 220,
      rays: 16,
    },
    mirror: true,
  });
  assert(
    g.figures[0].metrics.heads < g.figures[1].metrics.heads && g.hands[0].contactDistance.thumbTip > 0,
  );
  assert.equal(hash(await img()), first);
  const guide = await op("guides", {
    action: "draw",
    layer: "Study/pose",
    figures: [{ age: 16, origin: [425, 32], height: 440 }],
  });
  assert(guide.layer_id && guide.reversible);
  assert.notEqual(hash(await img()), first);
  await op("guides", { action: "draw", layer: "Study/pose", figures: [{ age: 14 }] }, "EXISTS");
  await layerOp("set", "Study", { visible: false });
  assert.equal(hash(await img()), first);
  note("mirroring, references and guides");
  const outer = async () =>
    Promise.all(
      [
        [0, 0, 40, 520],
        [150, 0, 650, 520],
        [40, 0, 110, 20],
        [40, 130, 110, 390],
      ].map(async (region) => hash(await img({ region }))),
    );
  const edges = await outer();
  const patch = await op("transform", {
    action: "patch",
    layer,
    region: [40, 20, 110, 110],
    pins: [[100, 70, 120, 80]],
  });
  assert.equal(patch.mode, "mesh");
  assert.deepEqual(await outer(), edges);
  assert((await sample(120, 80)).alpha > 0.8);
  await clearAt(100, 70);
  await op("history", { action: "revert", layer: patch.trial });
  assert.equal(hash(await img()), first);
  note("bounded mesh + four exact outside crops + restore");
  const tr = await op("transform", {
    action: "affine",
    layer: group,
    pivot: [50, 70],
    move: [100, 30],
    degrees: 90,
    scale: [1.4, 0.9],
    preview: {},
  });
  const mask = tr.node.id;
  const tm = await op("transform", { action: "inspect", layer: mask });
  note("affine matrix", tm.matrix);
  await clearAt(100, 70);
  assert((await sample(150, 170)).alpha > 0.9);
  const warp = {
    layer: group,
    mask,
    action: "warp",
    pins: [[100, 70, 131, 74]],
    region: [28, 4, 220, 144],
    grid: 4,
  };
  await op(
    "transform",
    {
      ...warp,
      pins: [
        [100, 70, 131, 74],
        [100, 70, 190, 93],
      ],
    },
    "INVALID",
  );
  const wr = await op("transform", { ...warp, preview: {} });
  assert.equal(wr.anchors, 16);
  await clearAt(100, 70);
  assert((await sample(131, 74)).alpha > 0.8);
  saveProof("warp", wr.png);
  await layerOp("set", mask, { visible: false });
  assert.equal(hash(await img()), first);
  await layerOp("set", mask, { visible: true });
  assert.equal(hash(await img()), hash(wr.png));
  note("reversible group transform + local warp");
  const h = await op("effects", { action: "filter", layer, filter: "gaussian", radius: 4 });
  await op("effects", { action: "filter", layer, mask: h.node.id, filter: "gaussian", radius: 6 });
  const painted = await op("paint", { ...origin, strokes: [{ dot: [597, 436] }], fast: true });
  assert.equal(painted.deferred_filters, 1);
  const border = await sample(610, 436);
  assert(border.alpha > 0 && border.alpha < 1);
  const gradient = {
    action: "gradient",
    name: "Wash",
    layer: "/",
    from: [0, 50],
    to: [799, 50],
    stops: [
      { at: 0, color: "#FF0000" },
      { at: 1, color: "#0000FF" },
    ],
  };
  const wash = await op("effects", gradient);
  assert.equal((await sample(0, 50)).color, "#ff0000");
  await op("effects", { ...gradient, layer: wash.node.id, shape: "linear", to: [399, 50] });
  assert.equal((await sample(550, 50)).color, "#0000ff");
  await op("effects", { action: "filter", layer: "Wash", filter: "hsl", saturation: -100 });
  const gray = (await sample(500, 250)).color;
  assert(gray.slice(1, 3) === gray.slice(3, 5) && gray.slice(3, 5) === gray.slice(5, 7));
  await op("selection", { action: "rect", region: [0, 0, 275, 520] });
  await layerOp("mask", "Wash", { source: "selection", name: "edge" });
  await op("selection", { action: "clear" });
  await clearAt(740, 473);
  await layerOp("move", "Wash", { index: 0 });
  assert.equal((await tree())[0].id, wash.node.id);
  assert.equal((await tree())[0].children?.length, 2);
  await clearAt(740, 473);
  const grouped = hash(await img());
  await layerOp("ensure", "Stack", { group: true });
  await layerOp("move", "Figure", { parent: "Stack" });
  assert.equal(hash(await img()), grouped);
  await layerOp("move", "Stack/Figure", { parent: "/", above: "Paper" });
  assert.equal(hash(await img()), grouped);
  note("gradient + Gaussian + color + transparency");
  await layerOp("ensure", "Other/Base");
  const line = await layerOp("ensure", "Top");
  await layerOp("move", "Top", { parent: "Other", above: "Other/Base" });
  await layerOp("move", "Other", { parent: "Other" }, "CYCLE");
  await op("fill", { layer: "Other/Base", color: "#ff7d13", strokes: [{ rect: [610, 120, 70, 140] }] });
  await op("fill", { layer: line.layer.id, color: "#32a6ff", strokes: [{ rect: [650, 180, 80, 140] }] });
  await layerOp("clip", line.layer.id);
  await clearAt(709, 211);
  await layerOp("release", line.layer.id);
  assert.equal((await sample(709, 211)).color, "#32a6ff");
  const unmerged = hash(await img());
  await layerOp("merge_down", line.layer.id, { name: "Merged" });
  assert.equal(hash(await img()), unmerged);
  const trial = await layerOp("trial", "Other");
  await op("history", { action: "revert", layer: trial.layer.id });
  assert.equal(hash(await img()), unmerged);
  note("layer order + parent + clip + merge + group trial");
  const snap = await img();
  saveProof("studio", snap);
  await op("checkpoint", { file });
  await finish();
  doc = (await c.tool("canvas", { action: "open", file })).doc;
  const reopened = await img();
  saveProof("reopened", reopened);
  assert.equal(hash(reopened), hash(snap));
  const maskInfo = await op("transform", { action: "inspect", layer: mask });
  assert(maskInfo.parameters.includes("warp_transform"));
  await op("effects", { action: "filter", layer, mask: h.node.id, filter: "gaussian", radius: 11 });
  await op("transform", { action: "affine", layer: group, mask, move: [221, 101] });
  assert.notEqual(hash(await img()), hash(snap));
  await op("checkpoint", { file: "tests/" + run + "-edited.kra" });
  await finish();
  note("KRA hash + live mask re-edit", hash(snap));
  await fresh();
  await layerOp("ensure", "bench/ink");
  const blur = await op("effects", { action: "filter", layer: "bench", filter: "gaussian", radius: 9 });
  const rays = Array.from({ length: 70 }, (_, i) => ({
    line: [40 + i * 10, 45, 40 + i * 10, 445],
    pressure: [0.05, 0.87],
  }));
  const bench: number[] = [];
  const samples: string[] = [];
  for (const fast of [false, true, true, false]) {
    const a = await op("paint", {
      layer: "bench/ink",
      strokes: rays,
      size: 10,
      color: "#785372",
      brush: "b) Basic-5 Size",
      fast,
      preview: {},
    });
    assert.equal(a.deferred_filters, fast ? 1 : 0);
    assert(a.reversible);
    bench.push(a.elapsed_ms);
    samples.push(hash(a.png));
    saveProof("benchmark-" + bench.length, a.png);
    assert.equal(hash(a.png), hash(await img()), "Batch preview changed after completion");
    await op("history", { action: "undo_batch", batch: a.op_id });
    await clearAt(43, 410);
  }
  assert.equal(new Set(samples).size, 1);
  note("benchmark", { normal: [bench[0], bench[3]], fast: bench.slice(1, 3), samePNG: true });
  const work = op("paint", { layer: "bench/ink", strokes: rays, size: 7, delay_ms: 20 }, "STOPPED");
  await new Promise((resolve) => setTimeout(resolve, 230));
  const status = await c.tool("studio_state", { action: "stop" });
  assert(status.busy);
  const stopped = await work;
  assert(stopped.reversible && stopped.completed > 0 && stopped.completed < 70);
  await op("history", { action: "undo_batch", batch: stopped.op_id });
  await clearAt(40, 420);
  await layerOp("set", blur.node.id, { visible: false });
  await op("checkpoint", { file: "tests/" + run + "-bench.kra" });
  await finish();
  note("cancelled partial batch restored");
  writeFileSync(join(root, ".local/studio-report.json"), JSON.stringify(log, null, 2));
} finally {
  c.close();
}
