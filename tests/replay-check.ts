/** Compare the saved study's progress images against its recorded batches and an active Krita preview. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { inflateSync } from "node:zlib";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import { Client } from "../examples/client.ts";
import { root } from "../src/bridge.ts";
import { publicPng } from "../src/replay-core.ts";

const dir = join(root, ".local");
const study = JSON.parse(readFileSync(join(dir, "study-report.json"), "utf8"));
const { output } = JSON.parse(readFileSync(join(dir, "installation.json"), "utf8"));
const page = readFileSync(join(output, study.file + "-replay.html"), "utf8");
const mark = "const {title,frames,reference}=";
const line = page.split("\n").find((s) => s.startsWith(mark));
assert(line && line.endsWith(";") && !page.includes("/*ATELIER_"));
type Frame = { label: string; strokes: number; data: string };
let data: { title: string; frames: Frame[] };
try {
  data = JSON.parse(line.slice(mark.length, -1));
} catch {
  throw Error("Invalid frame list");
}
const log = readFileSync(join(dir, "history", study.session + ".jsonl"), "utf8")
  .trim()
  .split("\n")
  .map((s) => JSON.parse(s));
const end = log.findLastIndex(
  (x) => x.tool === "checkpoint" && x.result.ok && x.args.file === study.file + ".kra",
);
assert(end >= 0);
const rows = log.slice(0, end).filter((x) => x.frame && x.args.doc === log[end].args.doc);
assert.equal(rows.length, study.layers);
assert.equal(data.frames.length, rows.length);
const hashes = new Set<string>();
let total = 0;
const hash = (src: Buffer) => createHash("sha256").update(src).digest("hex");
for (const [i, entry] of rows.entries()) {
  const f: Frame = data.frames[i];
  total += entry.result.completed;
  assert(f.label === entry.args.layer && f.strokes === total && entry.result.completed > 0);
  const buf: Buffer = Buffer.from(f.data, "base64");
  assert(
    buf.equals(publicPng(readFileSync(join(dir, "history", study.session, entry.frame)))) &&
      buf.readBigUInt64BE(0) === 0x89504e470d0a1a0an,
  );
  hashes.add(hash(buf));
  const w = buf.readUInt32BE(16),
    h = buf.readUInt32BE(20);
  assert(w === 1280 && h === 800 && buf[24] === 8 && [2, 6].includes(buf[25]) && buf[28] === 0);
  const parts: Buffer[] = [];
  for (let p = 8; p < buf.length;) {
    const n = buf.readUInt32BE(p);
    assert(p + n + 12 <= buf.length);
    if (buf.toString("ascii", p + 4, p + 8) === "IDAT") parts.push(buf.subarray(p + 8, p + 8 + n));
    p += n + 12;
  }
  assert.equal(inflateSync(Buffer.concat(parts)).length, h * (1 + w * (buf[25] === 6 ? 4 : 3)));
}
assert.equal(total, study.count);
assert.equal(hashes.size, rows.length);
const client = new Client();
try {
  await client.start();
  const state = await client.tool("studio_state");
  const doc = state.current?.doc;
  assert(doc && !state.current.modified, "Open the saved study in Krita");
  const original = await client.tool("preview", { doc, max_side: 1600 });
  assert.equal(hash(original.png), study.hash);
  const shot = await client.tool("preview", { doc, max_side: 1280 });
  assert(
    publicPng(shot.png).equals(Buffer.from(data.frames.at(-1)!.data, "base64")),
    "Final frame differs from the active study",
  );
  console.log(
    JSON.stringify({
      title: data.title,
      frames: hashes.size,
      actions: total,
      fullSize: original.pixels,
      frameSize: shot.pixels,
      identical: true,
    }),
  );
} finally {
  client.close();
}
