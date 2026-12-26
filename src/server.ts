import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import { descriptions, schemas } from "./schema.ts";
import { error, invoke, type Args, type Reply } from "./bridge.ts";
import type { z } from "zod";
import { version } from "./version.ts";

function createServer() {
  const server = new McpServer(
    { name: "krita-atelier", version },
    {
      instructions: [
        "Read studio_state and bind edits to the active doc.",
        "Coordinates use document pixels from the top left, even in a mirrored view.",
        "Use guides, preview and reference with action analyze for alignment, samples and differences.",
        "Group only edits you would undo together. Each reversible paint, fill or transaction call has one undo_batch entry. Keep independent edits separate even if that takes more calls. For delicate contours, use a single stroke or a small standalone paint batch and preview it.",
        "Use transaction for related layer, paint and filter steps. Use soft_ellipse for radial dabs.",
        "Prefer editable masks for transforms and effects. Use fast mode for dense batches.",
        "On interruption check the receipt and reuse op_id only for an identical retry.",
      ].join(" "),
    },
  );
  function register(tool: keyof typeof schemas, schema: z.ZodObject) {
    server.registerTool(
      tool,
      {
        description: descriptions[tool],
        inputSchema: schema,
        annotations: {
          readOnlyHint: ["preview", "reference"].includes(tool),
          openWorldHint: false,
          destructiveHint: [
            "history",
            "layers",
            "canvas",
            "checkpoint",
            "paint",
            "fill",
            "transform",
            "effects",
            "transaction",
          ].includes(tool),
        },
      },
      async (args: Args) => {
        let reply: Reply;
        try {
          reply = await invoke(tool, args);
        } catch (e) {
          reply = error("BRIDGE", (e as Error).message);
        }
        const { image, ...details } = reply;
        return {
          isError: !details.ok,
          content: [
            { type: "text" as const, text: JSON.stringify(details) },
            ...(image ? [{ type: "image" as const, data: image, mimeType: "image/png" }] : []),
          ],
        };
      },
    );
  }
  for (const tool of Object.keys(schemas) as (keyof typeof schemas)[]) register(tool, schemas[tool]);
  return server;
}

serveStdio(createServer, { onerror: (e) => console.error(String(e)) });
