import { execFileSync } from "node:child_process";
import { parseOptions, settings, planSetup } from "./setup.ts";

const help = [
  "Usage: node src/install.ts [install|uninstall] [options]",
  "  --krita <file or folder>   Krita executable or portable directory",
  "  --resources <directory>    Krita resources containing pykrita",
  "  --config <file>            Krita configuration file",
  "  --output <directory>       Artwork folder (defaults to artwork in this checkout)",
  "  --journal frames|full      Explicit snapshots only, or a full local action log",
  "  --managed-only             Restrict document tools to Atelier canvases (default)",
  "  --allow-existing           Also work on manually opened documents",
  "  --dry-run                  Show changes without writing files",
].join("\n");
try {
  const { action, values } = parseOptions(process.argv.slice(2));
  if (values.help) console.log(help);
  else {
    if (process.platform !== "win32") throw Error("The plugin installer currently supports Windows.");
    const remove = action === "uninstall";
    const cfg = settings(values, remove);
    const plan = planSetup(cfg, remove);
    if (values["dry-run"]) {
      console.log(
        "Dry run · " + action,
        JSON.stringify({ settings: cfg, changes: plan.changes }, null, 2),
      );
    } else {
      const processes = execFileSync(
        "tasklist.exe",
        ["/FI", "IMAGENAME eq krita.exe", "/FO", "CSV", "/NH"],
        { windowsHide: true },
      );
      if (/krita\.exe/i.test(processes.toString()))
        throw Error("Close Krita before changing the plugin.");
      plan.apply();
      if (remove) console.log("Removed the managed plugin. Artwork and local records were kept.");
      else
        console.log(
          "Plugin ready. Start Krita and run npm run doctor.\nArtwork:",
          cfg.output,
          "\nPrint client settings with npm run config.",
        );
    }
  }
} catch (error) {
  console.error((error as Error).message);
  process.exitCode = 1;
}
