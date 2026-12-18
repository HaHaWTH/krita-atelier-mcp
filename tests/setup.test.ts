import assert from "node:assert/strict";
import { test, type TestContext } from "node:test";
import fs from "node:fs";
import os from "node:os";
import { join, dirname } from "node:path";
import {
  settings,
  planSetup,
  localSettings,
  readReceipt,
  home,
  updateFlag,
  parseOptions,
} from "../src/setup.ts";

function fixture(t: TestContext) {
  const base = fs.mkdtempSync(join(os.tmpdir(), "atelier install-"));
  t.after(() => fs.rmSync(base, { recursive: true, force: true }));
  const put = (file: string, content: string) => {
    fs.mkdirSync(dirname(file), { recursive: true });
    fs.writeFileSync(file, content);
  };
  const app = join(base, "app");
  put(join(app, "bin", "krita.exe"), "");
  fs.cpSync(join(home, "plugin"), join(base, "plugin"), { recursive: true });
  const env = { APPDATA: join(base, "data"), LOCALAPPDATA: join(base, "config") };
  const cfg = settings({ krita: app }, false, base, env);
  const dest = join(cfg.resources, "pykrita", "krita_atelier");
  return { cfg, dest, put, base, env };
}

test("Install, upgrade and uninstall preserve unrelated settings, additions and artwork", (t) => {
  const { cfg, dest, put, base, env } = fixture(t);
  const old =
    "\uFEFF[general]\r\n# Keep this\r\n[python]\r\nenable_krita_atelier=false\r\nfoo=true\r\n[extra]\r\nx=y";
  put(cfg.ini, old);
  const plan = planSetup(cfg);
  assert.ok(plan.changes.length > 3);
  assert.ok(!fs.existsSync(dest));
  assert.ok(!fs.existsSync(localSettings(base)));
  plan.apply();
  assert.equal(fs.readFileSync(cfg.ini, "utf8"), old.replace("false", "true"));
  assert.equal(readReceipt(localSettings(base))?.managedOnly, true);
  assert.deepEqual(settings({}, false, base, env), cfg);
  assert.equal(planSetup(cfg).changes.length, 0);
  const next = settings({ "allow-existing": true, journal: "full" }, false, base, env);
  planSetup(next).apply();
  assert.equal(readReceipt(localSettings(base))?.managedOnly, false);
  const extra = join(dest, "extra.py");
  const study = join(cfg.output, "work.kra");
  put(extra, "# Other file");
  put(study, "keep");
  planSetup(next, true).apply();
  assert.equal(fs.readFileSync(cfg.ini, "utf8"), old);
  assert.equal(fs.readFileSync(study, "utf8"), "keep");
  assert.ok(fs.existsSync(extra));
  assert.ok(!fs.existsSync(join(dest, "bridge.py")));
  assert.ok(!fs.existsSync(localSettings(base)));
  assert.throws(() => planSetup(next, true), /no managed plugin/);
});

test("Refuse unmanaged plugins, changed files and profile switches", (t) => {
  const { cfg, dest, put, base, env } = fixture(t);
  const entry = join(dest, "__init__.py");
  put(entry, "# manual");
  assert.throws(() => planSetup(cfg), /unmanaged/);
  fs.unlinkSync(entry);
  planSetup(cfg).apply();
  assert.throws(() => settings({ resources: base }, false, base, env), /different profile/);
  put(entry, "# edited");
  for (const remove of [false, true]) assert.throws(() => planSetup(cfg, remove), /file changed/);
  assert.equal(fs.readFileSync(entry, "utf8"), "# edited");
});

test("Rollback on a concurrent configuration edit", (t) => {
  const { cfg, dest, put } = fixture(t);
  const plan = planSetup(cfg);
  put(cfg.ini, "[new]\nsetting=1\n");
  assert.throws(() => plan.apply(), /changed while/);
  assert.equal(fs.readFileSync(cfg.ini, "utf8"), "[new]\nsetting=1\n");
  assert.ok(!fs.existsSync(join(dest, "installation.json")));
  assert.ok(!fs.existsSync(join(dest, "studio.py")));
  assert.ok(!fs.existsSync(localSettings(cfg.home)));
});

test("Round-trip flags, comments, missing sections and duplicate keys", () => {
  for (const text of [
    "",
    "[x]\nfoo=1",
    "[python]",
    "[python]\nother=true\n",
    "[python]\nenable_krita_atelier=false",
  ]) {
    const { data, previous } = updateFlag(Buffer.from(text));
    assert.equal(updateFlag(data, previous).data.toString(), text);
  }
  assert.throws(() => updateFlag(Buffer.from("[python]\n[python]\n")), /Duplicate/);
  assert.throws(() => parseOptions(["--managed-only", "--allow-existing"]), /policy/);
});
