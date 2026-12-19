/**
 * Local data fixture used for visual checks during development.
 * Seeds a temporary ModelPort data directory with a mock provider and prints
 * the paths; the desktop UI can be pointed at the same AMC_HOME/AMC_DATA_DIR.
 */
import { mkdir, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { startMockProvider } from "./mock-provider.mjs";
import { createCore } from "../../src/server/app.mjs";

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
// OMP 沿用 Pi 的环境变量名；显式固定到临时 home，避免读到宿主机真实配置。
process.env.PI_CONFIG_DIR = ".omp";
delete process.env.PI_CODING_AGENT_DIR;
delete process.env.OMP_PROFILE;
delete process.env.PI_PROFILE;

const mock = await startMockProvider();
const core = await createCore();
const created = await core.dispatch("POST", "/api/connections", {
  label: "Mock Provider",
  protocol: "openai-chat",
  baseUrl: `${mock.url}/v1`,
  apiKey: "test-key",
});
const connection = created.payload.connection;
const discovered = await core.dispatch("POST", `/api/connections/${connection.id}/discover`, {});
console.log(JSON.stringify({ home, dataDir, mockUrl: mock.url, models: discovered.payload.count }));
await mock.close();
