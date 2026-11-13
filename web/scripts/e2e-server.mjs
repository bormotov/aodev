import { spawn } from "node:child_process";

const child = spawn(
  "uv",
  [
    "run",
    "--no-sync",
    "python",
    "scripts/conformance_py.py",
    "--serve-authenticated",
    "18766",
  ],
  {
    cwd: "..",
    stdio: "inherit",
    env: {
      ...process.env,
      CONFORMANCE_TOKEN: "e2e-secret",
      AODEV_SERVER_WEB_DIR: "web/dist",
    },
  },
);
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => child.kill(sig));
child.on("exit", (code) => {
  process.exit(code ?? 0);
});
