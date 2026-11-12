import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "aodev-e2e-"));
const child = spawn(
  "uv",
  [
    "run",
    "--no-sync",
    "aodev",
    "serve",
    "--conformance",
    "--db",
    join(dir, "session.db"),
    "--web-dir",
    "web/dist",
    "--port",
    "18766",
    "--token-env",
    "AODEV_E2E_TOKEN",
    "--log-file",
    join(dir, "server.log"),
  ],
  {
    cwd: "..",
    stdio: "inherit",
    env: { ...process.env, AODEV_E2E_TOKEN: "e2e-secret" },
  },
);
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => child.kill(sig));
child.on("exit", (code) => {
  rmSync(dir, { recursive: true, force: true });
  process.exit(code ?? 0);
});
