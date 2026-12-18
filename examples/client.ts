/** Small independent driver: exercise the real Codex-style MCP stdio boundary, including PNG blocks. */
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { join } from "node:path";
import { root, type Args } from "../src/bridge.ts";

export class Client {
  process = spawn(process.execPath, [join(root, "src/server.ts")], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  seq = 0;
  pending = new Map<number, (value: any) => void>();
  async start() {
    const lines = createInterface({ input: this.process.stdout });
    lines.on("line", (line) => {
      const msg = JSON.parse(line);
      if (msg.id !== undefined) this.pending.get(msg.id)?.(msg);
    });
    this.process.on("exit", (code) => {
      for (const cb of this.pending.values()) cb({ error: { message: "Server exited " + code } });
    });
    const hello = await this.request("initialize", {
      protocolVersion: "2025-06-18",
      capabilities: {},
      clientInfo: { name: "atelier-qa", version: "1.0.0" },
    });
    this.send({ method: "notifications/initialized" });
    return hello;
  }
  send(data: Args) {
    this.process.stdin.write(JSON.stringify({ jsonrpc: "2.0", ...data }) + "\n");
  }
  request(method: string, params: Args = {}): Promise<any> {
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(Error("No reply: " + method));
      }, 120000);
      this.pending.set(id, (response) => {
        this.pending.delete(id);
        clearTimeout(timer);
        if (response.error) reject(Error(JSON.stringify(response.error)));
        else resolve(response.result);
      });
      this.send({ method, params, id });
    });
  }
  async tool(name: string, args: Args = {}, expected?: string) {
    const reply = await this.request("tools/call", { name, arguments: args });
    const raw = reply.content[0].text;
    let body;
    try {
      body = JSON.parse(raw);
    } catch {
      throw Error(name + ": " + raw.slice(0, 500));
    }
    if (expected ? body.code !== expected : reply.isError || !body.ok) throw Error(name + ": " + raw);
    if (reply.content.length > 1) {
      const pic = reply.content[1];
      if (pic.type !== "image" || pic.mimeType !== "image/png") throw Error("Invalid image content");
      body.png = Buffer.from(pic.data, "base64");
    }
    return body;
  }
  close() {
    this.process.stdin.end();
  }
}
