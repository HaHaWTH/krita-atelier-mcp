import { realpathSync } from "node:fs";
import path from "node:path";
import { home } from "./setup.ts";

const mode = process.argv[2] ?? "json";
const command = realpathSync(process.execPath);
const args = [path.join(home, "src", "server.ts")];
if (mode === "codex") {
  console.log(
    "[mcp_servers.krita_atelier]\ncommand = " +
      JSON.stringify(command) +
      "\nargs = " +
      JSON.stringify(args) +
      "\ntool_timeout_sec = 135",
  );
} else if (mode === "json") {
  console.log(JSON.stringify({ mcpServers: { krita_atelier: { command, args } } }, null, 2));
} else {
  console.error("Choose json or codex.");
  process.exitCode = 1;
}
