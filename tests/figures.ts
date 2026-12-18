/** Generate comparison plates, an editable guide demonstration, and a before/after study.
 * Illustration guides only. All inputs are original coordinates, all rendering goes through MCP.
 */
import { Client } from "../examples/client.ts";
import { version } from "../src/version.ts";
import { join } from "node:path";
import { writeFileSync, mkdirSync } from "node:fs";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import type { Args } from "../src/bridge.ts";
const c = new Client();
const folder = "Atelier-v2/" + Date.now();
const hash = (data: Buffer) => createHash("sha256").update(data).digest("hex");
try {
  await c.start();
  const state = await c.tool("studio_state", { action: "launch" });
  assert.equal(state.atelier, version);
  assert(!state.busy && !state.paused);
  const dir = join(state.output, folder);
  mkdirSync(dir, { recursive: true });
  const { doc } = await c.tool("canvas", {
    action: "new",
    title: "Atelier 2 QA · figures",
    width: 1460,
    height: 920,
    background: "#FCF9F0",
  });
  const call = (tool: string, args: Args = {}) => c.tool(tool, { doc, ...args });
  const put = (file: string, png: Buffer) =>
    writeFileSync(join(dir, file + ".png"), png, { flag: "wx" });
  const before = hash((await call("preview")).png);
  const teen = await call("guides", { action: "sheet" });
  const family = await call("guides", { action: "sheet", ages: [0, 4, 9, 14, 18, 28, 52, 77] });
  assert.equal(teen.figures.length, 5);
  assert.equal(family.figures.length, 8);
  put("14-18", teen.png);
  put("ages", family.png);
  const stance = {
    age: 16,
    origin: [407, 73],
    height: 788,
    color: "#2C6378",
    tilt: -8,
    joints: {
      leftElbow: [246, 339],
      leftWrist: [206, 245],
      rightElbow: [548, 399],
      rightWrist: [667, 382],
    },
  };
  const aids = {
    figures: [stance],
    hands: [
      {
        wrist: [206, 245],
        axis: [205, 192],
        side: "left",
        pose: "grip",
        contact: [185, 30, 214, 549],
        diameter: 15,
      },
      { wrist: [667, 382], axis: [708, 353], side: "left", pose: "open" },
      {
        wrist: [1064, 733],
        axis: [1113, 413],
        side: "left",
        pose: "grip",
        diameter: 58,
        contact: [1030, 148, 1070, 839],
      },
    ],
    perspective: {
      vanishing: [
        [-600, 493],
        [2350, 493],
      ],
      horizon: 493,
      rays: 18,
    },
    strength: 0.89,
    forms: true,
    stroke_scale: 1.1,
  };
  const overlay = await call("guides", {
    ...aids,
    max_side: 1460,
    rulers: [{ start: [332, 232], end: [476, 212], label: "Shoulders" }],
  });
  put("gesture", overlay.png);
  assert.equal(hash((await call("preview")).png), before);
  const pose = await call("guides", { ...aids, action: "draw", layer: "Construction/Pose" });
  assert(pose.completed > 70 && pose.reversible);
  const strokes = await call("paint", {
    layer: pose.layer_id,
    color: "#C15541",
    size: 9,
    brush: "b) Basic-5 Size",
    fast: true,
    strokes: [
      {
        path: "M401 65 Q403 165 398 241 C392 329 422 409 411 490 Q380 626 328 843",
        pressure: [0.1, 0.87, 0.48, 0.75, 0.06],
      },
      { path: "M243 343 Q439 67 550 398", pressure: [0.06, 0.7, 0.05], opacity: 0.42 },
    ],
  });
  assert(strokes.completed === 2);
  const file = folder + "/drawing-guides.kra";
  await call("checkpoint", { file });
  await call("export", { file: folder + "/drawing-guides.png" });
  const snapshot = hash((await call("preview")).png);
  await c.tool("canvas", { action: "close", doc });
  const back = await c.tool("canvas", { action: "open", file });
  assert.equal(hash((await c.tool("preview", { doc: back.doc })).png), snapshot);
  await c.tool("canvas", { action: "close", doc: back.doc });
  console.log(
    JSON.stringify({
      dir,
      ageRange: teen.figures.map((f: any) => f.age),
      sameCanvas: true,
      drawCommands: pose.completed,
      hash: snapshot,
    }),
  );
} finally {
  c.close();
}
