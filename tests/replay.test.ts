import fs from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { Script, runInNewContext } from "node:vm";
import { exportReplay, publicPng } from "../src/replay-core.ts";
import { home } from "../src/setup.ts";

const frame = "b".repeat(32) + ".png";
const session = "a".repeat(16);
const file = "Sketches/Study.kra";
const png = fs.readFileSync(join(home, "docs", "media", "beacon.png"));
function journal(t: TestContext) {
  const base = fs.mkdtempSync(join(tmpdir(), "atelier-replay-"));
  t.after(() => fs.rmSync(base, { recursive: true, force: true }));
  const output = join(base, "artwork");
  const history = join(base, ".local", "history");
  const log = join(history, session + ".jsonl");
  for (const d of [join(history, session), join(output, "Sketches"), join(output, "references")])
    fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(
    join(base, ".local", "installation.json"),
    JSON.stringify({
      home: base,
      output,
      resources: base,
      exe: base,
      ini: base,
      format: 1,
      files: {},
      previous: {},
    }),
  );
  fs.writeFileSync(join(history, session, frame), png);
  fs.writeFileSync(join(output, "references", "sample.png"), png);
  const row = {
    tool: "paint",
    args: { doc: "one", layer: "Ink </script>", brush: "INTERNAL_ONLY" },
    frame,
    result: { ok: true, completed: 4 },
  };
  const checkpoint = { tool: "checkpoint", args: { doc: "one", file }, result: { ok: true } };
  const rows = [
    { ...row, args: { ...row.args, doc: "other", layer: "OTHER_DOC" } },
    row,
    checkpoint,
    row,
  ];
  fs.writeFileSync(log, rows.map((x) => JSON.stringify(x)).join("\n"));
  return { base, log, output };
}

test("Replay selects one document up to a checkpoint and safely renders layer labels", (t) => {
  const { base } = journal(t);
  const page = exportReplay({ session, file, title: "$& </script>" }, base);
  const html = fs.readFileSync(page.file, "utf8");
  assert.equal(page.strokes, 4);
  assert.equal(page.frames, 1);
  assert.equal(html.match(/<\/script>/g)?.length, 1);
  assert.ok(
    !html.includes(base) &&
      !html.includes("INTERNAL_ONLY") &&
      !html.includes("OTHER_DOC") &&
      !html.includes(session),
  );
  const script = html.split("<script>")[1].split("</script>")[0];
  new Script(script);
  const elements: Record<string, any> = {};
  const element = (id: string) => (elements[id] ??= {});
  runInNewContext(
    script,
    {
      document: { getElementById: element, querySelector: element, addEventListener() {} },
      setTimeout,
      clearTimeout,
    },
    { timeout: 2000 },
  );
  assert.equal(elements.label.textContent, "Ink </script>");
  assert.equal(elements.h1.textContent, "$& </script>");
  assert.equal(elements.art.src, "data:image/png;base64," + png.toString("base64"));
  assert.throws(() => exportReplay({ session, file }, base), /EEXIST/);
});

test("Transaction frames count strokes, including a zero-stroke adjustment", (t) => {
  const { base, log } = journal(t);
  const rows = [3, 0].map((strokes) => ({
    tool: "transaction", args: { doc: "one" }, frame, result: { ok: true, completed: 7, strokes },
  }));
  const checkpoint = { tool: "checkpoint", args: { doc: "one", file }, result: { ok: true } };
  fs.writeFileSync(log, [...rows, checkpoint].map((x) => JSON.stringify(x)).join("\n"));
  const page = exportReplay({ session, file }, base);
  assert.equal(page.strokes, 3);
  assert.equal(page.frames, 2);
  assert.match(fs.readFileSync(page.file, "utf8"), /"label":"Transaction","strokes":3/);
});

test("Optional comparison explicitly embeds one reference and rejects escapes", (t) => {
  const { base } = journal(t);
  for (const args of [
    { file: "../other.kra" },
    { session: "bad" },
    { compare: "../sample.png" },
    { compare: "sample.jpg" },
    { compare: "file:sample.png" },
  ])
    assert.throws(() => exportReplay({ session, file, ...args }, base));
  const page = exportReplay({ session, file, compare: "sample.png" }, base);
  assert.equal(fs.readFileSync(page.file, "utf8").split(png.toString("base64")).length, 3);
});

test("Invalid frame paths and incomplete PNGs fail before output", (t) => {
  const { base, log } = journal(t);
  fs.writeFileSync(log, fs.readFileSync(log, "utf8").replaceAll(frame, "../invalid.png"));
  assert.throws(() => exportReplay({ session, file }, base), /Invalid frame/);
  assert.throws(() => publicPng(png.subarray(0, 64)), /PNG/);
  assert.ok(publicPng(Buffer.concat([png, Buffer.from("extra")])).equals(png));
});
