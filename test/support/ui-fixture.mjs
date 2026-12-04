/**
 * Local UI fixture used for visual checks during development.
 * Starts the mock provider, seeds a connection, and keeps ModelPort running.
 */
import { mkdir, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { startMockProvider } from "./mock-provider.mjs";
import { startServer } from "../../src/server/app.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const base = path.join(root, ".tmp", "ui-fixture");
const home = path.join(base, "home");
const dataDir = path.join(base, "data");
await rm(base, { recursive: true, force: true });
await mkdir(home, { recursive: true });
await mkdir(dataDir, { recursive: true });
process.env.AMC_HOME = home;
process.env.AMC_DATA_DIR = dataDir;
process.env.DSH_PROFILE_DIR = path.join(home, ".dsh", "profiles", "desktop");
// ZCode 桌面端会向子进程注入该变量；夹具必须指向临时 home，避免读到真实配置。
process.env.ZCODE_PERSONAL_PROVIDER_CONFIG_FILE = path.join(home, ".zcode", "v2", "provider_config.json");

const mock = await startMockProvider();
const app = await startServer({ port: Number(process.env.UI_FIXTURE_PORT || 3899), open: false });
const headers = { "x-amc-token": app.token, "content-type": "application/json" };
const response = await fetch(`${app.url}/api/connections`, {
  method: "POST",
  headers,
  body: JSON.stringify({
    label: "Mock Provider",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
  }),
});
const { connection } = await response.json();
const discovered = await fetch(`${app.url}/api/connections/${connection.id}/discover`, {
  method: "POST",
  headers,
  body: "{}",
});
const result = await discovered.json();
console.log(JSON.stringify({ url: app.url, token: app.token, home, models: result.count }));

const shutdown = async () => {
  await app.close();
  await mock.close();
  process.exit(0);
};
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
await new Promise(() => {});
