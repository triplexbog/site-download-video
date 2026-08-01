import { spawnSync } from "node:child_process";
import { existsSync, renameSync } from "node:fs";
import { fileURLToPath } from "node:url";

const repositoryName = process.env.GITHUB_REPOSITORY?.split("/")[1] ?? "site-download-video";
const owner = process.env.GITHUB_REPOSITORY?.split("/")[0] ?? "triplexbog";
const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? `/${repositoryName}`;
const siteUrl = process.env.NEXT_PUBLIC_SITE_URL ?? `https://${owner}.github.io${basePath}`;
const nextCli = fileURLToPath(new URL("../node_modules/next/dist/bin/next", import.meta.url));
const projectRoot = fileURLToPath(new URL("..", import.meta.url));
const apiDirectory = fileURLToPath(new URL("../app/api", import.meta.url));
const parkedApiDirectory = fileURLToPath(new URL("../.pages-api-disabled", import.meta.url));

if (!existsSync(apiDirectory) && existsSync(parkedApiDirectory)) {
  renameSync(parkedApiDirectory, apiDirectory);
}
if (!existsSync(apiDirectory) || existsSync(parkedApiDirectory)) {
  throw new Error("Не удалось безопасно подготовить API-маршрут к статической сборке.");
}

let status = 1;
renameSync(apiDirectory, parkedApiDirectory);
try {
  const result = spawnSync(process.execPath, [nextCli, "build"], {
    cwd: projectRoot,
    env: {
      ...process.env,
      GITHUB_PAGES: "true",
      NEXT_PUBLIC_BASE_PATH: basePath,
      NEXT_PUBLIC_DEMO_ONLY: "true",
      NEXT_PUBLIC_SITE_URL: siteUrl,
    },
    stdio: "inherit",
  });
  status = result.status ?? 1;
} finally {
  renameSync(parkedApiDirectory, apiDirectory);
}

process.exit(status);
