import fs from "node:fs";
import path from "node:path";
import { invoke, root } from "./bridge.ts";
import { version } from "./version.ts";
import { readReceipt, localSettings, moduleName, updateFlag } from "./setup.ts";
let failures = 0;
function check(ok: boolean, message: string) {
  console.log(ok ? "[ok]" : "[check]", message);
  if (!ok) failures++;
}
console.log("Krita Atelier", version);
check(process.platform === "win32", "Windows named pipes");
check(Number(process.versions.node.split(".")[0]) >= 24, "Node " + process.version);
for (const pkg of ["@modelcontextprotocol/server", "zod"]) {
  let ok = false;
  try {
    ok = fs.existsSync(new URL(import.meta.resolve(pkg)));
  } catch {}
  check(ok, pkg + " dependency" + (ok ? "" : " — run npm ci --ignore-scripts"));
}
try {
  const cfg = readReceipt(localSettings(root));
  check(!!cfg, cfg ? "Installation record" : "Run npm run setup");
  if (cfg) {
    check(fs.existsSync(cfg.exe), "Krita executable");
    const marker = path.join(cfg.resources, "pykrita", moduleName, "installation.json");
    const deployed = readReceipt(marker);
    check(
      !!deployed && deployed.home === root && deployed.version === version,
      "Plugin matches this checkout",
    );
    check(
      fs.existsSync(cfg.ini) &&
        updateFlag(fs.readFileSync(cfg.ini)).previous.line?.trim() === "enable_krita_atelier=true",
      "Plugin enabled in configuration",
    );
    check(
      fs.existsSync(cfg.output) && fs.existsSync(path.join(cfg.output, "references")),
      "Artwork and reference folders",
    );
    console.log(
      "Record mode:",
      cfg.journal,
      "· Documents:",
      cfg.managedOnly ? "Atelier only" : "active",
    );
    const state = await invoke("studio_state", {});
    check(
      state.ok,
      state.ok ? "Krita bridge connected" : "Open Krita with the plugin enabled, then retry.",
    );
    if (state.ok && !state.busy) {
      check(state.atelier === version, "Running plugin " + state.atelier + " · Krita " + state.krita);
      console.log("Available presets:", state.presets);
    }
  }
} catch (error) {
  check(false, (error as Error).message);
}
if (failures) process.exitCode = 1;
