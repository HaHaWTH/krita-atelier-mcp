/** Convenience client. JSON arguments on stdin or the command line. */
import { invoke } from "./bridge.ts";
import { schemas } from "./schema.ts";
import { writeFile } from "node:fs/promises";
const [, , tool = "studio_state", input = "{}", previewFile] = process.argv;
let raw = input;
if (input === "-") {
  raw = "";
  process.stdin.setEncoding("utf8");
  for await (const part of process.stdin) raw += part;
}
const schema = schemas[tool as keyof typeof schemas];
if (!schema) throw Error("Unknown tool");
const result = await invoke(tool, schema.parse(JSON.parse(raw)));
if (result.image) {
  const img = Buffer.from(result.image, "base64");
  if (previewFile) await writeFile(previewFile, img, { flag: "wx" });
  result.image = previewFile || "PNG (" + img.length + " bytes)";
}
console.log(JSON.stringify(result, null, 2));
if (!result.ok) process.exitCode = 1;
