/** Archive only a reviewed commit. Both ZIP files are reproducible with git archive. */
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { home } from "../src/setup.ts";
import { version } from "../src/version.ts";
const git = (...args: string[]) => execFileSync("git", args, { cwd: home });
if (git("status", "--porcelain").length) throw Error("Commit the reviewed changes before bundling.");
const dist = join(home, "dist");
mkdirSync(dist, { recursive: true });
const name = "krita-atelier-mcp-" + version;
const zip = name + ".zip";
const skill = "krita-atelier-skill-" + version + ".zip";
git("archive", "--format=zip", "--prefix=" + name + "/", "--output=" + join(dist, zip), "HEAD");
const stamp = git("show", "-s", "--format=%cI", "HEAD").toString().trim();
git(
  "archive",
  "--format=zip",
  "--prefix=krita-atelier/",
  "--add-file=LICENSE",
  "--mtime=" + stamp,
  "--output=" + join(dist, skill),
  "HEAD:skills/krita-atelier",
);
console.log("Source and skill packages:", zip, skill);
