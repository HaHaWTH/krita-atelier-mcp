import assert from "node:assert/strict";
import test from "node:test";
import { Client } from "../examples/client.ts";
import { version } from "../src/version.ts";
import { schemas } from "../src/schema.ts";

test("Gaussian mask scope stays typed and compatible with previous calls", () => {
  const args = { doc: "0000000000000000", action: "filter", filter: "gaussian", layer: "Ink" };
  assert.ok(schemas.effects.safeParse(args).success);
  for (const mask_scope of ["auto", "canvas"])
    assert.ok(schemas.effects.safeParse({ ...args, mask_scope }).success);
  for (const mask_scope of [true, "force", 2, { rect: [] }])
    assert.ok(!schemas.effects.safeParse({ ...args, mask_scope }).success);
});

test("Codex stdio initialize, tools/list, error handling", async () => {
  const c = new Client();
  try {
    const init = await c.start();
    assert.equal(init.serverInfo.name, "krita-atelier");
    assert.equal(init.serverInfo.version, version);
    const { tools } = await c.request("tools/list");
    assert.deepEqual(tools.map((t: any) => t.name).sort(), Object.keys(schemas).sort());
    assert.equal(tools.length, 17);
    assert.ok(tools.every((t: any) => t.inputSchema.type === "object"));
    assert.match(init.instructions, /undo together/i);
    assert.match(init.instructions, /independent edits separate/i);
    const description = (name: string) => tools.find((t: any) => t.name === name).description;
    assert.match(description("transaction"), /undo_batch.*whole transaction/i);
    assert.match(description("paint"), /separate call.*single stroke/i);
    assert.match(description("fill"), /independent undo/i);
    assert.match(description("history"), /entire.*all its strokes/i);
    const invalid = await c.request("tools/call", {
      name: "paint",
      arguments: { doc: "0000000000000000", layer: "x", strokes: [{ script: "pass" }] },
    });
    assert.equal(invalid.isError, true);
    const state = await c.request("tools/call", { name: "studio_state", arguments: {} });
    assert.equal(state.content[0].type, "text");
  } finally {
    c.close();
  }
});
test("bound document, strict input, and no arbitrary code, pixels or URLs", () => {
  const base = { doc: "0000000000000000", layer: "Lines", strokes: ["0 0 L10 20"] };
  assert.ok(schemas.paint.safeParse(base).success);
  for (const patch of [
    { doc: undefined },
    { size: 0 },
    { opacity: 18 },
    { strokes: [] },
    { strokes: Array(513).fill("1 2 3 4") },
    { strokes: [{ path: "1 2 10 25", width: [0, -1] }] },
    { script: "pass" },
    { pixels: "..." },
    { url: "https://example.com" },
  ])
    assert.ok(!schemas.paint.safeParse({ ...base, ...patch }).success);
  assert.ok(!schemas.canvas.safeParse({ action: "resize" }).success);
  assert.ok(!schemas.preview.safeParse({ doc: base.doc, region: [-1, 0, 20, 30] }).success);
});

test("v2 boundaries: typed masks, age plates, pressure, controls and local files", () => {
  const doc = "0000000000000000",
    layer = "Ink";
  const warp = { doc, layer, action: "patch", region: [1, 2, 300, 400], pins: [[100, 200, 95, 200]] };
  assert.ok(schemas.transform.safeParse(warp).success);
  assert.ok(!schemas.transform.safeParse({ ...warp, xml: "anything" }).success);
  assert.ok(!schemas.effects.safeParse({ doc, layer, action: "filter", filter: "code" }).success);
  assert.ok(!schemas.reference.safeParse({ doc, url: "http://example.org" }).success);
  assert.ok(schemas.guides.safeParse({ doc, action: "sheet", ages: [14, 15, 16, 17, 18] }).success);
  assert.ok(!schemas.guides.safeParse({ doc, action: "draw", figures: [{ age: -1 }] }).success);
  assert.ok(
    !schemas.paint.safeParse({ doc, layer, strokes: [{ path: "M4 3 L20 7", pressure: [0, 1.2, 0] }] })
      .success,
  );
  assert.ok(
    !schemas.paint.safeParse({ doc, layer, off_canvas: "ignore", strokes: ["M0 0 L3 3"] }).success,
  );
  assert.ok(schemas.paint.safeParse({ doc, layer, off_canvas: "skip", strokes: ["M0 0 L3 3"] }).success);
  assert.ok(
    schemas.paint.safeParse({
      doc,
      layer,
      fast: true,
      strokes: [{ path: "M4 3 L20 7", pressure: [0, 1, 0] }],
    }).success,
  );
  assert.ok(schemas.history.safeParse({ doc, action: "undo_batch", batch: "test1" }).success);
});
