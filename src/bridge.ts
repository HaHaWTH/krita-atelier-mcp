import { readFile } from "node:fs/promises";
import { createConnection } from "node:net";
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as wait } from "node:timers/promises";
import { localSettings, readReceipt } from "./setup.ts";

export const root = path.resolve(fileURLToPath(new URL("../", import.meta.url)));
export type Args = Record<string, unknown>;
export type Reply = Args & { ok: boolean; image?: string; code?: string; message?: string };
export const error = (code: string, message: string, details: Args = {}): Reply => ({
  ok: false,
  code,
  message,
  ...details,
});
const offline = "Start Krita with studio_state(action='launch') or check that Krita Atelier is enabled.";
const maxResponse = 21 * 1024 * 1024;

export async function rpc(tool: string, input: Args, timeout = 110000): Promise<Reply> {
  if (process.platform !== "win32")
    return error("PLATFORM", "Krita Atelier currently uses Windows named pipes.");
  const { op_id, ...args } = input;
  const id = op_id || randomUUID();
  let token: string, pipe: string;
  try {
    const session = JSON.parse(await readFile(path.join(root, ".local/run/bridge.json"), "utf8"));
    if (
      session.version !== 1 ||
      !/^KritaAtelier-[a-f0-9]{16}$/.test(session.pipe) ||
      !/^[0-9a-f]{64}$/.test(session.token)
    )
      return error("CONFIG", "Unexpected local session format");
    ({ pipe, token } = session);
  } catch {
    return error("OFFLINE", offline);
  }
  const wire = Buffer.from(JSON.stringify({ tool, args, token, id }) + "\n");
  if (wire.length > 2_000_000) return error("LARGE", "Split this batch into smaller requests");
  return new Promise((resolve) => {
    let bytes = 0,
      sent = false,
      done = false;
    const pieces: Buffer[] = [];
    const socket = createConnection("\\\\.\\pipe\\" + pipe);
    function complete(reply: Reply) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      socket.destroy();
      resolve(reply);
    }
    const timer = setTimeout(
      () =>
        complete(
          error("TIMEOUT", "Check studio_state and receipt before retrying.", { op_id: id, sent }),
        ),
      timeout,
    );
    socket.on("connect", () => {
      sent = true;
      socket.write(wire);
    });
    socket.on("data", (data) => {
      const end = data.indexOf(10);
      bytes += data.length;
      if (bytes > maxResponse)
        return complete(error("LARGE", "Reduce preview dimensions", { op_id: id }));
      pieces.push(end < 0 ? data : data.subarray(0, end));
      if (end < 0) return;
      try {
        complete(JSON.parse(Buffer.concat(pieces).toString("utf8")));
      } catch {
        complete(error("PROTOCOL", "Invalid reply from Krita", { op_id: id }));
      }
    });
    // Windows may signal EPIPE after Qt sent the complete, newline-delimited reply.
    const broken = () =>
      complete(
        sent
          ? error("INTERRUPTED", "Check the receipt before resending.", { op_id: id, received: bytes })
          : error("OFFLINE", offline),
      );
    socket.on("error", broken);
    socket.on("close", broken);
  });
}

let opening: Promise<Reply> | undefined;
async function launch(): Promise<Reply> {
  const current = await rpc("studio_state", {}, 3000);
  if (current.code !== "OFFLINE") return current;
  const installation = readReceipt(localSettings(root));
  if (!installation) return error("SETUP", "Run npm run setup before launching Krita.");
  const { exe } = installation;
  if (path.basename(exe).toLowerCase() !== "krita.exe") throw Error("Invalid Krita install path");
  const tmp = path.join(root, ".local/tmp");
  const child = spawn(exe, ["--nosplash"], {
    detached: true,
    stdio: "ignore",
    windowsHide: true,
    cwd: root,
    env: { ...process.env, TMP: tmp, TEMP: tmp, PYTHONDONTWRITEBYTECODE: "1" },
  });
  let problem: string | undefined;
  child.on("error", (e) => {
    problem = e.message;
  });
  child.unref();
  for (let i = 0; i < 80; i++) {
    await wait(400);
    if (problem) return error("LAUNCH", problem);
    const state = await rpc("studio_state", {}, 2000);
    if (state.ok) return state;
  }
  return error("LAUNCH", "No connection after launch. Check the Krita Python plugin manager.");
}

export function invoke(tool: string, args: Args): Promise<Reply> {
  if (tool === "studio_state" && args.action === "launch") {
    opening ??= launch().finally(() => {
      opening = undefined;
    });
    return opening;
  }
  return rpc(tool, args);
}
