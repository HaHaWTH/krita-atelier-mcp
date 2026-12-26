/** Setup is separate from the MCP transport. Installation is always an explicit command. */
import fs from "node:fs";
import path from "node:path";
import { randomUUID, createHash } from "node:crypto";
import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { version } from "./version.ts";

export const home = path.resolve(fileURLToPath(new URL("../", import.meta.url)));
export const moduleName = "krita_atelier";
const flag = "enable_" + moduleName;
const desktop = moduleName + ".desktop";
export const localSettings = (base = home) => path.join(base, ".local", "installation.json");

type Journal = "frames" | "full";
type PriorFlag = { section: boolean; line: string | null; unterminatedHeader?: boolean };
export type Settings = {
  home: string;
  exe: string;
  resources: string;
  ini: string;
  output: string;
  journal: Journal;
  managedOnly: boolean;
};
type Receipt = Settings & {
  version: string;
  format: 1;
  files: Record<string, string>;
  previous: PriorFlag;
};
type Options = {
  krita?: string;
  resources?: string;
  config?: string;
  output?: string;
  journal?: string;
  "managed-only"?: boolean;
  "allow-existing"?: boolean;
};

export function parseOptions(argv: string[]) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    options: {
      krita: { type: "string" },
      resources: { type: "string" },
      config: { type: "string" },
      output: { type: "string" },
      journal: { type: "string" },
      "managed-only": { type: "boolean" },
      "allow-existing": { type: "boolean" },
      "dry-run": { type: "boolean" },
      help: { type: "boolean", short: "h" },
    },
  });
  const [action = "install"] = positionals;
  if (positionals.length > 1 || (action !== "install" && action !== "uninstall"))
    throw Error("Choose install or uninstall.");
  if (values["managed-only"] && values["allow-existing"]) throw Error("Choose one document policy.");
  return { action, values };
}
function file(p: string) {
  return fs.statSync(p, { throwIfNoEntry: false })?.isFile() === true;
}
function folder(p: string | undefined, leaf: string) {
  return p ? path.join(p, leaf) : undefined;
}
function findExe(options: Options, env: NodeJS.ProcessEnv, saved?: Receipt) {
  const explicit = options.krita || env.KRITA_EXE;
  const app = "bin/krita.exe";
  const candidates = explicit
    ? [explicit]
    : [
        saved?.exe,
        ...[
          env.ProgramW6432,
          env.ProgramFiles,
          env["ProgramFiles(x86)"],
          folder(env.LOCALAPPDATA, "Programs"),
        ].flatMap((d) => ["Krita", "Krita (x64)"].map((k) => folder(d, path.join(k, app)))),
        ...(env.PATH || "")
          .split(path.delimiter)
          .filter(Boolean)
          .map((d) => path.join(d.replace(/^"|"$/g, ""), "krita.exe")),
      ];
  for (const x of candidates) {
    if (!x) continue;
    const p = path.resolve(x);
    if (file(p) && path.basename(p).toLowerCase() === "krita.exe") return p;
    for (const leaf of [app, "krita.exe"]) if (file(path.join(p, leaf))) return path.join(p, leaf);
  }
  throw Error(
    "Krita was not found. Pass --krita with the executable or portable folder, or set KRITA_EXE.",
  );
}
export function readReceipt(fileName: string): Receipt | undefined {
  if (!fs.existsSync(fileName)) return;
  const r = JSON.parse(fs.readFileSync(fileName, "utf8"));
  if (
    r?.format !== 1 ||
    !r.files ||
    !r.previous ||
    !["home", "resources", "ini", "exe", "output"].every(
      (n) => typeof r[n] === "string" && path.isAbsolute(r[n]),
    )
  )
    throw Error(
      "Unrecognized installation record. Use the original installer to remove that copy first.",
    );
  return r;
}
export function settings(options: Options, uninstall = false, base = home, env = process.env): Settings {
  const saved = readReceipt(localSettings(base));
  const resources =
    options.resources || env.KRITA_RESOURCE_DIR || saved?.resources || folder(env.APPDATA, "krita");
  const ini = options.config || env.KRITA_CONFIG || saved?.ini || folder(env.LOCALAPPDATA, "kritarc");
  if (!resources || !ini) throw Error("Set the Krita resource directory and configuration file.");
  const journal = options.journal || saved?.journal || "frames";
  if (journal !== "frames" && journal !== "full") throw Error("Choose --journal frames or full.");
  const resolved = {
    home: path.resolve(base),
    resources: path.resolve(resources),
    ini: path.resolve(ini),
    exe: uninstall && saved ? saved.exe : findExe(options, env, saved),
    output: path.resolve(
      options.output || env.KRITA_OUTPUT_DIR || saved?.output || path.join(base, "artwork"),
    ),
    managedOnly: options["managed-only"]
      ? true
      : options["allow-existing"]
        ? false
        : (saved?.managedOnly ?? true),
    journal,
  } satisfies Settings;
  if (
    saved &&
    (path.relative(saved.resources, resolved.resources) || path.relative(saved.ini, resolved.ini))
  )
    throw Error(
      "The saved installation uses a different profile. Uninstall it before changing profiles.",
    );
  return resolved;
}

/** Update only our entry inside [python]. Preserve other sections, comments, BOM and line endings. */
export function updateFlag(raw: Buffer, restore?: PriorFlag) {
  let text = raw.toString("utf8");
  if (!Buffer.from(text).equals(raw)) throw Error("Expected a UTF-8 Krita configuration.");
  const bom = text.startsWith("\uFEFF") ? "\uFEFF" : "";
  text = text.slice(bom.length);
  const eol = text.includes("\r\n") ? "\r\n" : "\n";
  const lines: string[] = text.match(/[^\n]*\n|[^\n]+$/g) || [];
  let header = -1,
    index = -1,
    end = lines.length;
  for (let i = 0; i < lines.length; i++) {
    const item = lines[i].trim();
    if (item.startsWith("[")) {
      if (header >= 0 && end === lines.length) end = i;
      if (item === "[python]") {
        if (header >= 0) throw Error("Duplicate [python] section in kritarc.");
        header = i;
      }
    } else if (header >= 0 && i < end && item.split("=")[0].trim() === flag) {
      if (index >= 0) throw Error("Duplicate plugin flag in kritarc.");
      index = i;
    }
  }
  const previous = {
    section: header >= 0,
    line: index === -1 ? null : lines[index],
    unterminatedHeader: header >= 0 && !lines[header].endsWith("\n"),
  };
  if (restore) {
    if (
      restore.line !== null &&
      !/^enable_krita_atelier\s*=[^\r\n]*(?:\r?\n)?$/.test(restore.line.trimStart())
    )
      throw Error("Invalid previous plugin setting.");
    if (index >= 0) {
      // Preserve a later user change to the flag.
      if (lines[index].trim() === flag + "=true") {
        if (restore.line !== null)
          lines[index] =
            restore.line + (index + 1 < lines.length && !restore.line.endsWith("\n") ? eol : "");
        else lines.splice(index, 1);
      }
    }
    if (
      !restore.section &&
      header >= 0 &&
      (header + 1 === lines.length || lines[header + 1].trim().startsWith("["))
    )
      lines.splice(header, 1);
    if (restore.unterminatedHeader && header >= 0 && header === lines.length - 1)
      lines[header] = lines[header].replace(/\r?\n$/, "");
  } else if (index >= 0) {
    lines[index] = flag + "=true" + (lines[index].endsWith("\n") ? eol : "");
  } else if (header >= 0) {
    if (!lines[header].endsWith("\n")) lines[header] += eol;
    lines.splice(header + 1, 0, flag + "=true" + eol);
  } else lines.unshift("[python]" + eol, flag + "=true" + eol);
  return { data: Buffer.from(bom + lines.join("")), previous };
}

const digest = (data: Buffer) => createHash("sha256").update(data).digest("hex");
const bytes = (p: string) => (fs.existsSync(p) ? fs.readFileSync(p) : undefined);
function isLink(p: string) {
  return fs.lstatSync(p, { throwIfNoEntry: false })?.isSymbolicLink();
}
function replaceFile(target: string, data: Buffer | undefined) {
  if (data === undefined) {
    fs.unlinkSync(target);
    return;
  }
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const tmp = target + "." + randomUUID() + ".tmp";
  try {
    fs.writeFileSync(tmp, data, { flag: "wx" });
    fs.renameSync(tmp, target);
  } finally {
    if (fs.existsSync(tmp)) fs.unlinkSync(tmp);
  }
}

export function planSetup(cfg: Settings, remove = false) {
  const resource = path.join(cfg.resources, "pykrita");
  const dest = path.join(resource, moduleName);
  const marker = path.join(dest, "installation.json");
  const local = localSettings(cfg.home);
  const src = path.join(cfg.home, "plugin");
  for (const p of [resource, dest, marker, local, cfg.ini]) {
    if (isLink(p)) throw Error("Setup requires an ordinary file or directory here: " + p);
  }
  const installed = readReceipt(marker);
  readReceipt(local);
  if (
    installed &&
    (path.relative(installed.home, cfg.home) ||
      path.relative(installed.ini, cfg.ini) ||
      path.relative(installed.resources, cfg.resources))
  )
    throw Error("A different checkout owns this plugin. Remove it with its installer first.");
  if (remove && !installed) throw Error("This checkout has no managed plugin to remove.");
  if (!installed) {
    const inUse = fs.existsSync(dest) && fs.readdirSync(dest).some((f) => f !== "__pycache__");
    if (inUse || fs.existsSync(path.join(resource, desktop)))
      throw Error("An unmanaged plugin already exists. Its files were left untouched.");
  }
  const manifest = new Map<string, Buffer>();
  if (!remove) {
    manifest.set(desktop, fs.readFileSync(path.join(src, desktop)));
    for (const f of fs.readdirSync(path.join(src, moduleName)).sort()) {
      if (/^[A-Za-z_]\w*\.py$/.test(f)) manifest.set(f, fs.readFileSync(path.join(src, moduleName, f)));
    }
    for (const required of [
      "__init__.py", "bridge.py", "studio.py", "version.py", "transaction.py", "soft.py", "analysis.py",
    ])
      if (!manifest.has(required)) throw Error("Missing plugin module " + required);
  }
  const changes: { target: string; prior?: Buffer; next?: Buffer }[] = [];
  function stage(target: string, next?: Buffer) {
    if (isLink(target)) throw Error("Refusing to replace a link: " + target);
    const prior = bytes(target);
    if ((next && prior?.equals(next)) || (!prior && !next)) return;
    changes.push({ target, prior, next });
  }
  for (const f of new Set([...Object.keys(installed?.files ?? {}), ...manifest.keys()])) {
    if (f !== desktop && !/^[A-Za-z_]\w*\.py$/.test(f)) throw Error("Invalid file in plugin receipt.");
    const target = path.join(f === desktop ? resource : dest, f);
    const old = bytes(target);
    if (old && (!installed || installed.files[f] !== digest(old)))
      throw Error("Local plugin file changed. Preserve or reconcile it before setup: " + f);
    stage(target, manifest.get(f));
  }
  const config = bytes(cfg.ini) ?? Buffer.alloc(0);
  const updated = updateFlag(config, remove ? installed!.previous : undefined);
  const receipt = remove
    ? undefined
    : Buffer.from(
        JSON.stringify(
          {
            ...cfg,
            version,
            format: 1,
            previous: installed?.previous ?? updated.previous,
            files: Object.fromEntries([...manifest].map(([n, d]) => [n, digest(d)])),
          } satisfies Receipt,
          null,
          2,
        ) + "\n",
      );
  stage(marker, receipt);
  stage(local, receipt);
  stage(cfg.ini, updated.data);
  return {
    changes: changes.map((i) => i.target),
    apply() {
      if (!remove)
        for (const p of [
          cfg.output,
          path.join(cfg.output, "references"),
          path.join(cfg.home, ".local", "run"),
          path.join(cfg.home, ".local", "tmp"),
        ])
          fs.mkdirSync(p, { recursive: true });
      if (config.length && !config.equals(updated.data)) {
        const backups = path.join(cfg.home, ".local", "backups");
        fs.mkdirSync(backups, { recursive: true });
        const backup = path.join(backups, "kritarc-" + digest(config).slice(0, 16));
        if (!fs.existsSync(backup)) fs.writeFileSync(backup, config, { flag: "wx" });
      }
      const done: typeof changes = [];
      try {
        for (const c of changes) {
          const current = bytes(c.target);
          if (current ? !c.prior || !current.equals(c.prior) : !!c.prior)
            throw Error("A file changed while setting up: " + c.target);
          replaceFile(c.target, c.next);
          done.push(c);
        }
      } catch (error) {
        for (const c of done.reverse()) replaceFile(c.target, c.prior);
        throw error;
      }
      if (remove && fs.readdirSync(dest).length === 0) fs.rmdirSync(dest);
    },
  };
}
