/** Build one self-contained progress viewer from a single recorded document. */
import fs from "node:fs";
import path from "node:path";
import { crc32 } from "node:zlib";
import { home, localSettings, readReceipt } from "./setup.ts";

const maxImage = 32 * 1024 * 1024;
function member(root: string, relative: string) {
  const real = fs.realpathSync(root);
  const item = fs.realpathSync(path.join(real, relative));
  const sub = path.relative(real, item);
  if (!sub || sub === ".." || sub.startsWith(".." + path.sep) || path.isAbsolute(sub))
    throw Error("File outside the selected directory.");
  return item;
}
function relativeFile(name: string, extension: string) {
  const parts = name.replaceAll("\\", "/").split("/");
  if (
    parts.some((s) => !s || s === "." || s === ".." || /[:*?"<>|\u0000-\u001f]|[. ]$/.test(s)) ||
    !name.toLowerCase().endsWith(extension)
  )
    throw Error("Expected a relative " + extension + " filename.");
  return parts.join("/");
}

/** Only retain pixel and standard color chunks. Omit text, timestamps, EXIF and embedded profiles. */
export function publicPng(png: Buffer) {
  if (png.length < 45 || png.length > maxImage || png.readBigUInt64BE(0) !== 0x89504e470d0a1a0an)
    throw Error("Expected a PNG up to 32 MiB.");
  const keep = [png.subarray(0, 8)];
  let pixels = false;
  for (let i = 8; i + 12 <= png.length;) {
    const n = png.readUInt32BE(i);
    const type = png.toString("latin1", i + 4, i + 8);
    const end = i + 12 + n;
    if (end > png.length || crc32(png.subarray(i + 4, end - 4)) !== png.readUInt32BE(end - 4))
      throw Error("Invalid PNG chunk.");
    if (i === 8 && (type !== "IHDR" || n !== 13)) throw Error("Missing PNG header.");
    if (type === "IDAT") pixels = true;
    if (["IHDR", "IDAT", "PLTE", "tRNS", "IEND", "sRGB", "gAMA", "cHRM"].includes(type))
      keep.push(png.subarray(i, end));
    if (type === "IEND" && pixels && n === 0) return Buffer.concat(keep);
    i = end;
  }
  throw Error("Incomplete PNG.");
}

type Options = { session: string; file: string; title?: string; compare?: string };
export function exportReplay({ session, file, title, compare }: Options, base = home) {
  if (!/^[a-f0-9]{16}$/.test(session)) throw Error("Supply the session from studio_state.");
  const checkpoint = relativeFile(file, ".kra");
  const config = readReceipt(localSettings(base));
  if (!config) throw Error("Run setup to configure an artwork directory.");
  const { output } = config;
  const dir = path.join(base, ".local", "history");
  const log = member(dir, session + ".jsonl");
  const entries = fs
    .readFileSync(log, "utf8")
    .trim()
    .split(/\r?\n/)
    .filter(Boolean)
    .map((s) => JSON.parse(s));
  const end = entries.findLastIndex(
    (r) => r.tool === "checkpoint" && r.result?.ok && r.args?.file === checkpoint,
  );
  if (end < 0) throw Error("No recorded checkpoint matches that session and file.");
  const doc = entries[end].args.doc;
  let strokes = 0,
    total = 0;
  function image(file: string) {
    const n = fs.statSync(file).size;
    total += n;
    if (n > maxImage || total > 192 * 1024 * 1024) throw Error("Replay images exceed the size limit.");
    return publicPng(fs.readFileSync(file)).toString("base64");
  }
  const frames = entries
    .slice(0, end)
    .filter((r) => r.frame && r.args?.doc === doc && r.result?.ok)
    .map((r) => {
      const transaction = r.tool === "transaction";
      const label = transaction ? "Transaction" : r.args.layer;
      const count = transaction ? r.result.strokes : r.result.completed;
      if (
        !/^[a-f0-9]{32}\.png$/.test(r.frame) ||
        typeof label !== "string" ||
        !Number.isSafeInteger(count) ||
        count < (transaction ? 0 : 1)
      )
        throw Error("Invalid frame record.");
      strokes += count;
      return { label, strokes, data: image(member(dir, path.join(session, r.frame))) };
    });
  if (!frames.length) throw Error("Record a paint, fill or transaction frame before checkpointing.");
  const name = path.posix.parse(checkpoint);
  const reference = compare
    ? image(member(member(output, "references"), relativeFile(compare, ".png")))
    : null;
  const json = JSON.stringify({ title: title || name.name, frames, reference }).replaceAll(
    "<",
    "\\u003c",
  );
  const player = fs
    .readFileSync(new URL("./player.mjs", import.meta.url), "utf8")
    .replace("export function makePlayer", "function makePlayer");
  const html = fs
    .readFileSync(new URL("./replay.html", import.meta.url), "utf8")
    .replace("/*ATELIER_PLAYER*/", () => player)
    .replace("/*ATELIER_DATA*/", () => json);
  const folder = name.dir ? member(output, name.dir) : fs.realpathSync(output);
  const dest = path.join(folder, name.name + "-replay.html");
  fs.writeFileSync(dest, html, { flag: "wx" });
  return { file: dest, frames: frames.length, strokes };
}
