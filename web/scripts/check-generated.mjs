import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "aodev-schema-"));
try {
  const output = join(dir, "schema.d.ts");
  execFileSync(
    "node_modules/.bin/openapi-typescript",
    [process.argv[2] ?? "../api/openapi.yaml", "-o", output],
    { stdio: "inherit" },
  );
  if (!readFileSync(output).equals(readFileSync("src/api/schema.d.ts"))) {
    console.error("API types are stale; run pnpm gen");
    process.exitCode = 1;
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
