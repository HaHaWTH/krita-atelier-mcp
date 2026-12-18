import { parseArgs } from "node:util";
import { exportReplay } from "./replay-core.ts";
try {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: { compare: { type: "string" } },
  });
  const [session, file, title] = positionals;
  if (!session || !file || positionals.length > 3)
    throw Error("Usage: npm run replay -- SESSION FILE.kra [TITLE] [--compare REFERENCE.png]");
  console.log(exportReplay({ session, file, title, compare: values.compare }));
} catch (error) {
  console.error((error as Error).message);
  process.exitCode = 1;
}
