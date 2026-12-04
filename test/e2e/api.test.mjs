import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { startMockProvider } from "../support/mock-provider.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const tempRoot = path.join(root, ".tmp", `run-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
const home = path.join(tempRoot, "home");
const dataDir = path.join(tempRoot, "data");
let mock;
let app;
let token;

async function request(pathname, { method = "GET", body, auth = true } = {}) {
  const headers = { accept: "application/json" };
  if (auth) headers["x-amc-token"] = token;
  if (body !== undefined) headers["content-type"] = "application/json";
  const response = await fetch(`${app.url}${pathname}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => null);
  return { status: response.status, payload };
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
  const { startServer } = await import("../../src/server/app.mjs");
  app = await startServer({ port: 39000 + Math.floor(Math.random() * 1500), open: false });
  token = app.token;
});

after(async () => {
  await app?.close();
  await mock?.close();
  await rm(tempRoot, { recursive: true, force: true });
});

test("bootstrap exposes four targets and provider-only metadata", async () => {
  const { status, payload } = await request("/api/state");
  assert.equal(status, 200);
  assert.equal(payload.app.name, "ModelPort");
  assert.equal(payload.targets.length, 4);
  assert.deepEqual(payload.targets.map((t) => t.id).sort(), ["dsh", "mimo", "opencode", "pi"]);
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
  assert.deepEqual(payload.protocols.map((p) => p.id), ["openai-chat", "openai-responses", "anthropic"]);
  assert.ok(payload.protocols.every((p) => p.short && p.hint));
  assert.equal(payload.catalog, undefined);
  assert.ok(payload.app.home.endsWith("home"));
  const unauth = await request("/api/state", { auth: false });
  assert.equal(unauth.status, 401);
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
  assert.equal(vision.nativeVision, true);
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
  assert.equal(model.nativeVision, null);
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

test("capability provenance survives internal config save and reload", async () => {
  const connection = globalThis.openaiConnection;
  const before = (await request("/api/state")).payload.connections.find((c) => c.id === connection.id);
  const visionBefore = before.models.find((m) => m.id === "mock-vision-1");
  const flatBefore = before.models.find((m) => m.id === "flat-a");
  assert.equal(visionBefore.sources.contextWindow, "provider");
  assert.equal(visionBefore.sources.vision, "provider");
  assert.equal(flatBefore.sources.contextWindow, "provider");
  assert.equal(flatBefore.sources.vision, undefined);

  const configFile = path.join(dataDir, "modelport.json");
  const saved = await request("/api/config", {
    method: "PUT",
    body: { text: await readFile(configFile, "utf8") },
  });
  assert.equal(saved.status, 200, JSON.stringify(saved.payload));

  let after = (await request("/api/state")).payload.connections.find((c) => c.id === connection.id);
  let vision = after.models.find((m) => m.id === "mock-vision-1");
  let flat = after.models.find((m) => m.id === "flat-a");
  assert.equal(vision.sources.contextWindow, "provider");
  assert.equal(vision.sources.vision, "provider");
  assert.equal(flat.sources.contextWindow, "provider");
  assert.equal(flat.sources.vision, undefined);

  const reloaded = await request("/api/config/reload", { method: "POST", body: {} });
  assert.equal(reloaded.status, 200, JSON.stringify(reloaded.payload));
  after = (await request("/api/state")).payload.connections.find((c) => c.id === connection.id);
  vision = after.models.find((m) => m.id === "mock-vision-1");
  flat = after.models.find((m) => m.id === "flat-a");
  assert.equal(vision.sources.contextWindow, "provider");
  assert.equal(vision.sources.vision, "provider");
  assert.equal(flat.sources.contextWindow, "provider");
  assert.equal(flat.sources.vision, undefined);
});

test("maintains a human-readable internal config and reloads edits", async () => {
  const configFile = path.join(dataDir, "modelport.json");
  let config = JSON.parse(await readFile(configFile, "utf8"));
  assert.equal(config.$schema, "./modelport.schema.json");
  assert.equal(config.version, 1);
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
      limits: { maxOutput: 30000, contextMode: "input", contextIncludesOutput: true },
    },
  });
  assert.equal(prefs.status, 200, JSON.stringify(prefs.payload));
  config = JSON.parse(await readFile(configFile, "utf8"));
  assert.deepEqual(config.selection, { "mock-provider": ["mock-vision-1"] });
  assert.equal(config.defaultModel, undefined);
  assert.equal(config.agents.opencode.keyMode, "env");
  assert.equal(config.agents.opencode.writeDefault, undefined);
  assert.deepEqual(config.limits, { maxOutput: 30000, contextMode: "input", contextIncludesOutput: true });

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
