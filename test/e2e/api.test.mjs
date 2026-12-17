import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { startMockProvider } from "../support/mock-provider.mjs";
import { parseYaml } from "../../src/core/yaml.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const tempRoot = path.join(root, ".tmp", `run-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
const home = path.join(tempRoot, "home");
const dataDir = path.join(tempRoot, "data");
let mock;
let app;

async function request(pathname, { method = "GET", body } = {}) {
  try {
    const result = await app.dispatch(method, pathname, body === undefined ? {} : body);
    const payload = result.payload === undefined ? null : JSON.parse(JSON.stringify(result.payload));
    return { status: result.status, payload };
  } catch (error) {
    const status = Number(error?.status) || 500;
    const payload = {
      error: {
        message: error?.message || "服务器内部错误",
        code: error?.code || "internal_error",
        ...(error?.details ? { details: error.details } : {}),
      },
    };
    return { status, payload };
  }
}

async function createConnection(body) {
  const { status, payload } = await request("/api/connections", { method: "POST", body });
  assert.equal(status, 201, JSON.stringify(payload));
  return payload.connection;
}

async function discover(connection) {
  const { status, payload } = await request(`/api/connections/${connection.id}/discover`, { method: "POST", body: {} });
  assert.equal(status, 200, JSON.stringify(payload));
  return payload;
}

async function plan(body) {
  return request("/api/plan", { method: "POST", body });
}

before(async () => {
  mock = await startMockProvider();
  await mkdir(home, { recursive: true });
  await mkdir(dataDir, { recursive: true });
  process.env.AMC_HOME = home;
  process.env.AMC_DATA_DIR = dataDir;
  process.env.DSH_PROFILE_DIR = path.join(home, ".dsh", "profiles", "desktop");
  // ZCode 桌面端会向子进程注入该变量；测试里必须指向临时 home，避免读到真实配置。
  process.env.ZCODE_PERSONAL_PROVIDER_CONFIG_FILE = path.join(home, ".zcode", "v2", "provider_config.json");
  // OMP 沿用 Pi 的环境变量名；显式固定到临时 home，避免读到宿主机真实配置。
  process.env.PI_CONFIG_DIR = ".omp";
  delete process.env.PI_CODING_AGENT_DIR;
  delete process.env.OMP_PROFILE;
  delete process.env.PI_PROFILE;
  const { createCore } = await import("../../src/server/app.mjs");
  app = await createCore();
});

after(async () => {
  await mock?.close();
  await rm(tempRoot, { recursive: true, force: true });
});

test("bootstrap exposes six targets and provider-only metadata", async () => {
  const { status, payload } = await request("/api/state");
  assert.equal(status, 200);
  assert.equal(payload.app.name, "ModelPort");
  assert.equal(payload.targets.length, 6);
  assert.deepEqual(payload.targets.map((t) => t.id).sort(), ["dsh", "mimo", "omp", "opencode", "pi", "zcode"]);
  const dsh = payload.targets.find((t) => t.id === "dsh");
  assert.deepEqual(dsh.defaults, { enabled: true, keyMode: "env", configPath: "" });
  assert.deepEqual(dsh.keyModes, ["env", "none"]);
  assert.equal(dsh.mark, "DSH");
  assert.ok(dsh.hint.includes("apiKeyEnv"));
  const mimo = payload.targets.find((t) => t.id === "mimo");
  assert.deepEqual(mimo.defaults, { enabled: true, keyMode: "literal", configPath: "" });
  assert.equal(mimo.mark, "MiMo");
  assert.ok(mimo.compatibleProtocols.includes("anthropic"));
  assert.ok(mimo.path.includes("mimocode") && /mimocode\.jsonc?$/.test(mimo.path));
  const omp = payload.targets.find((t) => t.id === "omp");
  assert.deepEqual(omp.defaults, { enabled: true, keyMode: "literal", configPath: "" });
  assert.deepEqual(omp.keyModes, ["literal", "env", "none"]);
  assert.equal(omp.mark, "OMP");
  assert.equal(omp.keyModeLabels.env, "写入环境变量名");
  assert.ok(omp.name.includes("Oh My Pi"));
  assert.ok(omp.path.endsWith(path.join(".omp", "agent", "models.yml")));
  assert.equal(omp.exists, false);
  assert.ok(omp.compatibleProtocols.includes("anthropic") && omp.compatibleProtocols.includes("openai-responses"));
  const zcode = payload.targets.find((t) => t.id === "zcode");
  assert.deepEqual(zcode.defaults, { enabled: true, keyMode: "literal", configPath: "" });
  assert.deepEqual(zcode.keyModes, ["literal", "none"]);
  assert.equal(zcode.mark, "Z");
  assert.ok(zcode.compatibleProtocols.includes("anthropic") && zcode.compatibleProtocols.includes("openai-responses"));
  assert.ok(zcode.path.endsWith(path.join(".zcode", "v2", "provider_config.json")));
  assert.equal(zcode.exists, false);
  assert.deepEqual(payload.protocols.map((p) => p.id), ["openai-chat", "openai-responses", "anthropic"]);
  assert.ok(payload.protocols.every((p) => p.short && p.hint));
  assert.equal(payload.catalog, undefined);
  assert.ok(payload.app.home.endsWith("home"));
  const unknown = await request("/api/unknown");
  assert.equal(unknown.status, 404);
  assert.equal(unknown.payload.error.code, "not_found");
});

test("discovers OpenAI-compatible models and keeps provider values as-is", async () => {
  const connection = await createConnection({
    label: "Mock Provider",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
  });
  assert.equal(connection.providerId, "mock-provider");
  assert.equal(connection.hasKey, true);
  assert.ok(!JSON.stringify(connection).includes("test-key"));

  const result = await discover(connection);
  assert.equal(result.count, 10);
  assert.equal(result.endpoint, `${mock.url}/v1/models`);
  assert.ok(result.warnings.some((w) => w.includes("报成")));

  const models = result.connection.models;
  const vision = models.find((m) => m.id === "mock-vision-1");
  assert.equal(vision.contextWindow, 200000);
  assert.equal(vision.maxOutput, 32000);
  assert.equal(vision.vision, true);
  assert.equal(vision.reasoning, true);
  assert.equal(vision.tools, true);
  assert.equal(vision.sources.contextWindow, "provider");

  const flat = models.find((m) => m.id === "flat-a");
  assert.equal(flat.contextWindow, 999999);
  assert.equal(flat.maxOutput, 32768);
  assert.equal(flat.sources.contextWindow, "provider");
  assert.equal(flat.estimated.includes("contextWindow"), false);

  const text = models.find((m) => m.id === "mock-text-1");
  assert.equal(text.vision, null);
  assert.equal(text.contextWindow, 128000);

  const embedding = models.find((m) => m.id === "text-embedding-3-large");
  assert.equal(embedding.type, "other");

  globalThis.openaiConnection = connection;
});

test("rejects providers that return an excessive number of models", async () => {
  const connection = await createConnection({
    label: "Many Models",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/many/v1`,
    apiKey: "test-key",
  });
  const { status, payload } = await request(`/api/connections/${connection.id}/discover`, { method: "POST", body: {} });
  assert.equal(status, 502, JSON.stringify(payload));
  assert.match(payload.error.message, /5000/);
});

test("discovery survives non-finite and out-of-range created timestamps", async () => {
  const connection = await createConnection({
    label: "Weird Created",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/weird/v1`,
    apiKey: "test-key",
  });
  const result = await discover(connection);
  const models = result.connection.models;
  assert.equal(models.find((m) => m.id === "weird-inf").createdAt, null);
  assert.equal(models.find((m) => m.id === "weird-huge").createdAt, null);
  assert.equal(models.find((m) => m.id === "weird-ok").createdAt, "2025-01-01T00:00:00.000Z");
});

test("probes chat and vision endpoints", async () => {
  const connection = globalThis.openaiConnection;
  const chat = await request(`/api/connections/${connection.id}/probe`, {
    method: "POST",
    body: { modelId: "mock-vision-1", kind: "chat" },
  });
  assert.equal(chat.status, 200, JSON.stringify(chat.payload));
  assert.equal(chat.payload.result.ok, true);

  const visionBad = await request(`/api/connections/${connection.id}/probe`, {
    method: "POST",
    body: { modelId: "mock-text-1", kind: "vision" },
  });
  assert.equal(visionBad.status, 200);
  assert.equal(visionBad.payload.result.supported, false);
});

test("vision toggle persists and is exported", async () => {
  const connection = globalThis.openaiConnection;
  const updated = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { vision: true } } },
  });
  assert.equal(updated.status, 200, JSON.stringify(updated.payload));
  const model = updated.payload.connection.models.find((m) => m.id === "mock-text-1");
  assert.equal(model.vision, true);
  assert.equal(model.sources.vision, "manual");

  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    default: { connectionId: connection.id, modelId: "mock-text-1" },
    targets: [
      { id: "opencode", enabled: true, options: { writeDefault: true, keyMode: "none" } },
      { id: "pi", enabled: true, options: { writeDefault: true, keyMode: "none" } },
    ],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const opencode = JSON.parse(planResult.payload.plan.files.find((f) => f.targetId === "opencode").contentMasked);
  assert.deepEqual(opencode.providers["mock-provider"].models["mock-text-1"].capabilities.input, ["text", "image"]);
  const pi = JSON.parse(planResult.payload.plan.files.find((f) => f.targetId === "pi").contentMasked);
  assert.deepEqual(pi.providers["mock-provider"].models.find((m) => m.id === "mock-text-1").input, ["text", "image"]);

  const reset = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: {} },
  });
  assert.equal(reset.status, 200);
  assert.equal(reset.payload.connection.models.find((m) => m.id === "mock-text-1").vision, null);
});

test("builds OpenCode and Pi configs without touching framework defaults", async () => {
  const connection = globalThis.openaiConnection;
  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1", "mock-text-1"] }],
    targets: [
      { id: "opencode", enabled: true, options: { keyMode: "literal" } },
      { id: "pi", enabled: true, options: { keyMode: "literal" } },
    ],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const planData = planResult.payload.plan;
  assert.equal(planData.files.length, 2);

  for (const file of planData.files) {
    assert.ok(!file.contentMasked.includes("test-key"), `key leaked in ${file.path}`);
    assert.ok(file.contentMasked.includes("••••"), `mask missing in ${file.path}`);
  }

  const opencodeFile = planData.files.find((f) => f.targetId === "opencode");
  const parsed = JSON.parse(opencodeFile.contentMasked.replaceAll("••••••••••••", "test-key"));
  assert.equal(parsed.providers["mock-provider"].package, "@opencode/ai/providers/openai-compatible");
  assert.equal(parsed.model, undefined);
  assert.deepEqual(parsed.providers["mock-provider"].models["mock-vision-1"].capabilities.input, ["text", "image"]);
  assert.deepEqual(parsed.providers["mock-provider"].models["mock-vision-1"].limit, {
    context: 200000,
    output: 32000,
  });

  const apply = await request("/api/apply", { method: "POST", body: { planId: planData.id, backup: true } });
  assert.equal(apply.status, 200, JSON.stringify(apply.payload));
  assert.equal(apply.payload.results.filter((r) => r.applied).length, 2);

  const opencodeText = await readFile(path.join(home, ".config", "opencode", "opencode.json"), "utf8");
  assert.match(opencodeText, /"mock-provider"/);
  assert.match(opencodeText, /test-key/);
  const piModels = await readFile(path.join(home, ".pi", "agent", "models.json"), "utf8");
  const piDoc = JSON.parse(piModels);
  assert.equal(piDoc.providers["mock-provider"].api, "openai-completions");
  assert.equal(piDoc.providers["mock-provider"].models.find((m) => m.id === "mock-vision-1").contextWindow, 200000);
  assert.equal(piDoc.providers["mock-provider"].models.find((m) => m.id === "mock-vision-1").maxTokens, 32000);
  await assert.rejects(readFile(path.join(home, ".pi", "agent", "settings.json"), "utf8"), /ENOENT/);
});

test("builds a MiMo Code config in the legacy provider format", async () => {
  const connection = globalThis.openaiConnection;
  const mimoFile = path.join(home, ".config", "mimocode", "mimocode.jsonc");
  await mkdir(path.dirname(mimoFile), { recursive: true });
  await writeFile(
    mimoFile,
    JSON.stringify({
      $schema: "https://mimo.xiaomi.com/mimocode/config.json",
      model: "keep/this",
      provider: {
        "mock-provider": {
          options: { timeout: 1000 },
          models: { "old-model": { name: "Old" } },
        },
        "other-provider": {
          npm: "@ai-sdk/openai-compatible",
          options: { baseURL: "https://other.example/v1" },
          models: {},
        },
      },
    }, null, 2),
    "utf8",
  );

  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    targets: [{ id: "mimo", enabled: true, options: { keyMode: "literal" } }],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const file = planResult.payload.plan.files.find((f) => f.targetId === "mimo");
  assert.equal(file.path, mimoFile);
  assert.ok(!file.contentMasked.includes("test-key"));
  const parsed = JSON.parse(file.contentMasked.replaceAll("••••••••••••", "test-key"));
  assert.equal(parsed.$schema, "https://mimo.xiaomi.com/mimocode/config.json");
  assert.equal(parsed.model, "keep/this");
  assert.equal(parsed.provider["mock-provider"].npm, "@ai-sdk/openai-compatible");
  assert.equal(parsed.provider["mock-provider"].name, "Mock Provider");
  assert.equal(parsed.provider["mock-provider"].options.baseURL, `${mock.url}/v1`);
  assert.equal(parsed.provider["mock-provider"].options.apiKey, "test-key");
  assert.equal(parsed.provider["mock-provider"].options.timeout, 1000);
  const model = parsed.provider["mock-provider"].models["mock-vision-1"];
  assert.deepEqual(model.limit, { context: 200000, output: 32000 });
  assert.equal(model.tool_call, true);
  assert.equal(model.attachment, true);
  assert.equal(model.reasoning, true);
  assert.equal(parsed.provider["mock-provider"].models["old-model"], undefined);
  assert.equal(parsed.provider["other-provider"], undefined);

  const apply = await request("/api/apply", { method: "POST", body: { planId: planResult.payload.plan.id, backup: true } });
  assert.equal(apply.status, 200, JSON.stringify(apply.payload));
  const text = await readFile(mimoFile, "utf8");
  assert.match(text, /"provider"/);
  assert.doesNotMatch(text, /"providers"/);
});

test("maps MiMo Code protocols to AI SDK packages and supports env keys", async () => {
  const anthropic = await createConnection({
    label: "Mock Claude",
    protocol: "anthropic",
    baseUrl: `${mock.url}/anthropic`,
    apiKey: "anthropic-key",
    keyEnv: "MOCK_CLAUDE_API_KEY",
  });
  await discover(anthropic);
  const responses = await createConnection({
    label: "Mock Responses Mimo",
    protocol: "openai-responses",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
  });
  await discover(responses);

  const planResult = await plan({
    selections: [
      { connectionId: anthropic.id, modelIds: ["mock-claude-3-5-sonnet"] },
      { connectionId: responses.id, modelIds: ["mock-vision-1"] },
    ],
    targets: [{ id: "mimo", enabled: true, options: { keyMode: "env" } }],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const file = planResult.payload.plan.files.find((f) => f.targetId === "mimo");
  assert.ok(!file.contentMasked.includes("anthropic-key"));
  assert.ok(!file.contentMasked.includes("test-key"));
  assert.match(file.contentMasked, /\{env:MOCK_CLAUDE_API_KEY\}/);
  assert.match(file.contentMasked, /\{env:MOCK_RESPONSES_MIMO_API_KEY\}/);
  const parsed = JSON.parse(file.contentMasked);
  assert.equal(parsed.provider["mock-claude"].npm, "@ai-sdk/anthropic");
  assert.equal(parsed.provider["mock-claude"].options.baseURL, `${mock.url}/anthropic/v1`);
  assert.equal(parsed.provider["mock-responses-mimo"].npm, "@ai-sdk/openai");
  assert.equal(parsed.provider["mock-responses-mimo"].options.baseURL, `${mock.url}/v1`);
});

test("import scan reads MiMo Code providers without exposing keys", async () => {
  const file = path.join(home, ".config", "mimocode", "mimocode.json");
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(
    file,
    JSON.stringify({
      provider: {
        "mimo-import": {
          name: "MiMo Import",
          npm: "@ai-sdk/openai-compatible",
          options: { baseURL: "https://mimo-import.example/v1", apiKey: "{env:MIMO_IMPORT_KEY}" },
          models: {
            "mimo-model": {
              name: "MiMo Model",
              tool_call: true,
              attachment: true,
              limit: { context: 64000, output: 4096 },
            },
          },
        },
      },
    }, null, 2),
    "utf8",
  );

  const { status, payload } = await request("/api/import/scan");
  assert.equal(status, 200, JSON.stringify(payload));
  const candidate = payload.candidates.find((c) => c.source === "mimo" && c.label === "MiMo Import");
  assert.ok(candidate, JSON.stringify(payload.candidates));
  assert.equal(candidate.protocol, "openai-chat");
  assert.equal(candidate.keyEnv, "MIMO_IMPORT_KEY");
  assert.ok(!("apiKey" in candidate));
  assert.equal(candidate.models[0].contextWindow, 64000);
  assert.equal(candidate.models[0].maxOutput, 4096);
  assert.equal(candidate.models[0].vision, true);
  assert.equal(candidate.models[0].tools, true);

  const imported = await request("/api/import", { method: "POST", body: { ids: [candidate.id] } });
  assert.equal(imported.status, 200, JSON.stringify(imported.payload));
  assert.equal(imported.payload.imported.length, 1);
  assert.equal(imported.payload.imported[0].label, "MiMo Import");
  assert.equal(imported.payload.imported[0].modelCount, 1);
});

test("builds Oh My Pi models.yml and preserves unrelated settings", async () => {
  const connection = await createConnection({
    label: "Mock OMP",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_OMP_API_KEY",
    headers: { "X-Team": "infra" },
  });
  await discover(connection);
  const file = path.join(home, ".omp", "agent", "models.yml");
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(
    file,
    `# user comment should warn when dropped
modelRoles:
  default: old/model
providers:
  ${connection.label}:
    baseUrl: https://stale.example/v1
    api: openai-completions
    customProviderField: keep-me
    headers:
      X-Existing: keep
    models:
      - id: stale-model
  old-provider:
    baseUrl: https://old.example/v1
    api: openai-completions
    models:
      - id: old-model
fallbackImageCountBudget: 7
providerIcons:
  ${connection.providerId}: provider:openai
`,
    "utf8",
  );
  const selections = [{ connectionId: connection.id, modelIds: ["mock-vision-1", "mock-text-1"] }];
  const planResult = await plan({
    selections,
    targets: [{ id: "omp", enabled: true, options: { keyMode: "literal" } }],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const ompFile = planResult.payload.plan.files.find((f) => f.targetId === "omp");
  assert.ok(ompFile, JSON.stringify(planResult.payload));
  assert.equal(ompFile.path, file);
  assert.equal(ompFile.format, "yaml");
  assert.equal(ompFile.status, "update");
  assert.ok(!ompFile.contentMasked.includes("test-key"));
  assert.ok(ompFile.contentMasked.includes("••••••••••••"));
  assert.ok(ompFile.warnings.some((w) => w.includes("注释")), JSON.stringify(ompFile.warnings));
  assert.ok(ompFile.warnings.some((w) => w.includes("明文")), JSON.stringify(ompFile.warnings));
  assert.match(ompFile.contentMasked, /api: openai-completions/);
  assert.match(ompFile.contentMasked, /supportsTools: true/);
  assert.match(ompFile.contentMasked, /contextWindow: 200000/);
  assert.match(ompFile.contentMasked, /maxTokens: 32000/);
  const doc = parseYaml(ompFile.contentMasked.replaceAll("••••••••••••", "test-key"), {
    label: file,
  }).value;
  assert.equal(doc.modelRoles.default, "old/model");
  assert.equal(doc.fallbackImageCountBudget, 7);
  assert.equal(doc.providerIcons[connection.providerId], "provider:openai");
  assert.deepEqual(Object.keys(doc.providers), ["Mock OMP"]);
  assert.equal(connection.label, "Mock OMP");
  const provider = doc.providers["Mock OMP"];
  assert.equal(provider.baseUrl, `${mock.url}/v1`);
  assert.equal(provider.api, "openai-completions");
  assert.equal(provider.apiKey, "test-key");
  assert.equal(provider.customProviderField, "keep-me");
  assert.deepEqual(provider.headers, { "X-Existing": "keep", "X-Team": "infra" });
  assert.deepEqual(provider.models.map((m) => m.id).sort(), ["mock-text-1", "mock-vision-1"]);
  const vision = provider.models.find((m) => m.id === "mock-vision-1");
  assert.equal(vision.name, "Mock Vision One");
  assert.equal(vision.reasoning, true);
  assert.deepEqual(vision.input, ["text", "image"]);
  assert.equal(vision.supportsTools, true);
  assert.equal(vision.contextWindow, 200000);
  assert.equal(vision.maxTokens, 32000);
  const text = provider.models.find((m) => m.id === "mock-text-1");
  assert.equal("input" in text, false);
  assert.equal("reasoning" in text, false);
  assert.equal(text.supportsTools, true);
  assert.equal(text.contextWindow, 128000);
  assert.equal(text.maxTokens, 16384);

  const apply = await request("/api/apply", { method: "POST", body: { planId: planResult.payload.plan.id, backup: true } });
  assert.equal(apply.status, 200, JSON.stringify(apply.payload));
  const written = await readFile(file, "utf8");
  assert.doesNotMatch(written, /old-provider|old-model|stale-model|user comment/);
  const saved = parseYaml(written, { label: file }).value;
  assert.equal(saved.modelRoles.default, "old/model");
  assert.equal(saved.providers["Mock OMP"].apiKey, "test-key");
  await assert.rejects(readFile(path.join(home, ".omp", "agent", "config.yml"), "utf8"), /ENOENT/);

  const replan = await plan({
    selections,
    targets: [{ id: "omp", enabled: true, options: { keyMode: "literal" } }],
  });
  assert.equal(replan.status, 200, JSON.stringify(replan.payload));
  const again = replan.payload.plan.files.find((f) => f.targetId === "omp");
  assert.equal(again.status, "unchanged");
});

test("maps Oh My Pi protocols and key modes without leaking secrets", async () => {
  const envConnection = await createConnection({
    label: "OMP Env",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_OMP_ENV_KEY",
  });
  await discover(envConnection);
  const claude = await createConnection({
    label: "OMP Claude",
    protocol: "anthropic",
    baseUrl: `${mock.url}/anthropic`,
    apiKey: "anthropic-key",
    keyEnv: "MOCK_OMP_CLAUDE_KEY",
  });
  await discover(claude);
  const responses = await createConnection({
    label: "OMP Responses",
    protocol: "openai-responses",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
  });
  await discover(responses);
  const file = path.join(home, ".omp", "agent", "models.yml");
  const selections = [
    { connectionId: envConnection.id, modelIds: ["mock-text-1"] },
    { connectionId: claude.id, modelIds: ["mock-claude-3-5-sonnet"] },
    { connectionId: responses.id, modelIds: ["mock-vision-1"] },
  ];

  const envPlan = await plan({
    selections,
    targets: [{ id: "omp", enabled: true, options: { keyMode: "env" } }],
  });
  assert.equal(envPlan.status, 200, JSON.stringify(envPlan.payload));
  const envFile = envPlan.payload.plan.files.find((f) => f.targetId === "omp");
  for (const secret of ["test-key", "anthropic-key"]) {
    assert.ok(!envFile.contentMasked.includes(secret), secret);
  }
  const envDoc = parseYaml(envFile.contentMasked, { label: file }).value;
  assert.deepEqual(Object.keys(envDoc.providers).sort(), ["OMP Claude", "OMP Env", "OMP Responses"]);
  const envProvider = envDoc.providers["OMP Env"];
  assert.equal(envProvider.apiKey, "MOCK_OMP_ENV_KEY");
  assert.equal(envProvider.api, "openai-completions");
  const claudeProvider = envDoc.providers["OMP Claude"];
  assert.equal(claudeProvider.apiKey, "MOCK_OMP_CLAUDE_KEY");
  assert.equal(claudeProvider.api, "anthropic-messages");
  assert.equal(claudeProvider.auth, "apiKey");
  assert.equal(claudeProvider.baseUrl, `${mock.url}/anthropic`);
  const responsesProvider = envDoc.providers["OMP Responses"];
  assert.equal(responsesProvider.apiKey, "OMP_RESPONSES_API_KEY");
  assert.equal(responsesProvider.api, "openai-responses");
  assert.ok(
    envFile.warnings.some((w) => w.includes("MOCK_OMP_ENV_KEY") && w.includes("启动 OMP 前")),
    JSON.stringify(envFile.warnings),
  );
  assert.ok(
    envFile.warnings.some((w) => w.includes("OMP_RESPONSES_API_KEY") && w.includes("启动 OMP 前")),
    JSON.stringify(envFile.warnings),
  );

  await writeFile(
    file,
    `providers:
  ${envConnection.label}:
    baseUrl: https://stale.example/v1
    api: openai-completions
    apiKey: OLD_LITERAL_KEY
    auth: oauth
    models:
      - id: stale-model
`,
    "utf8",
  );
  const nonePlan = await plan({
    selections,
    targets: [{ id: "omp", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(nonePlan.status, 200, JSON.stringify(nonePlan.payload));
  const noneFile = nonePlan.payload.plan.files.find((f) => f.targetId === "omp");
  for (const secret of ["test-key", "anthropic-key", "OLD_LITERAL_KEY"]) {
    assert.ok(!noneFile.contentMasked.includes(secret), secret);
  }
  const noneDoc = parseYaml(noneFile.contentMasked, { label: file }).value;
  assert.equal(noneDoc.providers["OMP Env"].auth, "oauth");
  assert.equal("apiKey" in noneDoc.providers["OMP Env"], false);
  assert.equal(noneDoc.providers["OMP Claude"].auth, "none");
  assert.equal(noneDoc.providers["OMP Responses"].auth, "none");
  assert.equal("apiKey" in noneDoc.providers["OMP Responses"], false);
  assert.ok(noneFile.warnings.some((w) => w.includes("未写入 API Key")), JSON.stringify(noneFile.warnings));
});

test("refuses to rewrite Oh My Pi YAML with anchors or tags", async () => {
  const connection = globalThis.openaiConnection;
  const file = path.join(home, ".omp", "agent", "models.yml");
  const anchored = `providers:
  mock-provider: &base
    baseUrl: https://anchor.example/v1
    api: openai-completions
    models: []
  other-provider: *base
`;
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, anchored, "utf8");
  try {
    const result = await plan({
      selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
      targets: [
        { id: "opencode", enabled: true, options: { keyMode: "none" } },
        { id: "omp", enabled: true, options: { keyMode: "none" } },
      ],
    });
    assert.equal(result.status, 200, JSON.stringify(result.payload));
    const target = result.payload.plan.targets.find((t) => t.id === "omp");
    assert.equal(target.ok, false);
    assert.match(target.error, /锚点|别名|标签/);
    assert.equal(result.payload.plan.files.some((f) => f.targetId === "omp"), false);
    assert.equal(await readFile(file, "utf8"), anchored);
  } finally {
    await rm(file, { force: true });
  }
});

test("writes back to an existing Oh My Pi models.yaml", async () => {
  const connection = globalThis.openaiConnection;
  const dir = path.join(home, ".omp", "agent");
  const yml = path.join(dir, "models.yml");
  const yaml = path.join(dir, "models.yaml");
  await mkdir(dir, { recursive: true });
  await rm(yml, { force: true });
  await writeFile(yaml, "providers: {}\n", "utf8");
  try {
    const result = await plan({
      selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
      targets: [{ id: "omp", enabled: true, options: { keyMode: "none" } }],
    });
    assert.equal(result.status, 200, JSON.stringify(result.payload));
    const file = result.payload.plan.files.find((f) => f.targetId === "omp");
    assert.equal(file.path, yaml);
    const state = await request("/api/state");
    const omp = state.payload.targets.find((t) => t.id === "omp");
    assert.equal(omp.path, yaml);
    assert.equal(omp.exists, true);
  } finally {
    await rm(yaml, { force: true });
  }
});

test("import scan reads Oh My Pi models.yml without exposing keys", async () => {
  const file = path.join(home, ".omp", "agent", "models.yml");
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(
    file,
    `providers:
  omp-import-literal:
    baseUrl: https://omp-import.example/v1
    api: openai-completions
    apiKey: omp-import-literal-secret
    headers:
      X-OMP: imported
    models:
      - id: omp-model-a
        name: OMP Model A
        reasoning: true
        input: [text, image]
        supportsTools: true
        contextWindow: 64000
        maxTokens: 4096
  omp-import-env:
    baseUrl: https://omp-env.example/v1
    api: anthropic-messages
    apiKey: OMP_IMPORT_ENV_KEY
    models:
      - id: omp-model-b
  omp-import-command:
    baseUrl: https://omp-command.example/v1
    api: openai-responses
    apiKey: "!echo no-such-command"
    models:
      - id: omp-model-c
  omp-import-gemini:
    baseUrl: https://gemini.example
    api: google-generative-ai
    models:
      - id: gemini-model
  OMP-Import-MixedCase:
    baseUrl: https://omp-mixed.example/v1
    api: openai-responses
    apiKey: omp-mixed-secret
    models:
      - id: omp-model-d
`,
    "utf8",
  );
  process.env.OMP_IMPORT_ENV_KEY = "omp-env-secret-value";
  try {
    const { status, payload } = await request("/api/import/scan");
    assert.equal(status, 200, JSON.stringify(payload));
    const serialized = JSON.stringify(payload);
    for (const secret of ["omp-import-literal-secret", "omp-env-secret-value", "omp-mixed-secret"]) {
      assert.equal(serialized.includes(secret), false, secret);
    }
    assert.ok(
      payload.warnings.some((w) => w.includes("Oh My Pi") && w.includes("Gemini")),
      JSON.stringify(payload.warnings),
    );
    const ompCandidates = payload.candidates.filter((c) => c.source === "omp");
    const literal = ompCandidates.find((c) => c.providerId === "omp-import-literal");
    assert.ok(literal, JSON.stringify(payload.candidates));
    assert.equal(literal.protocol, "openai-chat");
    assert.equal(literal.label, "omp-import-literal");
    assert.equal(literal.hasKey, true);
    assert.equal(literal.keyHint, "omp-…cret");
    assert.ok(!("apiKey" in literal));
    assert.equal(literal.models[0].contextWindow, 64000);
    assert.equal(literal.models[0].maxOutput, 4096);
    assert.equal(literal.models[0].vision, true);
    assert.equal(literal.models[0].reasoning, true);
    assert.equal(literal.models[0].tools, true);
    const envCandidate = ompCandidates.find((c) => c.providerId === "omp-import-env");
    assert.ok(envCandidate, JSON.stringify(payload.candidates));
    assert.equal(envCandidate.protocol, "anthropic");
    assert.equal(envCandidate.keyEnv, "OMP_IMPORT_ENV_KEY");
    assert.equal(envCandidate.hasKey, true);
    assert.equal(envCandidate.keyHint, "$OMP_IMPORT_ENV_KEY");
    const commandCandidate = ompCandidates.find((c) => c.providerId === "omp-import-command");
    assert.ok(commandCandidate, JSON.stringify(payload.candidates));
    assert.equal(commandCandidate.protocol, "openai-responses");
    assert.equal(commandCandidate.hasKey, false);
    assert.equal(commandCandidate.keyEnv, "");
    assert.equal(ompCandidates.some((c) => c.providerId === "omp-import-gemini"), false);
    const mixedCandidate = ompCandidates.find((c) => c.providerId === "OMP-Import-MixedCase");
    assert.ok(mixedCandidate, JSON.stringify(payload.candidates));
    assert.equal(mixedCandidate.label, "OMP-Import-MixedCase");
    assert.equal(mixedCandidate.protocol, "openai-responses");

    const imported = await request("/api/import", {
      method: "POST",
      body: { ids: [literal.id, envCandidate.id, mixedCandidate.id] },
    });
    assert.equal(imported.status, 200, JSON.stringify(imported.payload));
    assert.equal(imported.payload.imported.length, 3);
    const importedLiteral = imported.payload.imported.find((c) => c.providerId === "omp-import-literal");
    assert.equal(importedLiteral.label, "omp-import-literal");
    assert.equal(importedLiteral.hasKey, true);
    assert.equal(importedLiteral.modelCount, 1);
    assert.deepEqual(importedLiteral.headers, { "X-OMP": "imported" });
    const importedMixed = imported.payload.imported.find((c) => c.providerId === "omp-import-mixedcase");
    assert.equal(importedMixed.label, "OMP-Import-MixedCase");
    const importedEnv = imported.payload.imported.find((c) => c.providerId === "omp-import-env");
    assert.equal(importedEnv.keyEnv, "OMP_IMPORT_ENV_KEY");
    assert.equal(importedEnv.keyHint, "$OMP_IMPORT_ENV_KEY");
    const vault = JSON.parse(await readFile(path.join(dataDir, "credentials.json"), "utf8"));
    assert.equal(vault.keys[importedEnv.id], undefined);
  } finally {
    delete process.env.OMP_IMPORT_ENV_KEY;
  }
});

test("writes and merges ZCode provider_config.json without touching other rules", async () => {
  const connection = globalThis.openaiConnection;
  const file = path.join(home, ".zcode", "v2", "provider_config.json");
  const selections = [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }];
  const zcodeOnly = (keyMode) => [{ id: "zcode", enabled: true, options: { keyMode } }];
  const zcodeFile = (payload) => payload.plan.files.find((f) => f.targetId === "zcode");
  const ruleOf = (doc, providerId) => doc.config.providerConfigRules.providerRules.find((r) => r.providerId === providerId);
  // 预览会把所有 apiKey 打码；只有 mock-provider 的密钥需要解回来做逐字段断言，
  // 其他提供商的密钥位置用占位符对比，正好证明“原样保留、没被改动”。
  const unmask = (content) => JSON.parse(content.replaceAll("••••••••••••", "test-key"));

  // ZCode 还没初始化过：直接创建个人配置，文件里只能有 ZCode 认识的字段。
  const created = await plan({ selections, targets: zcodeOnly("literal") });
  assert.equal(created.status, 200, JSON.stringify(created.payload));
  assert.equal(created.payload.plan.files.filter((f) => f.targetId === "zcode").length, 1);
  assert.equal(zcodeFile(created.payload).path, file);
  assert.equal(zcodeFile(created.payload).status, "new");
  assert.ok(!zcodeFile(created.payload).contentMasked.includes("test-key"));
  const fresh = unmask(zcodeFile(created.payload).contentMasked);
  assert.deepEqual(fresh, {
    schemaVersion: 1,
    config: {
      providerOrder: ["mock-provider"],
      providerConfigRules: {
        providerRules: [
          {
            providerId: "mock-provider",
            providerName: "Mock Provider",
            config: {
              group: "standard-personal",
              access: { type: "api-key", apiKey: "test-key" },
              api: { type: "openai-chat-completions", baseUrl: `${mock.url}/v1` },
              personalModelIds: ["mock-vision-1"],
              modelOrder: ["mock-vision-1"],
            },
          },
        ],
      },
      modelConfigRules: {
        providerModelRules: [
          {
            modelId: "mock-vision-1",
            config: {
              properties: {
                contextWindow: 200000,
                inputFormat: { supportsImage: true },
              },
              optionSpecs: { maxOutputTokens: { max: 32000 } },
            },
            providerId: "mock-provider",
          },
        ],
        manualProviderModelRules: [],
      },
    },
  });

  const apply = await request("/api/apply", { method: "POST", body: { planId: created.payload.plan.id, backup: true } });
  assert.equal(apply.status, 200, JSON.stringify(apply.payload));
  assert.deepEqual(JSON.parse(await readFile(file, "utf8")), fresh);

  // ZCode 自己写出的配置里可能还有别的提供商、模型规则和默认模型：自定义条目按本次选择替换，官方条目保留。
  const existing = {
    schemaVersion: 1,
    config: {
      providerOrder: ["old-provider"],
      providerConfigRules: {
        providerRules: [
          {
            providerId: "builtin:zai",
            templateId: "builtin:zai",
            config: { access: { type: "api-key", apiKey: "zai-override-key" } },
          },
          {
            providerId: "old-provider",
            providerName: "Old Provider",
            config: {
              group: "standard-personal",
              access: { type: "api-key", apiKey: "old-key" },
              api: { type: "openai-chat-completions", baseUrl: "https://old.example/v1" },
              personalModelIds: ["old-model"],
              modelOrder: ["old-model"],
            },
          },
        ],
      },
      modelConfigRules: {
        providerModelRules: [
          { providerId: "old-provider", modelId: "old-model", config: { properties: { contextWindow: 64000 } } },
        ],
        manualProviderModelRules: [],
      },
      defaultModelSelection: { providerId: "old-provider", modelId: "old-model" },
    },
  };
  await writeFile(file, JSON.stringify(existing, null, 2), "utf8");

  const merged = await plan({ selections, targets: zcodeOnly("literal") });
  assert.equal(merged.status, 200, JSON.stringify(merged.payload));
  assert.equal(zcodeFile(merged.payload).status, "update");
  const mergedDoc = unmask(zcodeFile(merged.payload).contentMasked);
  assert.deepEqual(mergedDoc.config.providerOrder, ["mock-provider"]);
  const rules = mergedDoc.config.providerConfigRules.providerRules;
  const [builtinRule, mockRule] = rules;
  // 官方内置模板覆盖规则保留；未选中的自定义提供商被移除。
  assert.deepEqual(builtinRule, {
    providerId: "builtin:zai",
    templateId: "builtin:zai",
    config: { access: { type: "api-key", apiKey: "test-key" } },
  });
  assert.equal(rules.some((rule) => rule.providerId === "old-provider"), false);
  assert.deepEqual(mockRule, ruleOf(fresh, "mock-provider"));
  assert.deepEqual(mergedDoc.config.modelConfigRules.providerModelRules, [
    fresh.config.modelConfigRules.providerModelRules[0],
  ]);
  assert.deepEqual(mergedDoc.config.modelConfigRules.manualProviderModelRules, []);
  assert.deepEqual(mergedDoc.config.defaultModelSelection, existing.config.defaultModelSelection);

  // 用户在 ZCode 里加过的请求头、停用与隐藏状态都要保留，并把可能导致“看不到模型”的状态提醒出来。
  const tuned = structuredClone(mergedDoc);
  Object.assign(ruleOf(tuned, "mock-provider").config.api, { headers: { "x-custom": "kept" } });
  Object.assign(ruleOf(tuned, "mock-provider"), { enabled: false });
  ruleOf(tuned, "mock-provider").config.visibility = "hidden";
  // 模型规则里由用户在 ZCode 设置的其他 Smart 配置字段必须保留。
  const tunedModelRule = tuned.config.modelConfigRules.providerModelRules.find((r) => r.providerId === "mock-provider");
  tunedModelRule.config.properties.inputFormat = { supportsImage: true };
  tunedModelRule.config.optionSpecs.reasoningLevel = { values: ["off", "high"], map: "{}" };
  await writeFile(file, JSON.stringify(tuned, null, 2), "utf8");
  const retuned = await plan({ selections, targets: zcodeOnly("literal") });
  assert.equal(retuned.status, 200, JSON.stringify(retuned.payload));
  const retunedRule = ruleOf(unmask(zcodeFile(retuned.payload).contentMasked), "mock-provider");
  assert.deepEqual(retunedRule.config.api.headers, { "x-custom": "kept" });
  assert.equal(retunedRule.enabled, false);
  assert.equal(retunedRule.config.visibility, "hidden");
  const retunedDoc = unmask(zcodeFile(retuned.payload).contentMasked);
  const retunedModelRule = retunedDoc.config.modelConfigRules.providerModelRules.find((r) => r.providerId === "mock-provider");
  assert.deepEqual(retunedModelRule.config.properties, {
    contextWindow: 200000,
    inputFormat: { supportsImage: true },
  });
  assert.deepEqual(retunedModelRule.config.optionSpecs, {
    reasoningLevel: { values: ["off", "high"], map: "{}" },
    maxOutputTokens: { max: 32000 },
  });
  const retunedTarget = retuned.payload.plan.targets.find((t) => t.id === "zcode");
  assert.ok(retunedTarget.warnings.some((w) => w.includes("enabled: false")), JSON.stringify(retunedTarget.warnings));
  assert.ok(retunedTarget.warnings.some((w) => w.includes("visibility: hidden")), JSON.stringify(retunedTarget.warnings));

  // ZCode 不支持环境变量引用：请求 env 时回退为不写密钥，而不是静默写明文。
  // 不写密钥时只保留 access.type，与 ZCode 自己的写法一致。
  for (const keyMode of ["none", "env"]) {
    const result = await plan({ selections, targets: zcodeOnly(keyMode) });
    assert.equal(result.status, 200, JSON.stringify(result.payload));
    const content = zcodeFile(result.payload).contentMasked;
    assert.ok(!content.includes("test-key"));
    assert.deepEqual(ruleOf(JSON.parse(content), "mock-provider").config.access, { type: "api-key" });
  }

  // 内容一致后再次规划应标记为 unchanged。
  await writeFile(file, `${JSON.stringify(mergedDoc, null, 2)}\n`, "utf8");
  const replan = await plan({ selections, targets: zcodeOnly("literal") });
  assert.equal(zcodeFile(replan.payload).status, "unchanged");

  // 手动配置（Smart 关闭）优先：同一模型不能同时出现在两个规则列表。
  const manual = structuredClone(mergedDoc);
  manual.config.modelConfigRules.manualProviderModelRules.push({
    providerId: "mock-provider",
    modelId: "mock-vision-1",
    config: {
      properties: {
        contextWindow: 123456,
        supportsJsonSchemaOutput: false,
        supportsNativeWebSearch: false,
        inputFormat: { supportsImage: true, supportsVideo: false, supportsPdf: false },
      },
      optionSpecs: {
        reasoningLevel: { values: ["off", "high"], map: "{}" },
        maxOutputTokens: { max: 12345 },
      },
    },
  });
  await writeFile(file, JSON.stringify(manual, null, 2), "utf8");
  const manualPlan = await plan({ selections, targets: zcodeOnly("literal") });
  assert.equal(manualPlan.status, 200, JSON.stringify(manualPlan.payload));
  const manualDoc = unmask(zcodeFile(manualPlan.payload).contentMasked);
  assert.equal(
    manualDoc.config.modelConfigRules.providerModelRules.some((r) => r.providerId === "mock-provider"),
    false,
  );
  assert.deepEqual(
    manualDoc.config.modelConfigRules.manualProviderModelRules,
    manual.config.modelConfigRules.manualProviderModelRules,
  );
  assert.ok(
    manualPlan.payload.plan.targets
      .find((t) => t.id === "zcode")
      .warnings.some((w) => w.includes("manualProviderModelRules")),
    JSON.stringify(manualPlan.payload.plan.targets),
  );
});

test("ZCode clears a stale output cap when none is configured", async () => {
  const connection = await createConnection({
    label: "Mock ZCode No Output",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_ZCODE_NO_OUTPUT_API_KEY",
  });
  await discover(connection);
  const overrides = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: {
      overrides: {
        "mock-text-1": { maxOutput: null },
        "mock-vision-1": { maxOutput: null },
        "flat-a": { contextWindow: null, maxOutput: null },
      },
    },
  });
  assert.equal(overrides.status, 200, JSON.stringify(overrides.payload));

  const file = path.join(home, ".zcode", "v2", "provider_config.json");
  await mkdir(path.dirname(file), { recursive: true });
  const keepReasoning = { values: ["off", "high"], map: "{}" };
  await writeFile(
    file,
    JSON.stringify({
      schemaVersion: 1,
      config: {
        modelConfigRules: {
          providerModelRules: [
            {
              providerId: connection.providerId,
              modelId: "mock-text-1",
              config: {
                properties: { contextWindow: 999999 },
                optionSpecs: { reasoningLevel: keepReasoning, maxOutputTokens: { max: 100004 } },
              },
            },
            {
              providerId: connection.providerId,
              modelId: "mock-vision-1",
              config: {
                properties: { contextWindow: 999999 },
                optionSpecs: { maxOutputTokens: { max: 100004 } },
              },
            },
            {
              providerId: connection.providerId,
              modelId: "flat-a",
              config: { optionSpecs: { maxOutputTokens: { max: 100004 } } },
            },
          ],
          manualProviderModelRules: [],
        },
      },
    }, null, 2),
    "utf8",
  );

  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1", "mock-vision-1", "flat-a"] }],
    limits: { maxOutput: 0 },
    targets: [{ id: "zcode", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const doc = JSON.parse(result.payload.plan.files.find((f) => f.targetId === "zcode").contentMasked);
  const rules = doc.config.modelConfigRules.providerModelRules;
  const byModel = (id) => rules.find((r) => r.modelId === id);

  // 上下文仍按提供商原值覆盖，旧的输出上限被清掉，其他 Smart 字段保留。
  const textRule = byModel("mock-text-1");
  assert.equal(textRule.config.properties.contextWindow, 128000);
  assert.deepEqual(textRule.config.optionSpecs, { reasoningLevel: keepReasoning });

  // 没有其他 optionSpecs 字段时整个 optionSpecs 被移除。
  const visionRule = byModel("mock-vision-1");
  assert.equal(visionRule.config.properties.contextWindow, 200000);
  assert.equal("optionSpecs" in visionRule.config, false);

  // 上下文和输出都没有时，整条模型规则被移除，交给 ZCode 推荐值。
  assert.equal(byModel("flat-a"), undefined);
});

test("ZCode exports provider-declared image support and reasoning levels", async () => {
  const connection = await createConnection({
    label: "Mock Caps",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/caps/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_CAPS_API_KEY",
  });
  const discovered = await discover(connection);
  assert.equal(discovered.count, 2);
  const all = discovered.connection.models.find((m) => m.id === "caps-all");
  assert.equal(all.vision, true);
  assert.equal(all.video, undefined);
  assert.equal(all.pdf, undefined);
  assert.equal(all.tools, true);
  assert.deepEqual(all.modalities.input, ["text", "image", "video", "file"]);
  assert.equal(all.structuredOutput, undefined);
  assert.equal(all.webSearch, undefined);
  assert.deepEqual(all.reasoningEfforts, ["low", "high"]);

  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["caps-all", "caps-text"] }],
    limits: { maxOutput: 0 },
    targets: [{ id: "zcode", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const doc = JSON.parse(result.payload.plan.files.find((f) => f.targetId === "zcode").contentMasked);
  const rules = doc.config.modelConfigRules.providerModelRules;
  const byModel = (id) => rules.find((r) => r.modelId === id);

  const allRule = byModel("caps-all");
  assert.deepEqual(allRule.config.properties, {
    contextWindow: 128000,
    inputFormat: { supportsImage: true },
  });
  assert.deepEqual(allRule.config.optionSpecs, {
    maxOutputTokens: { max: 16000 },
    reasoningLevel: { values: ["low", "high"], map: '{"reasoning_effort": reasoningLevel}' },
  });

  // 提供商明确给出纯文本模态时，图片输入写 false。
  const textRule = byModel("caps-text");
  assert.deepEqual(textRule.config.properties, {
    contextWindow: 64000,
    inputFormat: { supportsImage: false },
  });
  assert.equal("optionSpecs" in textRule.config, false);

  // 新能力字段必须平铺写入内部配置，重启后还能重新读取。
  const saved = JSON.parse(await readFile(path.join(dataDir, "modelport.json"), "utf8"));
  const savedModel = saved.providers
    .find((p) => p.id === connection.providerId)
    .models.find((m) => m.id === "caps-all");
  assert.equal(savedModel.structuredOutput, undefined);
  assert.equal(savedModel.webSearch, undefined);
  assert.equal(savedModel.video, undefined);
  assert.equal(savedModel.pdf, undefined);
  assert.equal(savedModel.tools, true);
  assert.deepEqual(savedModel.input, ["text", "image", "video", "file"]);
  assert.deepEqual(savedModel.reasoningEfforts, ["low", "high"]);
  assert.equal("capabilities" in savedModel, false);
  assert.equal("modalities" in savedModel, false);
});

test("parses DeepSeek-style effort levels", async () => {
  const connection = await createConnection({
    label: "Mock DeepSeek",
    protocol: "openai-responses",
    baseUrl: `${mock.url}/deepseek/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_DEEPSEEK_API_KEY",
  });
  const discovered = await discover(connection);
  assert.equal(discovered.count, 2);
  const flash = discovered.connection.models.find((m) => m.id === "ds-flash");
  assert.equal(flash.contextWindow, 1048576);
  assert.equal(flash.maxOutput, 393216);
  assert.equal(flash.vision, true);
  assert.equal(flash.video, undefined);
  assert.equal(flash.pdf, undefined);
  assert.equal(flash.reasoning, true);
  assert.deepEqual(flash.reasoningEfforts, ["low", "high", "max"]);
  const pro = discovered.connection.models.find((m) => m.id === "ds-pro");
  assert.equal(pro.vision, false);
  assert.equal(pro.reasoning, true);
  assert.deepEqual(pro.reasoningEfforts, ["low", "high", "max"]);

  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["ds-flash", "ds-pro"] }],
    limits: { maxOutput: 0 },
    targets: [{ id: "zcode", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const doc = JSON.parse(result.payload.plan.files.find((f) => f.targetId === "zcode").contentMasked);
  const rule = doc.config.modelConfigRules.providerModelRules.find((r) => r.modelId === "ds-flash");
  assert.deepEqual(rule.config.properties, {
    contextWindow: 1048576,
    inputFormat: { supportsImage: true },
  });
  assert.deepEqual(rule.config.optionSpecs, {
    maxOutputTokens: { max: 393216 },
    reasoningLevel: { values: ["low", "high", "max"], map: '{"reasoning": {"effort": reasoningLevel}}' },
  });
});

test("refuses to rewrite a ZCode config with an unsupported schemaVersion", async () => {
  const connection = globalThis.openaiConnection;
  const file = path.join(home, ".zcode", "v2", "provider_config.json");
  const future = `${JSON.stringify(
    { schemaVersion: 2, config: { providerConfigRules: { providerRules: [] } } },
    null,
    2,
  )}\n`;
  await writeFile(file, future, "utf8");
  const selections = [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }];

  // 其他目标照常生成；ZCode 这个目标失败并说明原因。
  const mixed = await plan({
    selections,
    targets: [
      { id: "opencode", enabled: true, options: {} },
      { id: "zcode", enabled: true, options: { keyMode: "literal" } },
    ],
  });
  assert.equal(mixed.status, 200, JSON.stringify(mixed.payload));
  const zcodeTarget = mixed.payload.plan.targets.find((t) => t.id === "zcode");
  assert.equal(zcodeTarget.ok, false);
  assert.ok(zcodeTarget.error.includes("schemaVersion"), zcodeTarget.error);
  assert.equal(mixed.payload.plan.files.some((f) => f.targetId === "zcode"), false);

  // 只选 ZCode 时不生成任何文件，磁盘上的原文件保持原样。
  const refused = await plan({ selections, targets: [{ id: "zcode", enabled: true, options: { keyMode: "literal" } }] });
  assert.equal(refused.status, 400, JSON.stringify(refused.payload));
  assert.equal(refused.payload.error.code, "no_writable_targets");
  assert.equal(await readFile(file, "utf8"), future);
});

test("import scan reads ZCode provider rules without exposing keys", async () => {
  const file = path.join(home, ".zcode", "v2", "provider_config.json");
  await writeFile(
    file,
    JSON.stringify({
      schemaVersion: 1,
      config: {
        providerOrder: ["zcode-anthropic"],
        providerConfigRules: {
          providerRules: [
            {
              providerId: "zcode-anthropic",
              providerName: "ZCode Anthropic",
              config: {
                group: "standard-personal",
                access: { type: "api-key", apiKey: "zcode-literal-key" },
                api: { type: "anthropic-messages", baseUrl: "https://zcode-anthropic.example" },
                personalModelIds: ["glm-5.2", "glm-5.1"],
                modelOrder: ["glm-5.2", "glm-5.1"],
              },
            },
            // 内置模板的覆盖规则与官方套餐不是自定义提供商，不应被导入。
            {
              providerId: "builtin:zai",
              templateId: "builtin:zai",
              config: { access: { type: "api-key", apiKey: "zai-override-key" } },
            },
            {
              providerId: "bigmodel-coding-plan",
              providerName: "BigModel Coding Plan",
              config: {
                group: "bigmodel-family",
                access: { type: "zhipu-coding-plan-api-key", apiKey: "plan-key" },
                api: { type: "anthropic-messages", baseUrl: "https://open.bigmodel.cn/api/anthropic" },
              },
            },
          ],
        },
        modelConfigRules: { providerModelRules: [], manualProviderModelRules: [] },
      },
    }, null, 2),
    "utf8",
  );

  const { status, payload } = await request("/api/import/scan");
  assert.equal(status, 200, JSON.stringify(payload));
  const zcodeCandidates = payload.candidates.filter((c) => c.source === "zcode");
  assert.equal(zcodeCandidates.length, 1, JSON.stringify(zcodeCandidates));
  const [candidate] = zcodeCandidates;
  assert.equal(candidate.label, "ZCode Anthropic");
  assert.equal(candidate.providerId, "zcode-anthropic");
  assert.equal(candidate.protocol, "anthropic");
  assert.equal(candidate.baseUrl, "https://zcode-anthropic.example");
  assert.equal(candidate.keyHint, "zcod…-key");
  assert.ok(!("apiKey" in candidate));
  assert.deepEqual(candidate.models.map((m) => m.id), ["glm-5.2", "glm-5.1"]);

  const imported = await request("/api/import", { method: "POST", body: { ids: [candidate.id] } });
  assert.equal(imported.status, 200, JSON.stringify(imported.payload));
  assert.equal(imported.payload.imported.length, 1);
  assert.equal(imported.payload.imported[0].label, "ZCode Anthropic");
  assert.equal(imported.payload.imported[0].modelCount, 2);
});

test("providers can be edited after creation", async () => {
  const connection = globalThis.openaiConnection;
  const result = await request(`/api/connections/${connection.id}`, {
    method: "PATCH",
    body: { label: "Mock Provider Renamed" },
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  assert.equal(result.payload.connection.label, "Mock Provider Renamed");
  assert.equal(result.payload.connection.models.length, 10);

  const state = await request("/api/state");
  const updated = state.payload.connections.find((c) => c.id === connection.id);
  assert.equal(updated.label, "Mock Provider Renamed");
  assert.equal(updated.models.length, 10);

  const restore = await request(`/api/connections/${connection.id}`, {
    method: "PATCH",
    body: { label: "Mock Provider" },
  });
  assert.equal(restore.status, 200);
  assert.equal(restore.payload.connection.label, "Mock Provider");
});

test("changing a provider endpoint clears discovered models", async () => {
  const connection = globalThis.openaiConnection;
  const result = await request(`/api/connections/${connection.id}`, {
    method: "PATCH",
    body: { baseUrl: `${mock.url}/v2` },
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  assert.equal(result.payload.connection.models.length, 0);
  assert.equal(result.payload.connection.baseUrl, `${mock.url}/v2`);

  const restored = await request(`/api/connections/${connection.id}`, {
    method: "PATCH",
    body: { baseUrl: `${mock.url}/v1` },
  });
  assert.equal(restored.status, 200);
  const rediscovered = await discover(restored.payload.connection);
  assert.equal(rediscovered.count, 10);
});

test("preserves existing framework settings in OpenCode config", async () => {
  const connection = globalThis.openaiConnection;
  const file = path.join(home, ".config", "opencode", "opencode.json");
  const existing = JSON.parse(await readFile(file, "utf8"));
  existing.model = "existing/keep-me";
  existing.theme = "tokyonight";
  await writeFile(file, `${JSON.stringify(existing, null, 2)}\n`, "utf8");

  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    targets: [{ id: "opencode", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const apply = await request("/api/apply", { method: "POST", body: { planId: planResult.payload.plan.id, backup: true } });
  assert.equal(apply.status, 200);
  const parsed = JSON.parse(await readFile(file, "utf8"));
  assert.equal(parsed.model, "existing/keep-me");
  assert.equal(parsed.theme, "tokyonight");
});

test("export removes unselected models from every target", async () => {
  const connection = globalThis.openaiConnection;
  const opencodeFile = path.join(home, ".config", "opencode", "opencode.json");
  const piFile = path.join(home, ".pi", "agent", "models.json");
  await writeFile(
    opencodeFile,
    JSON.stringify({
      $schema: "https://opencode.ai/config.json",
      model: "keep/this",
      providers: {
        "mock-provider": { models: { "old-model": { modelID: "old-model" }, "flat-a": { modelID: "flat-a" } } },
        "other-provider": { models: { "other-model": { modelID: "other-model" } } },
      },
    }, null, 2),
    "utf8",
  );
  await writeFile(
    piFile,
    JSON.stringify({
      providers: {
        "mock-provider": { models: [{ id: "old-model" }, { id: "flat-a" }] },
        "other-provider": { models: [{ id: "other-model" }] },
      },
    }, null, 2),
    "utf8",
  );

  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    targets: [
      { id: "opencode", enabled: true, options: { keyMode: "none" } },
      { id: "pi", enabled: true, options: { keyMode: "none" } },
    ],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const files = result.payload.plan.files;
  const opencode = JSON.parse(files.find((f) => f.targetId === "opencode").contentMasked);
  const opencodeText = files.find((f) => f.targetId === "opencode").contentMasked;
  const pi = JSON.parse(files.find((f) => f.targetId === "pi").contentMasked);
  assert.deepEqual(Object.keys(opencode.providers["mock-provider"].models), ["mock-vision-1"]);
  assert.doesNotMatch(opencodeText, /"other-provider"/);
  assert.equal(opencode.model, "keep/this");
  assert.deepEqual(pi.providers["mock-provider"].models.map((m) => m.id), ["mock-vision-1"]);
  assert.equal(pi.providers["other-provider"], undefined);

  const apply = await request("/api/apply", { method: "POST", body: { planId: result.payload.plan.id, backup: true } });
  assert.equal(apply.status, 200, JSON.stringify(apply.payload));
  const appliedOpenCode = JSON.parse(await readFile(opencodeFile, "utf8"));
  const appliedPi = JSON.parse(await readFile(piFile, "utf8"));
  assert.deepEqual(Object.keys(appliedOpenCode.providers["mock-provider"].models), ["mock-vision-1"]);
  assert.equal(appliedOpenCode.providers["other-provider"], undefined);
  assert.deepEqual(appliedPi.providers["mock-provider"].models.map((m) => m.id), ["mock-vision-1"]);
  assert.equal(appliedPi.providers["other-provider"], undefined);
});

test("caps max output and writes provider context as-is", async () => {
  const connection = globalThis.openaiConnection;
  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    default: { connectionId: connection.id, modelId: "mock-vision-1" },
    limits: { maxOutput: 30000 },
    targets: [
      { id: "opencode", enabled: true, options: { writeDefault: true, keyMode: "none" } },
      { id: "pi", enabled: true, options: { writeDefault: true, keyMode: "none" } },
      { id: "dsh", enabled: true, options: { keyMode: "none" } },
    ],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const files = result.payload.plan.files;
  const opencode = JSON.parse(files.find((f) => f.targetId === "opencode").contentMasked);
  assert.deepEqual(opencode.providers["mock-provider"].models["mock-vision-1"].limit, {
    context: 200000,
    output: 30000,
  });
  const pi = JSON.parse(files.find((f) => f.targetId === "pi").contentMasked);
  const piModel = pi.providers["mock-provider"].models.find((m) => m.id === "mock-vision-1");
  assert.equal(piModel.contextWindow, 200000);
  assert.equal(piModel.maxTokens, 30000);
  const dsh = files.find((f) => f.targetId === "dsh").contentMasked;
  assert.match(dsh, /contextWindow: 200000/);
  assert.match(dsh, /maxTokens: 30000/);
});

test("caps context and output across all adapters", async () => {
  const connection = globalThis.openaiConnection;
  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    limits: { maxContext: 131072, maxOutput: 30000 },
    targets: [
      { id: "opencode", enabled: true, options: { keyMode: "none" } },
      { id: "mimo", enabled: true, options: { keyMode: "none" } },
      { id: "pi", enabled: true, options: { keyMode: "none" } },
      { id: "omp", enabled: true, options: { keyMode: "none" } },
      { id: "dsh", enabled: true, options: { keyMode: "none" } },
      { id: "zcode", enabled: true, options: { keyMode: "none" } },
    ],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const files = result.payload.plan.files;
  const file = (targetId) => files.find((f) => f.targetId === targetId);

  const opencodeFile = file("opencode");
  const opencode = JSON.parse(opencodeFile.contentMasked);
  assert.deepEqual(opencode.providers["mock-provider"].models["mock-vision-1"].limit, {
    context: 131072,
    output: 30000,
  });
  assert.ok(opencodeFile.warnings.some((w) => w.includes("最大上下文上限 131072")));
  assert.ok(opencodeFile.warnings.some((w) => w.includes("最大输出上限 30000")));

  const mimo = JSON.parse(file("mimo").contentMasked);
  assert.deepEqual(mimo.provider["mock-provider"].models["mock-vision-1"].limit, {
    context: 131072,
    output: 30000,
  });

  const pi = JSON.parse(file("pi").contentMasked);
  const piModel = pi.providers["mock-provider"].models.find((m) => m.id === "mock-vision-1");
  assert.equal(piModel.contextWindow, 131072);
  assert.equal(piModel.maxTokens, 30000);
  assert.ok(file("pi").warnings.some((w) => w.includes("最大上下文上限 131072")));

  const ompFile = file("omp");
  const omp = parseYaml(ompFile.contentMasked, { label: "omp" }).value;
  const ompModel = omp.providers["Mock Provider"].models.find((m) => m.id === "mock-vision-1");
  assert.equal(ompModel.contextWindow, 131072);
  assert.equal(ompModel.maxTokens, 30000);
  assert.ok(ompFile.warnings.some((w) => w.includes("最大上下文上限 131072")));
  assert.ok(ompFile.warnings.some((w) => w.includes("最大输出上限 30000")));

  const dsh = file("dsh").contentMasked;
  assert.match(dsh, /contextWindow: 131072/);
  assert.match(dsh, /maxTokens: 30000/);
  assert.ok(file("dsh").warnings.some((w) => w.includes("最大上下文上限 131072")));

  const zcode = JSON.parse(file("zcode").contentMasked);
  const zcodeModel = zcode.config.modelConfigRules.providerModelRules.find(
    (r) => r.providerId === "mock-provider" && r.modelId === "mock-vision-1",
  );
  assert.equal(zcodeModel.config.properties.contextWindow, 131072);
  assert.equal(zcodeModel.config.optionSpecs.maxOutputTokens.max, 30000);
  assert.ok(file("zcode").warnings.some((w) => w.includes("最大上下文上限 131072")));
});

test("env key mode writes environment references instead of secrets", async () => {
  const connection = globalThis.openaiConnection;
  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    default: { connectionId: connection.id, modelId: "mock-text-1" },
    targets: [
      { id: "opencode", enabled: true, options: { writeDefault: true, keyMode: "env" } },
      { id: "pi", enabled: true, options: { writeDefault: true, keyMode: "env" } },
    ],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const files = planResult.payload.plan.files;
  const opencode = files.find((f) => f.targetId === "opencode");
  const pi = files.find((f) => f.targetId === "pi");
  assert.match(opencode.contentMasked, /\{env:MOCK_PROVIDER_API_KEY\}/);
  assert.match(pi.contentMasked, /\$MOCK_PROVIDER_API_KEY/);
  for (const file of files) assert.ok(!file.contentMasked.includes("test-key"));
});

test("backs up and restores a changed config", async () => {
  const connection = globalThis.openaiConnection;
  const overrides = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { contextWindow: 64000 } } },
  });
  assert.equal(overrides.status, 200);

  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    default: { connectionId: connection.id, modelId: "mock-text-1" },
    targets: [
      { id: "opencode", enabled: true, options: { writeDefault: true, keyMode: "literal" } },
      { id: "pi", enabled: true, options: { writeDefault: true, keyMode: "literal" } },
    ],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const apply = await request("/api/apply", {
    method: "POST",
    body: { planId: planResult.payload.plan.id, backup: true },
  });
  assert.equal(apply.status, 200);
  const backups = await request("/api/backups");
  assert.ok(backups.payload.backups.length >= 2, JSON.stringify(backups.payload));
  const latest = backups.payload.backups[0];
  assert.ok(latest.backupPath);

  const restore = await request(`/api/backups/${latest.id}/restore`, { method: "POST", body: {} });
  assert.equal(restore.status, 200, JSON.stringify(restore.payload));
  const restoredText = await readFile(latest.originalPath, "utf8");
  assert.ok(restoredText.length > 0);
});

test("clearing backups removes files and records", async () => {
  const before = await request("/api/backups");
  assert.ok(before.payload.backups.length > 0, "precondition: backups exist");

  const clear = await request("/api/backups", { method: "DELETE", body: {} });
  assert.equal(clear.status, 200, JSON.stringify(clear.payload));
  assert.equal(clear.payload.removed, before.payload.backups.length);

  const after = await request("/api/backups");
  assert.equal(after.payload.backups.length, 0);
  for (const record of before.payload.backups) {
    assert.equal(existsSync(record.backupPath), false, record.backupPath);
  }
  const state = await request("/api/state");
  assert.equal(state.payload.backups.count, 0);
});

test("writes a DSH profile patch and preserves other entries", async () => {
  const connection = await createConnection({
    label: "Mock Responses",
    protocol: "openai-responses",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_RESPONSES_API_KEY",
  });
  const discovered = await discover(connection);
  assert.ok(discovered.count >= 10);

  const profileDir = path.join(home, ".dsh", "profiles", "desktop");
  await mkdir(profileDir, { recursive: true });
  await writeFile(
    path.join(profileDir, "cordis.patch.yml"),
    `# keep me
- id: ui-theme
  name: "@deepseek-ai/dsh-client-ui-theme"
  config:
    preference: dark
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      existing:
        displayName: Existing
        api: openai-completions
        baseURL: https://existing.example/v1
        models:
          - id: existing-model
            contextWindow: 1000
`,
    "utf8",
  );

  const planResult = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    limits: { maxOutput: 30000, contextMode: "input", contextIncludesOutput: true },
    targets: [{ id: "dsh", enabled: true, options: { keyMode: "env" } }],
  });
  assert.equal(planResult.status, 200, JSON.stringify(planResult.payload));
  const planData = planResult.payload.plan;
  assert.equal(planData.files.length, 1);
  const file = planData.files[0];
  assert.equal(file.path, path.join(profileDir, "cordis.patch.yml"));
  assert.match(file.contentMasked, /# keep me/);
  assert.match(file.contentMasked, /ui-theme/);
  assert.doesNotMatch(file.contentMasked, /existing:/);
  assert.doesNotMatch(file.contentMasked, /existing-model/);
  assert.match(file.contentMasked, /mock-responses:/);
  assert.match(file.contentMasked, /api: openai-responses/);
  assert.match(file.contentMasked, /apiKeyEnv: MOCK_RESPONSES_API_KEY/);
  assert.match(file.contentMasked, /contextWindow: 200000/);
  assert.match(file.contentMasked, /maxTokens: 30000/);
  assert.match(file.contentMasked, /- image/);
  assert.ok(!file.contentMasked.includes("test-key"));

  const apply = await request("/api/apply", { method: "POST", body: { planId: planData.id, backup: true } });
  assert.equal(apply.status, 200);
  const content = await readFile(path.join(profileDir, "cordis.patch.yml"), "utf8");
  assert.match(content, /# keep me/);
  assert.doesNotMatch(content, /existing:/);
  assert.doesNotMatch(content, /existing-model/);
  assert.match(content, /mock-responses:/);
  assert.equal(content.match(/name: "@deepseek-ai\/dsh-llm-pi-ai"/g).length, 1);
});

test("DSH omits the credential reference in none mode", async () => {
  const connection = globalThis.openaiConnection;
  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    targets: [{ id: "dsh", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const content = result.payload.plan.files[0].contentMasked;
  const block = content.slice(content.indexOf("mock-provider:"));
  const head = block.slice(0, block.indexOf("models:"));
  assert.doesNotMatch(head, /apiKeyEnv/);
});

test("DSH omits capacities the provider did not declare", async () => {
  const connection = await createConnection({
    label: "Mock No Output",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    keyEnv: "MOCK_NO_OUTPUT_API_KEY",
  });
  await discover(connection);
  const overrides = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { contextWindow: null, maxOutput: null } } },
  });
  assert.equal(overrides.status, 200, JSON.stringify(overrides.payload));

  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    limits: { maxOutput: 0 },
    targets: [{ id: "dsh", enabled: true, options: { keyMode: "none" } }],
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const content = result.payload.plan.files.find((f) => f.targetId === "dsh").contentMasked;
  assert.match(content, /mock-text-1/);
  assert.doesNotMatch(content, /undefined/);
  assert.doesNotMatch(content, /contextWindow:/);
  assert.doesNotMatch(content, /maxTokens:/);
});

test("import scan offers existing OpenCode providers without exposing keys", async () => {
  const { status, payload } = await request("/api/import/scan");
  assert.equal(status, 200, JSON.stringify(payload));
  const candidate = payload.candidates.find((c) => c.source === "opencode" && c.label === "Mock Provider");
  assert.ok(candidate, JSON.stringify(payload.candidates));
  assert.equal(candidate.hasKey, true);
  assert.ok(candidate.keyHint);
  assert.ok(!("apiKey" in candidate));
  assert.ok(candidate.models.length >= 1);
  assert.match(candidate.protocol, /openai/);
});

test("imports a selected provider from an existing OpenCode config", async () => {
  const file = path.join(home, ".config", "opencode", "opencode.json");
  const doc = JSON.parse(await readFile(file, "utf8"));
  doc.providers["imported-provider"] = {
    name: "Imported Provider",
    package: "@opencode/ai/providers/openai-compatible",
    settings: { baseURL: "https://import.example/v1", apiKey: "import-key" },
    models: {
      "import-model": {
        modelID: "import-model",
        name: "Imported Model",
        limit: { context: 32000, output: 4096 },
        capabilities: { tools: true, input: ["text"], output: ["text"] },
      },
    },
  };
  await writeFile(file, `${JSON.stringify(doc, null, 2)}\n`, "utf8");

  const scan = await request("/api/import/scan");
  const candidate = scan.payload.candidates.find((c) => c.label === "Imported Provider");
  assert.ok(candidate, JSON.stringify(scan.payload.candidates));
  const imported = await request("/api/import", { method: "POST", body: { ids: [candidate.id] } });
  assert.equal(imported.status, 200, JSON.stringify(imported.payload));
  assert.equal(imported.payload.imported.length, 1);
  const connection = imported.payload.imported[0];
  assert.equal(connection.label, "Imported Provider");
  assert.equal(connection.hasKey, true);
  assert.equal(connection.modelCount, 1);
  assert.equal(connection.models[0].contextWindow, 32000);
  assert.equal(connection.models[0].displayName, "Imported Model");
  assert.equal(connection.models[0].tools, true);
});

test("rejects config paths outside the user home", async () => {
  const connection = globalThis.openaiConnection;
  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
    default: { connectionId: connection.id, modelId: "mock-text-1" },
    targets: [
      {
        id: "opencode",
        enabled: true,
        options: { writeDefault: true, keyMode: "literal", configPath: path.join(os.tmpdir(), "evil", "opencode.json") },
      },
    ],
  });
  assert.equal(result.status, 400, JSON.stringify(result.payload));
  assert.match(result.payload.error.message, /用户目录|路径/);
});

test("unknown connection and model inputs fail cleanly", async () => {
  const missing = await plan({
    selections: [{ connectionId: "nope", modelIds: ["x"] }],
    targets: [{ id: "opencode", enabled: true, options: {} }],
  });
  assert.equal(missing.status, 400);
  assert.match(missing.payload.error.message, /不存在/);
});

test("leaves provider-undeclared capabilities empty without name inference", async () => {
  const connection = globalThis.openaiConnection;
  const state = await request("/api/state");
  const current = state.payload.connections.find((c) => c.id === connection.id);
  const flat = current.models.find((m) => m.id === "flat-a");
  const text = current.models.find((m) => m.id === "mock-text-1");
  assert.equal(flat.contextWindow, 999999);
  assert.equal(flat.maxOutput, 32768);
  assert.equal(flat.vision, null);
  assert.equal(flat.reasoning, null);
  assert.equal(flat.tools, null);
  assert.deepEqual(flat.estimated, []);
  assert.deepEqual(flat.sources, { contextWindow: "provider", maxOutput: "provider" });
  assert.equal(text.vision, null);
  assert.equal(text.reasoning, null);
  assert.equal(text.tools, true);
  assert.equal(text.sources.tools, "provider");

  const exported = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["flat-a"] }],
    targets: [
      { id: "opencode", enabled: true, options: { keyMode: "none" } },
      { id: "pi", enabled: true, options: { keyMode: "none" } },
      { id: "dsh", enabled: true, options: { keyMode: "none" } },
    ],
  });
  assert.equal(exported.status, 200, JSON.stringify(exported.payload));
  const opencode = JSON.parse(exported.payload.plan.files.find((f) => f.targetId === "opencode").contentMasked);
  const pi = JSON.parse(exported.payload.plan.files.find((f) => f.targetId === "pi").contentMasked);
  const dsh = exported.payload.plan.files.find((f) => f.targetId === "dsh").contentMasked;
  const opencodeModel = opencode.providers["mock-provider"].models["flat-a"];
  assert.equal("tools" in opencodeModel.capabilities, false);
  assert.equal("input" in opencodeModel.capabilities, false);
  assert.equal("maxOutput" in opencodeModel.limit, false);
  const piModel = pi.providers["mock-provider"].models.find((m) => m.id === "flat-a");
  assert.equal("reasoning" in piModel, false);
  assert.equal("input" in piModel, false);
  assert.equal(piModel.maxTokens, 32768);
  assert.doesNotMatch(dsh, /maxTokens: 0/);
});

test("manual model edits are written flat into the internal config", async () => {
  const connection = globalThis.openaiConnection;
  const updated = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { vision: true, reasoning: true, tools: true } } },
  });
  assert.equal(updated.status, 200, JSON.stringify(updated.payload));

  const configFile = path.join(dataDir, "modelport.json");
  const savedDoc = JSON.parse(await readFile(configFile, "utf8"));
  const savedProvider = savedDoc.providers.find((p) => p.id === connection.providerId);
  const savedModel = savedProvider.models.find((m) => m.id === "mock-text-1");
  assert.equal(savedModel.vision, true);
  assert.equal(savedModel.reasoning, true);
  assert.equal(savedModel.tools, true);
  assert.equal("capabilities" in savedModel, false);
  assert.equal("modalities" in savedModel, false);
  assert.equal("provenance" in savedModel, false);
  assert.equal("nativeVision" in savedModel, false);
  assert.equal("discoveredAt" in savedProvider, false);

  const reloaded = await request("/api/config/reload", { method: "POST", body: {} });
  assert.equal(reloaded.status, 200, JSON.stringify(reloaded.payload));
  const after = (await request("/api/state")).payload.connections.find((c) => c.id === connection.id);
  const model = after.models.find((m) => m.id === "mock-text-1");
  assert.equal(model.vision, true);
  assert.equal(model.reasoning, true);
  assert.equal(model.tools, true);
  assert.equal(model.sources.vision, "manual");
});

test("maintains a human-readable internal config and reloads edits", async () => {
  const configFile = path.join(dataDir, "modelport.json");
  let config = JSON.parse(await readFile(configFile, "utf8"));
  assert.equal(config.$schema, "./modelport.schema.json");
  assert.equal(config.version, 2);
  assert.ok(config.providers.some((p) => p.id === "mock-provider"));
  assert.ok(!JSON.stringify(config).includes("test-key"));
  assert.ok(config.providers.find((p) => p.id === "mock-provider").models.some((m) => m.id === "mock-vision-1"));
  assert.equal(config.limits.contextMode, "input");

  const prefs = await request("/api/preferences", {
    method: "PUT",
    body: {
      selection: { "mock-provider": ["mock-vision-1"] },
      default: { provider: "mock-provider", model: "mock-vision-1" },
      agents: { opencode: { enabled: true, keyMode: "env" } },
      limits: { maxOutput: 30000, maxContext: 131072, contextMode: "input", contextIncludesOutput: true },
    },
  });
  assert.equal(prefs.status, 200, JSON.stringify(prefs.payload));
  config = JSON.parse(await readFile(configFile, "utf8"));
  assert.deepEqual(config.selection, { "mock-provider": ["mock-vision-1"] });
  assert.equal(config.defaultModel, undefined);
  assert.equal(config.agents.opencode.keyMode, "env");
  assert.equal(config.agents.opencode.writeDefault, undefined);
  assert.deepEqual(config.limits, { maxOutput: 30000, maxContext: 131072, contextMode: "input", contextIncludesOutput: true });

  config.providers.find((p) => p.id === "mock-provider").name = "Mock Provider Edited";
  config.providers.find((p) => p.id === "mock-provider").models.find((m) => m.id === "mock-vision-1").contextWindow = 65536;
  const saved = await request("/api/config", { method: "PUT", body: { text: JSON.stringify(config, null, 2) } });
  assert.equal(saved.status, 200, JSON.stringify(saved.payload));
  let state = await request("/api/state");
  let connection = state.payload.connections.find((c) => c.id === "mock-provider");
  assert.equal(connection.label, "Mock Provider Edited");
  assert.equal(connection.models.find((m) => m.id === "mock-vision-1").contextWindow, 65536);

  config.providers.find((p) => p.id === "mock-provider").name = "Mock Provider Reloaded";
  await writeFile(configFile, `${JSON.stringify(config, null, 2)}\n`, "utf8");
  const reloaded = await request("/api/config/reload", { method: "POST", body: {} });
  assert.equal(reloaded.status, 200, JSON.stringify(reloaded.payload));
  state = await request("/api/state");
  connection = state.payload.connections.find((c) => c.id === "mock-provider");
  assert.equal(connection.label, "Mock Provider Reloaded");
});

test("reasoningMode overrides provider declaration for OpenCode and Pi", async () => {
  const connection = globalThis.openaiConnection;
  const targets = [
    { id: "opencode", enabled: true, options: { keyMode: "none" } },
    { id: "pi", enabled: true, options: { keyMode: "none" } },
  ];
  const body = (reasoningMode) => ({
    selections: [{ connectionId: connection.id, modelIds: ["flat-a"] }],
    targets,
    reasoningMode,
  });

  const on = await plan(body("on"));
  assert.equal(on.status, 200, JSON.stringify(on.payload));
  const onFiles = on.payload.plan.files;
  const onOc = JSON.parse(onFiles.find((f) => f.targetId === "opencode").contentMasked);
  const onPi = JSON.parse(onFiles.find((f) => f.targetId === "pi").contentMasked);
  assert.deepEqual(onOc.providers["mock-provider"].models["flat-a"].capabilities.reasoning, { supported: true });
  assert.equal(onPi.providers["mock-provider"].models.find((m) => m.id === "flat-a").reasoning, true);

  const off = await plan(body("off"));
  assert.equal(off.status, 200, JSON.stringify(off.payload));
  const offFiles = off.payload.plan.files;
  const offOc = JSON.parse(offFiles.find((f) => f.targetId === "opencode").contentMasked);
  const offPi = JSON.parse(offFiles.find((f) => f.targetId === "pi").contentMasked);
  assert.equal("reasoning" in offOc.providers["mock-provider"].models["flat-a"].capabilities, false);
  assert.equal(offPi.providers["mock-provider"].models.find((m) => m.id === "flat-a").reasoning, false);

  const state = await request("/api/state");
  const stored = state.payload.connections.find((c) => c.id === connection.id).models.find((m) => m.id === "flat-a");
  assert.equal(stored.reasoning, null);
});

test("capability modes adjust exported capabilities without touching stored metadata", async () => {
  const connection = globalThis.openaiConnection;
  const targets = [
    { id: "opencode", enabled: true, options: { keyMode: "none" } },
    { id: "pi", enabled: true, options: { keyMode: "none" } },
    { id: "zcode", enabled: true, options: { keyMode: "none" } },
  ];
  const result = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    targets,
    capabilityModes: {
      vision: "off",
      tools: "off",
      video: "on",
      pdf: "on",
      structuredOutput: "on",
      webSearch: "on",
    },
  });
  assert.equal(result.status, 200, JSON.stringify(result.payload));
  const files = result.payload.plan.files;
  const oc = JSON.parse(files.find((f) => f.targetId === "opencode").contentMasked);
  const ocModel = oc.providers["mock-provider"].models["mock-vision-1"];
  assert.deepEqual(ocModel.capabilities.input, ["text"]);
  assert.equal(ocModel.capabilities.tools, false);
  const pi = JSON.parse(files.find((f) => f.targetId === "pi").contentMasked);
  assert.deepEqual(
    pi.providers["mock-provider"].models.find((m) => m.id === "mock-vision-1").input,
    ["text"],
  );
  const zcode = JSON.parse(files.find((f) => f.targetId === "zcode").contentMasked);
  const rule = zcode.config.modelConfigRules.providerModelRules.find((r) => r.modelId === "mock-vision-1");
  assert.equal(rule.config.properties.inputFormat.supportsImage, false);
  assert.equal(rule.config.properties.inputFormat.supportsVideo, undefined);
  assert.equal(rule.config.properties.inputFormat.supportsPdf, undefined);
  assert.equal(rule.config.properties.supportsJsonSchemaOutput, undefined);
  assert.equal(rule.config.properties.supportsNativeWebSearch, undefined);

  // 全开时生成的 properties 与 ZCode 官方模型配置结构一致。
  const beforeState = await request("/api/state");
  const currentModel = beforeState.payload.connections
    .find((c) => c.id === connection.id)
    .models.find((m) => m.id === "mock-vision-1");
  const allOn = await plan({
    selections: [{ connectionId: connection.id, modelIds: ["mock-vision-1"] }],
    targets: [{ id: "zcode", enabled: true, options: { keyMode: "none" } }],
    capabilityModes: {
      vision: "on",
      tools: "on",
      video: "on",
      pdf: "on",
    },
  });
  assert.equal(allOn.status, 200, JSON.stringify(allOn.payload));
  const allOnDoc = JSON.parse(allOn.payload.plan.files.find((f) => f.targetId === "zcode").contentMasked);
  const allOnRule = allOnDoc.config.modelConfigRules.providerModelRules.find((r) => r.modelId === "mock-vision-1");
  assert.deepEqual(allOnRule.config.properties, {
    contextWindow: currentModel.contextWindow,
    inputFormat: { supportsImage: true },
  });

  // 全局调整只作用于导出副本，不改存储的模型元数据。
  const state = await request("/api/state");
  const stored = state.payload.connections
    .find((c) => c.id === connection.id)
    .models.find((m) => m.id === "mock-vision-1");
  assert.equal(stored.vision, true);
  assert.equal(stored.structuredOutput, undefined);
  assert.equal(stored.video, undefined);
  assert.equal(stored.pdf, undefined);
});

test("DSH always disables reasoning regardless of reasoningMode", async () => {
  const connection = globalThis.openaiConnection;
  const targets = [{ id: "dsh", enabled: true, options: { keyMode: "none" } }];
  const body = (reasoningMode) => ({
    selections: [{ connectionId: connection.id, modelIds: ["flat-a", "mock-vision-1"] }],
    targets,
    reasoningMode,
  });

  for (const mode of ["follow", "on", "off"]) {
    const result = await plan(body(mode));
    assert.equal(result.status, 200, JSON.stringify(result.payload));
    const text = result.payload.plan.files.find((f) => f.targetId === "dsh").contentMasked;
    assert.equal(text.match(/reasoningEfforts: false/g)?.length, 2, `${mode}: ${text}`);
    assert.doesNotMatch(text, /reasoningEfforts: \{\}/);
  }
});

test("persists discoverPath and manual overrides across reload and can reset them", async () => {
  const connection = await createConnection({
    label: "Persist Test",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    discoverPath: "/models",
  });
  await discover(connection);
  const updated = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { contextWindow: 64000, vision: true } } },
  });
  assert.equal(updated.status, 200, JSON.stringify(updated.payload));

  const saved = JSON.parse(await readFile(path.join(dataDir, "modelport.json"), "utf8"));
  const savedProvider = saved.providers.find((p) => p.id === connection.providerId);
  assert.equal(savedProvider.discoverPath, "/models");
  assert.deepEqual(savedProvider.overrides["mock-text-1"], { contextWindow: 64000, vision: true });
  assert.ok(savedProvider.baseModels.some((m) => m.id === "mock-text-1"));

  const reloaded = await request("/api/config/reload", { method: "POST", body: {} });
  assert.equal(reloaded.status, 200, JSON.stringify(reloaded.payload));
  let state = await request("/api/state");
  let restored = state.payload.connections.find((c) => c.id === connection.id);
  assert.equal(restored.discoverPath, "/models");
  assert.deepEqual(restored.overrides["mock-text-1"], { contextWindow: 64000, vision: true });
  let model = restored.models.find((m) => m.id === "mock-text-1");
  assert.equal(model.contextWindow, 64000);
  assert.equal(model.vision, true);
  assert.equal(model.sources.vision, "manual");

  const reset = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: {} },
  });
  assert.equal(reset.status, 200, JSON.stringify(reset.payload));
  state = await request("/api/state");
  restored = state.payload.connections.find((c) => c.id === connection.id);
  model = restored.models.find((m) => m.id === "mock-text-1");
  assert.equal(model.contextWindow, 128000);
  assert.equal(model.vision, null);
});

test("importing an env-referenced key keeps the env reference without snapshotting into vault", async () => {
  const piFile = path.join(home, ".pi", "agent", "models.json");
  await mkdir(path.dirname(piFile), { recursive: true });
  let doc = { $schema: "https://pi.dev/schemas/models.schema.json", providers: {} };
  try {
    doc = JSON.parse(await readFile(piFile, "utf8"));
  } catch {
    /* start fresh */
  }
  doc.providers = doc.providers || {};
  doc.providers["env-import-test"] = {
    name: "Env Import Test",
    baseUrl: `${mock.url}/v1`,
    api: "anthropic-messages",
    apiKey: "$MODELPORT_TEST_IMPORT_KEY",
    models: [{ id: "env-model" }],
  };
  await writeFile(piFile, `${JSON.stringify(doc, null, 2)}\n`, "utf8");
  process.env.MODELPORT_TEST_IMPORT_KEY = "snapshot-secret-value";
  try {
    const scan = await request("/api/import/scan");
    assert.equal(scan.status, 200, JSON.stringify(scan.payload));
    const candidate = scan.payload.candidates.find((c) => c.providerId === "env-import-test");
    assert.ok(candidate, "candidate should be scanned");
    assert.equal(candidate.keyHint, "$MODELPORT_TEST_IMPORT_KEY");
    assert.equal(JSON.stringify(scan.payload).includes("snapshot-secret-value"), false);
    const imported = await request("/api/import", { method: "POST", body: { ids: [candidate.id] } });
    assert.equal(imported.status, 200, JSON.stringify(imported.payload));
    const connection = imported.payload.imported[0];
    assert.equal(connection.keyEnv, "MODELPORT_TEST_IMPORT_KEY");
    assert.equal(connection.keyHint, "$MODELPORT_TEST_IMPORT_KEY");
    const vault = JSON.parse(await readFile(path.join(dataDir, "credentials.json"), "utf8"));
    assert.equal(vault.keys[connection.id], undefined);
  } finally {
    delete process.env.MODELPORT_TEST_IMPORT_KEY;
  }
});

test("rejects plans when target files or provider state changed and blocks re-applying", async () => {
  const connection = await createConnection({
    label: "Stale Plan Test",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
  });
  await discover(connection);
  const staleDir = path.join(home, "stale-test");
  const staleFile = path.join(staleDir, "models.json");
  const sourceStaleFile = path.join(staleDir, "source-stale", "models.json");
  const consumedFile = path.join(staleDir, "consumed", "models.json");
  const makePlan = (configPath) =>
    plan({
      selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }],
      targets: [{ id: "pi", enabled: true, options: { keyMode: "none", configPath } }],
    });

  const filePlan = await makePlan(staleFile);
  assert.equal(filePlan.status, 200, JSON.stringify(filePlan.payload));
  await mkdir(staleDir, { recursive: true });
  await writeFile(staleFile, "external edit\n", "utf8");
  const staleApply = await request("/api/apply", {
    method: "POST",
    body: { planId: filePlan.payload.plan.id, backup: true },
  });
  assert.equal(staleApply.status, 409, JSON.stringify(staleApply.payload));
  assert.equal(staleApply.payload.error.code, "plan_stale");
  assert.equal(await readFile(staleFile, "utf8"), "external edit\n");

  const sourcePlan = await makePlan(sourceStaleFile);
  assert.equal(sourcePlan.status, 200, JSON.stringify(sourcePlan.payload));
  const changed = await request(`/api/connections/${connection.id}/overrides`, {
    method: "PUT",
    body: { overrides: { "mock-text-1": { vision: true } } },
  });
  assert.equal(changed.status, 200, JSON.stringify(changed.payload));
  const sourceStaleApply = await request("/api/apply", {
    method: "POST",
    body: { planId: sourcePlan.payload.plan.id, backup: true },
  });
  assert.equal(sourceStaleApply.status, 409, JSON.stringify(sourceStaleApply.payload));
  assert.equal(sourceStaleApply.payload.error.code, "plan_stale");
  assert.equal(existsSync(sourceStaleFile), false);

  const consumedPlan = await makePlan(consumedFile);
  assert.equal(consumedPlan.status, 200, JSON.stringify(consumedPlan.payload));
  const firstApply = await request("/api/apply", {
    method: "POST",
    body: { planId: consumedPlan.payload.plan.id, backup: true },
  });
  assert.equal(firstApply.status, 200, JSON.stringify(firstApply.payload));
  assert.ok(firstApply.payload.results.some((r) => r.applied));
  const secondApply = await request("/api/apply", {
    method: "POST",
    body: { planId: consumedPlan.payload.plan.id, backup: true },
  });
  assert.equal(secondApply.status, 409, JSON.stringify(secondApply.payload));
  assert.equal(secondApply.payload.error.code, "plan_consumed");
});

test("removed connection headers disappear on the next apply while unrelated target headers stay", async () => {
  const connection = await createConnection({
    label: "Header Ownership Test",
    protocol: "openai-chat",
    baseUrl: `${mock.url}/v1`,
    apiKey: "test-key",
    headers: { "x-auth": "old", "x-keep": "one" },
  });
  await discover(connection);
  const targetOptions = { id: "opencode", enabled: true, options: { keyMode: "none" } };
  const select = { selections: [{ connectionId: connection.id, modelIds: ["mock-text-1"] }], targets: [targetOptions] };
  const file = path.join(home, ".config", "opencode", "opencode.json");

  const firstPlan = await plan(select);
  assert.equal(firstPlan.status, 200, JSON.stringify(firstPlan.payload));
  const firstApply = await request("/api/apply", {
    method: "POST",
    body: { planId: firstPlan.payload.plan.id, backup: true },
  });
  assert.equal(firstApply.status, 200, JSON.stringify(firstApply.payload));
  let doc = JSON.parse(await readFile(file, "utf8"));
  assert.deepEqual(doc.providers[connection.providerId].headers, { "x-auth": "old", "x-keep": "one" });

  doc.providers[connection.providerId].headers["x-manual"] = "keep-me";
  await writeFile(file, `${JSON.stringify(doc, null, 2)}\n`, "utf8");

  const patched = await request(`/api/connections/${connection.id}`, {
    method: "PATCH",
    body: { headers: { "x-keep": "two" } },
  });
  assert.equal(patched.status, 200, JSON.stringify(patched.payload));

  const secondPlan = await plan(select);
  assert.equal(secondPlan.status, 200, JSON.stringify(secondPlan.payload));
  const secondApply = await request("/api/apply", {
    method: "POST",
    body: { planId: secondPlan.payload.plan.id, backup: true },
  });
  assert.equal(secondApply.status, 200, JSON.stringify(secondApply.payload));
  doc = JSON.parse(await readFile(file, "utf8"));
  assert.deepEqual(doc.providers[connection.providerId].headers, {
    "x-manual": "keep-me",
    "x-keep": "two",
  });
});
