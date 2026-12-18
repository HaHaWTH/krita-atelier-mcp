/** Inspect the Git index, including staged changes. Never scan private working data. */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import path from "node:path";
import { home } from "../src/setup.ts";
import { publicPng } from "../src/replay-core.ts";

const git = (...args: string[]) => execFileSync("git", args, { cwd: home, maxBuffer: 8 * 1024 * 1024 });
const failures: string[] = [];
const check = (ok: boolean, issue: string) => {
  if (!ok) failures.push(issue);
};
const entries = git("ls-files", "--stage", "-z").toString().split("\0").filter(Boolean);
const names = new Set<string>();
const files = new Map<string, string>();
const pictures = new Set(["docs/media/beacon.png", "docs/media/gesture.png"]);
const prohibited = [
  ["absolute machine path", /(?:^|[^a-z\d])(?:[a-z]:[\\/]|\/(?:Users|home|mnt|Volumes)\/[^/\s]+)/im],
  [
    "secret or private key",
    /(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_\w{30,}|sk-[A-Za-z0-9_-]{24,}|AKIA[0-9A-Z]{16})/,
  ],
  ["embedded account address", /\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b/],
  ["URL with credentials", /https?:\/\/[^\s\/]+:[^\s\/]+@/i],
] as const;
const nonEnglish = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u;

for (const record of entries) {
  const [meta, name] = record.split("\t");
  const [mode, object, stage] = meta.split(" ");
  if (stage !== "0" || !["100644", "100755"].includes(mode) || !/^[a-zA-Z0-9._\/-]+$/.test(name)) {
    failures.push("Unsupported Git entry or unresolved merge");
    continue;
  }
  names.add(name);
  if (
    /(?:^|\/)(?:\.local|\.env[^/]*|node_modules|artwork|dist|__pycache__|bridge\.json|installation\.json|kritarc)(?:\/|$)/i.test(
      name,
    )
  ) {
    failures.push("Private or generated file in the index");
    continue;
  }
  const data = git("cat-file", "blob", object);
  if (pictures.has(name)) {
    check(publicPng(data).equals(data), name + " contains extra metadata");
    continue;
  }
  if (
    !/^(?:LICENSE|\.gitignore|\.gitattributes|\.npmignore|.*\.(?:ts|mjs|json|md|yml|py|desktop|cmd|html))$/.test(
      name,
    ) ||
    data.includes(0) ||
    data.length > 1024 * 1024
  ) {
    failures.push("Unexpected file type or size in index");
    continue;
  }
  const text = new TextDecoder("utf-8", { fatal: true }).decode(data);
  files.set(name, text);
  if (name === "LICENSE") {
    check(
      createHash("sha256").update(data).digest("hex") ===
        "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
      "Expected the complete GPLv3 text",
    );
    continue;
  }
  for (const [label, pattern] of prohibited) check(!pattern.test(text), name + " contains " + label);
  if (name !== "README.md" && name !== "README.zh-CN.md")
    check(!nonEnglish.test(text), name + " contains non-English source text");
  if (name.startsWith("skills/")) {
    check(
      !/https?:\/\/|file:\/|\\\\|(?:^|\s)(?:~?\/|\.\.?\/)|\b(?:APPDATA|LOCALAPPDATA|USERPROFILE)\b/im.test(
        text,
      ),
      name + " references a location",
    );
  }
}
const skill = "skills/krita-atelier/SKILL.md";
for (const name of [
  "README.md",
  "README.zh-CN.md",
  "LICENSE",
  "NOTICE.md",
  skill,
  "setup.cmd",
  "src/server.ts",
  "src/setup.ts",
  "src/replay.html",
  "plugin/krita_atelier.desktop",
  "plugin/krita_atelier/__init__.py",
  "examples/beacon.ts",
  ...pictures,
])
  check(names.has(name), "Missing " + name);
for (const [name, text] of files) {
  if (!name.endsWith(".md")) continue;
  for (const [, target] of text.matchAll(/\]\(([^)\s]+)\)/g)) {
    if (!target.startsWith("#") && !target.startsWith("https://"))
      check(
        names.has(path.posix.normalize(path.posix.join(path.posix.dirname(name), target.split("#")[0]))),
        name + " contains a broken link to " + target,
      );
  }
}
check(
  /^---\nname: krita-atelier\ndescription: .+\n---\n/.test(files.get(skill) ?? ""),
  "Invalid skill front matter",
);
const pkg = JSON.parse(files.get("package.json") ?? "{}");
const lock = JSON.parse(files.get("package-lock.json") ?? "{}").packages?.[""];
check(pkg.license === "GPL-3.0-only" && lock?.license === pkg.license, "License mismatch");
check(
  lock?.version === pkg.version && lock?.name === pkg.name && /^\d+\.\d+\.\d+$/.test(pkg.version),
  "Package version mismatch",
);
check(
  files.get("plugin/krita_atelier/version.py")?.includes('VERSION = "' + pkg.version + '"') === true,
  "Plugin version mismatch",
);
if (failures.length) {
  console.error(failures.join("\n"));
  process.exitCode = 1;
} else
  console.log(
    "Release checks passed for " + names.size + " indexed files, including " + pictures.size + " PNGs.",
  );
