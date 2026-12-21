import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import {
  discoveryUrl,
  normalizeBaseUrl,
  parseJsonc,
  stripVersionSuffix,
  maskSecretText,
} from "../../src/core/util.mjs";
import { mergeHeaders, resolveModelLimits, targetBaseUrl } from "../../src/core/adapters/shared.mjs";
import { unifiedDiff } from "../../src/core/diff.mjs";
import { updateDshProviders, yamlScalar } from "../../src/core/yaml-edit.mjs";
import { isChatModel, prettyModelName } from "../../src/core/heuristics.mjs";
import { capabilityBadges } from "../../src/core/cap-badges.mjs";
import { normalizeReasoningMode, applyReasoningMode } from "../../src/core/reasoning-mode.mjs";
import { applyCapabilityModes, normalizeCapabilityModes } from "../../src/core/capability-modes.mjs";
import { normalizeLimits, stateFromConfig } from "../../src/core/modelport-config.mjs";
import { parseYaml, stringifyYaml } from "../../src/core/yaml.mjs";
import { configPaths } from "../../src/core/paths.mjs";

test("resolveModelLimits writes context when output is missing", () => {
  const applied = resolveModelLimits({ contextWindow: 128000, maxOutput: null }, {});
  assert.equal(applied.rawContext, 128000);
  assert.equal(applied.maxOutput, null);
  assert.equal(applied.capped, false);
});

test("resolveModelLimits applies the global output cap when the provider omits output", () => {
  const applied = resolveModelLimits(
    { contextWindow: 1000000, maxOutput: null },
    { maxOutput: 32768 },
  );
  assert.equal(applied.maxOutput, 32768);
  assert.equal(applied.capped, false);

  const uncapped = resolveModelLimits(
    { contextWindow: 1000000, maxOutput: null },
    { maxOutput: 0 },
  );
  assert.equal(uncapped.maxOutput, null);
});

test("normalizeBaseUrl", () => {
  assert.equal(normalizeBaseUrl("https://api.example.com/v1/"), "https://api.example.com/v1");
  assert.equal(normalizeBaseUrl("api.example.com"), "https://api.example.com");
  assert.equal(normalizeBaseUrl("localhost:11434/v1"), "http://localhost:11434/v1");
  assert.equal(normalizeBaseUrl("https://api.example.com/v1/chat/completions"), "https://api.example.com/v1");
  assert.equal(normalizeBaseUrl("https://api.example.com/v1/models"), "https://api.example.com/v1");
});

test("discoveryUrl and target base", () => {
  assert.equal(discoveryUrl("openai-chat", "https://api.openai.com/v1"), "https://api.openai.com/v1/models");
  assert.equal(discoveryUrl("openai-chat", "https://api.deepseek.com"), "https://api.deepseek.com/v1/models");
  assert.equal(discoveryUrl("openai-chat", "https://open.bigmodel.cn/api/paas/v4"), "https://open.bigmodel.cn/api/paas/v4/models");
  assert.equal(discoveryUrl("anthropic", "https://api.anthropic.com/v1"), "https://api.anthropic.com/v1/models");
  assert.equal(targetBaseUrl("anthropic", "https://api.anthropic.com/v1"), "https://api.anthropic.com");
  assert.equal(targetBaseUrl("openai-chat", "https://api.example.com"), "https://api.example.com/v1");
  assert.equal(stripVersionSuffix("https://x/v1beta", ["v1beta", "v1"]), "https://x");
});

test("parseJsonc handles comments and trailing commas", () => {
  const text = `{
    // a comment in a string "not a comment"
    "$schema": "https://opencode.ai/config.json",
    "providers": { "x": { "baseURL": "https://example.com/v1", /* block */ "n": 1, }, },
  }`;
  const parsed = parseJsonc(text);
  assert.equal(parsed.value.providers.x.baseURL, "https://example.com/v1");
  assert.equal(parsed.hadComments, true);
  assert.throws(() => parseJsonc("{ bad"), /解析失败/);
});

test("unifiedDiff marks changes", () => {
  const diff = unifiedDiff("a\nb\nc\n", "a\nB\nc\n", { oldLabel: "old", newLabel: "new" });
  assert.match(diff, /--- old/);
  assert.match(diff, /-b/);
  assert.match(diff, /\+B/);
  assert.equal(unifiedDiff("same\n", "same\n"), "");
});

test("unifiedDiff falls back for very large inputs instead of building a quadratic table", () => {
  const oldLines = Array.from({ length: 3000 }, (_, i) => `old line ${i}`);
  const newLines = Array.from({ length: 3000 }, (_, i) => `new line ${i}`);
  const diff = unifiedDiff(oldLines.join("\n"), newLines.join("\n"), { oldLabel: "old", newLabel: "new" });
  assert.match(diff, /^--- old/);
  assert.match(diff, /@@ -1,3000 \+1,3000 @@/);
  assert.match(diff, /-old line 0/);
  assert.match(diff, /\+new line 2999/);
});

test("normalizeLimits clamps the output and context caps to the token ceiling", () => {
  assert.equal(normalizeLimits({ maxOutput: 30000 }).maxOutput, 30000);
  assert.equal(normalizeLimits({ maxOutput: 1e15 }).maxOutput, 20_000_000);
  assert.equal(normalizeLimits({ maxOutput: 0 }).maxOutput, 0);
  assert.equal(normalizeLimits({ maxOutput: -5 }).maxOutput, 0);
  assert.equal(normalizeLimits({ maxContext: 128000 }).maxContext, 128000);
  assert.equal(normalizeLimits({ maxContext: 1e15 }).maxContext, 20_000_000);
  assert.equal(normalizeLimits({ maxContext: 0 }).maxContext, 0);
  assert.equal(normalizeLimits({ maxContext: -5 }).maxContext, 0);
});

test("stateFromConfig restores flat model capabilities and modalities", () => {
  const state = stateFromConfig({
    $schema: "./modelport.schema.json",
    version: 2,
    providers: [
      {
        id: "p1",
        name: "P1",
        protocol: "openai-chat",
        baseUrl: "https://p1.example/v1",
        models: [
          {
            id: "m1",
            name: "M1",
            contextWindow: 128000,
            maxOutput: 16000,
            vision: true,
            reasoning: true,
            tools: true,
            input: ["text", "image", "video", "file"],
            output: ["text"],
            reasoningEfforts: ["low", "high"],
          },
        ],
      },
    ],
    limits: { maxOutput: 0, maxContext: 0, contextMode: "input", contextIncludesOutput: true },
  });
  const model = state.connections[0].models[0];
  assert.equal(model.tools, true);
  assert.equal(model.video, undefined);
  assert.equal(model.pdf, undefined);
  assert.equal(model.structuredOutput, undefined);
  assert.equal(model.webSearch, undefined);
  assert.deepEqual(model.modalities, { input: ["text", "image", "video", "file"], output: ["text"] });
  assert.deepEqual(model.reasoningEfforts, ["low", "high"]);
  assert.equal(model.sources.tools, "config");
  assert.equal(model.sources.video, undefined);
  assert.equal(model.sources.pdf, undefined);
  assert.equal(model.sources.structuredOutput, undefined);
  assert.equal(model.sources.vision, "config");
  assert.equal(model.confidence.webSearch, undefined);
  assert.equal(model.hasOverrides, false);
});

test("updateDshProviders replaces providers with exactly the selected set", () => {
  const original = `# keep this comment
- id: ui-theme
  name: "@deepseek-ai/dsh-client-ui-theme"
  config:
    preference: dark
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    retryPolicy:
      mode: normal
    providers:
      existing:
        displayName: Existing
        api: openai-completions
        baseURL: https://existing.example/v1
        models:
          - id: existing-model
            contextWindow: 1000
- id: agent-default-model
  name: "@deepseek-ai/dsh-agent-default-model"
  config:
    provider: existing
`;
  const result = updateDshProviders(original, [
    {
      id: "newprov",
      displayName: "New Provider",
      api: "openai-responses",
      baseURL: "https://new.example/v1",
      apiKeyEnv: "NEWPROV_API_KEY",
      models: [
        {
          id: "new-model",
          name: "New Model",
          contextWindow: 200000,
          maxTokens: 32000,
          input: ["text", "image"],
          reasoningEfforts: { low: "low", high: "high" },
        },
      ],
    },
  ]);
  assert.match(result, /# keep this comment/);
  assert.match(result, /ui-theme/);
  assert.match(result, /agent-default-model/);
  assert.match(result, /retryPolicy:/);
  assert.match(result, /newprov:/);
  assert.doesNotMatch(result, /^\s{6}existing:/m);
  assert.doesNotMatch(result, /existing-model/);
  assert.match(result, /newprov:/);
  assert.match(result, /NEWPROV_API_KEY/);
  assert.match(result, /contextWindow: 200000/);
  assert.match(result, /maxTokens: 32000/);
  assert.match(result, /- image/);
  assert.match(result, /reasoningEfforts:/);
  assert.doesNotMatch(result, /providers:\n\s*newprov:\n\s*existing:/);
});

test("updateDshProviders appends the entry when missing", () => {
  const original = `- id: ui-theme
  name: "@deepseek-ai/dsh-client-ui-theme"
  config:
    preference: dark
`;
  const result = updateDshProviders(original, [
    { id: "p1", displayName: "P1", api: "openai-completions", baseURL: "https://p1/v1", apiKeyEnv: "P1_KEY", models: [{ id: "m1", contextWindow: 128000, maxTokens: 16000, input: ["text"] }] },
  ]);
  assert.match(result, /@deepseek-ai\/dsh-llm-pi-ai/);
  assert.match(result, /p1:/);
  assert.match(result, /ui-theme/);
  assert.equal(result.match(/^- id:/gm).length, 2);
});

test("updateDshProviders renders reasoningEfforts: false", () => {
  const result = updateDshProviders("", [
    {
      id: "p1",
      displayName: "P1",
      api: "openai-completions",
      baseURL: "https://p1/v1",
      models: [{ id: "m1", contextWindow: 128000, maxTokens: 16000, reasoningEfforts: false }],
    },
  ]);
  assert.match(result, /reasoningEfforts: false/);
});

test("updateDshProviders omits capacities the provider did not declare", () => {
  const result = updateDshProviders("", [
    {
      id: "p1",
      displayName: "P1",
      api: "openai-completions",
      baseURL: "https://p1/v1",
      models: [{ id: "m1", reasoningEfforts: false }],
    },
  ]);
  // `undefined` 在 YAML 里是字符串，会让 DSH 判定 maxTokens/contextWindow 不是正整数。
  assert.doesNotMatch(result, /undefined/);
  assert.doesNotMatch(result, /contextWindow:/);
  assert.doesNotMatch(result, /maxTokens:/);
});

test("resolveModelLimits caps context like output and reports truncation separately", () => {
  const applied = resolveModelLimits(
    { contextWindow: 200000, maxOutput: 64000 },
    { maxContext: 131072, maxOutput: 30000 },
  );
  assert.equal(applied.rawContext, 200000);
  assert.equal(applied.contextWindow, 131072);
  assert.equal(applied.contextCapped, true);
  assert.equal(applied.rawOutput, 64000);
  assert.equal(applied.maxOutput, 30000);
  assert.equal(applied.capped, true);

  const lower = resolveModelLimits(
    { contextWindow: 64000, maxOutput: 8000 },
    { maxContext: 131072, maxOutput: 30000 },
  );
  assert.equal(lower.contextWindow, 64000);
  assert.equal(lower.contextCapped, false);
  assert.equal(lower.maxOutput, 8000);
  assert.equal(lower.capped, false);
});

test("resolveModelLimits fills missing context from the cap", () => {
  const applied = resolveModelLimits({ contextWindow: null, maxOutput: null }, { maxContext: 131072 });
  assert.equal(applied.rawContext, null);
  assert.equal(applied.contextWindow, 131072);
  assert.equal(applied.contextCapped, false);
  assert.equal(applied.maxOutput, null);

  const uncapped = resolveModelLimits({ contextWindow: null, maxOutput: null }, { maxContext: 0 });
  assert.equal(uncapped.contextWindow, null);
});

test("resolveModelLimits keeps capacities as positive integers", () => {
  const applied = resolveModelLimits(
    { contextWindow: 128000.7, maxOutput: 32000.4 },
    { maxContext: 100000.6 },
  );
  assert.equal(applied.rawContext, 128001);
  assert.equal(applied.contextWindow, 100001);
  assert.equal(applied.contextCapped, true);
  assert.equal(applied.rawOutput, 32000);
  assert.equal(applied.maxOutput, 32000);
});

test("yamlScalar quotes unsafe strings", () => {
  assert.equal(yamlScalar("openai-completions"), "openai-completions");
  assert.equal(yamlScalar("Model: Pro"), '"Model: Pro"');
  assert.equal(yamlScalar("true"), '"true"');
  assert.equal(yamlScalar(128000), "128000");
});

test("maskSecretText hides keys in JSON and TOML", () => {
  const masked = maskSecretText(
    '{"apiKey":"plain-secret-value","ANTHROPIC_AUTH_TOKEN":"abc"}\nexperimental_bearer_token = "toml-secret"\nsk-abcdefghijklmnop',
    ["another-secret"],
  );
  assert.ok(!masked.includes("plain-secret-value"));
  assert.ok(!masked.includes("toml-secret"));
  assert.ok(!masked.includes("sk-abcdefghijklmnop"));
  assert.match(masked, /••••/);
});

test("prettyModelName", () => {
  assert.equal(prettyModelName("deepseek/deepseek-v4.1-flash-1017"), "DeepSeek V4.1 Flash 1017");
});

test("isChatModel excludes speech recognition models", () => {
  assert.equal(isChatModel("mimo-v2.5-asr"), false);
  assert.equal(isChatModel("sensevoice-asr"), false);
  assert.equal(isChatModel("mimo-v2.5-tts-voiceclone"), false);
  assert.equal(isChatModel("mimo-v2.6-flash"), true);
  assert.equal(isChatModel("mimo-v2.6-pro"), true);
});

test("isChatModel excludes image and audio generation models", () => {
  const nonChat = [
    "Kwai-Kolors/Kolors",
    "Qwen/Qwen-Image",
    "Qwen/Qwen-Image-Edit",
    "Tongyi-MAI/Z-Image-Turbo",
    "OpenMOSS-Team/MOSS-Image",
    "FunAudioLLM/CosyVoice2-0.5B",
    "FunAudioLLM/SenseVoiceSmall",
    "fnlp/MOSS-TTSD-v0.5",
    "XingChenAGI/XingChenASR-V3.2",
    "XingChenAGI/XingChenGSR-V1.0",
    "PaddlePaddle/PaddleOCR-VL-1.5",
    "deepseek-ai/DeepSeek-OCR",
    "Qwen/Qwen3-Omni-30B-A3B-Captioner",
  ];
  for (const id of nonChat) assert.equal(isChatModel(id), false, id);
  const chat = [
    "Qwen/Qwen3-VL-32B-Instruct",
    "Qwen/Qwen3-Omni-30B-A3B-Instruct",
    "deepseek-ai/DeepSeek-V4-Pro",
    "mimo-v2.6-flash",
  ];
  for (const id of chat) assert.equal(isChatModel(id), true, id);
});

test("capability badges keep identical labels across all capability states", () => {
  const labels = (model) => capabilityBadges(model).map((badge) => badge.label);
  const expected = ["多模态", "推理", "工具"];
  assert.deepEqual(labels({ vision: true, reasoning: true, tools: true }), expected);
  assert.deepEqual(labels({ vision: false, reasoning: false, tools: false }), expected);
  assert.deepEqual(labels({ vision: null, reasoning: null, tools: undefined }), expected);
});

test("capability badges highlight only active capabilities", () => {
  const classes = (model) => capabilityBadges(model).map((badge) => badge.cls);
  assert.deepEqual(classes({ vision: true, reasoning: true, tools: true }), [
    "on",
    "reason",
    "on",
  ]);
  assert.deepEqual(classes({ vision: null, reasoning: false, tools: null }), [
    "none",
    "none",
    "none",
  ]);
  assert.deepEqual(classes({ vision: true, sources: { vision: "manual" } }), [
    "on",
    "none",
    "none",
  ]);
});

test("normalizeReasoningMode falls back to follow for invalid values", () => {
  assert.equal(normalizeReasoningMode("on"), "on");
  assert.equal(normalizeReasoningMode("off"), "off");
  assert.equal(normalizeReasoningMode("follow"), "follow");
  assert.equal(normalizeReasoningMode(undefined), "follow");
  assert.equal(normalizeReasoningMode("bogus"), "follow");
});

test("mergeHeaders removes previously managed headers but keeps unrelated ones", () => {
  const merged = mergeHeaders(
    { "X-Auth": "old", "X-Keep": "1", "X-Manual": "manual" },
    { "x-keep": "2" },
    ["x-auth", "x-keep"],
  );
  assert.deepEqual(merged, { "X-Manual": "manual", "x-keep": "2" });
  assert.deepEqual(mergeHeaders({ "X-Manual": "manual" }, {}, ["x-auth"]), { "X-Manual": "manual" });
});

test("updateDshProviders refuses inline config and providers mappings", () => {
  const base = "- id: llm-pi-ai\n  name: \"@deepseek-ai/dsh-llm-pi-ai\"\n  config:\n";
  assert.throws(
    () => updateDshProviders(`${base}    providers: {}\n    other: keep\n`, []),
    /providers.*内联写法/,
  );
  assert.throws(
    () => updateDshProviders("- id: llm-pi-ai\n  name: \"@deepseek-ai/dsh-llm-pi-ai\"\n  config: {}\n", []),
    /config.*内联写法/,
  );
});

test("applyReasoningMode overrides reasoning on a copy and clears efforts when off", () => {
  const model = { id: "m", reasoning: false, reasoningEfforts: ["low"], sources: { reasoning: "provider" } };
  const on = applyReasoningMode(model, "on");
  assert.equal(on.reasoning, true);
  assert.deepEqual(on.reasoningEfforts, ["low"]);
  assert.notEqual(on, model);
  assert.equal(model.reasoning, false);

  const off = applyReasoningMode(model, "off");
  assert.equal(off.reasoning, false);
  assert.equal("reasoningEfforts" in off, false);
  assert.deepEqual(model.reasoningEfforts, ["low"]);

  assert.equal(applyReasoningMode(model, "follow"), model);
});

test("capability modes only override explicit on/off choices", () => {
  const model = {
    vision: true,
    tools: true,
  };
  const modes = normalizeCapabilityModes({
    vision: "off",
    tools: "bogus",
    video: "on",
    pdf: "on",
    structuredOutput: "on",
    webSearch: "on",
  });
  assert.deepEqual(modes, { vision: "off", tools: "follow" });
  const next = applyCapabilityModes(model, modes);
  assert.equal(next.vision, false);
  assert.equal(next.tools, true);
  assert.equal("video" in next, false);
  assert.equal("pdf" in next, false);
  assert.equal("structuredOutput" in next, false);
  assert.equal("webSearch" in next, false);
  assert.notEqual(next, model);
  assert.equal(model.vision, true);
});

test("parseYaml reads OMP-style YAML block and flow values", () => {
  const source = [
    "---",
    "# header",
    "modelRoles:",
    "  default: old/model # inline",
    "providers:",
    "  gateway:",
    "    baseUrl: https://gateway.example/v1",
    "    api: openai-completions",
    "    apiKey: \"!echo secret\"",
    "    headers:",
    "      X-Team: infra",
    "      X-Note: |",
    "        line one",
    "        # kept literal",
    "        line three",
    "      X-Color: red#not-comment",
    "    models:",
    "      - id: m1",
    "        name: 'It''s a model'",
    "        input: [text, image]",
    "        contextWindow: 128000",
    "        cost: { input: 2.5, output: 10, cacheRead: 1.25 }",
    "      -",
    "        id: m2",
    "        name: \"Quoted # hash\"",
    "    empty:",
    "    list: []",
    "flag: true",
    "count: 0x10",
    "ratio: 1.5e2",
    "nothing: ~",
    "...",
  ].join("\r\n");
  const { value, hadComments } = parseYaml(`\uFEFF${source}`, { label: "test.yml" });
  assert.equal(hadComments, true);
  assert.equal(value.modelRoles.default, "old/model");
  const provider = value.providers.gateway;
  assert.equal(provider.baseUrl, "https://gateway.example/v1");
  assert.equal(provider.api, "openai-completions");
  assert.equal(provider.apiKey, "!echo secret");
  assert.equal(provider.headers["X-Team"], "infra");
  assert.equal(provider.headers["X-Note"], "line one\n# kept literal\nline three\n");
  assert.equal(provider.headers["X-Color"], "red#not-comment");
  assert.equal(provider.models[0].id, "m1");
  assert.equal(provider.models[0].name, "It's a model");
  assert.deepEqual(provider.models[0].input, ["text", "image"]);
  assert.equal(provider.models[0].contextWindow, 128000);
  assert.deepEqual(provider.models[0].cost, { input: 2.5, output: 10, cacheRead: 1.25 });
  assert.equal(provider.models[1].id, "m2");
  assert.equal(provider.models[1].name, "Quoted # hash");
  assert.equal(provider.empty, null);
  assert.deepEqual(provider.list, []);
  assert.equal(value.flag, true);
  assert.equal(value.count, 16);
  assert.equal(value.ratio, 150);
  assert.equal(value.nothing, null);

  const clean = parseYaml("providers:\n  p:\n    models: []\n", { label: "clean.yml" });
  assert.equal(clean.hadComments, false);
  assert.deepEqual(clean.value, { providers: { p: { models: [] } } });
  assert.equal(parseYaml("note: >-\n  first\n  second\n\n  third\n").value.note, "first second\nthird");
  assert.equal(parseYaml("name: a:b\nurl: \"http://x/#frag\"\n").value.name, "a:b");
  assert.equal(parseYaml("url: \"http://x/#frag\"\n").value.url, "http://x/#frag");
});

test("stringifyYaml round-trips models with safe quoting", () => {
  const doc = {
    providers: {
      "Gateway Chat": {
        baseUrl: "https://gateway.example/v1",
        api: "openai-completions",
        apiKey: "!echo secret",
        headers: { "X-Team": "infra: platform", "X-Empty": "" },
        models: [
          {
            id: "mock-vision-1",
            name: "Model: One",
            reasoning: true,
            input: ["text", "image"],
            supportsTools: false,
            contextWindow: 200000,
            maxTokens: 32000,
            cost: { input: 1.5, output: 10, cacheRead: 0, cacheWrite: 0 },
          },
        ],
      },
    },
    weird: ["true", "123", "0x10", "- dash", "a: b", "#tag", "@home", "...", "yes", "a\nb"],
    emptyObject: {},
    emptyArray: [],
    nullValue: null,
  };
  const text = stringifyYaml(doc);
  assert.match(text, /"Gateway Chat":/);
  assert.match(text, /apiKey: "!echo secret"/);
  assert.match(text, /name: "Model: One"/);
  assert.match(text, /X-Empty: ""/);
  const parsed = parseYaml(text, { label: "roundtrip.yml" });
  assert.equal(parsed.hadComments, false);
  assert.deepEqual(parsed.value, doc);
  assert.equal(stringifyYaml(parsed.value), text);
});

test("parseYaml rejects anchors, aliases, tags and malformed input", () => {
  const inputs = [
    "providers:\n  a: &base\n    baseUrl: x\n",
    "providers:\n  a: *base\n",
    "providers:\n  a: !!str x\n",
    "tags: [&a x]\n",
    "providers:\n\ta: 1\n",
    "providers:\n  a: 1\n b: 2\n",
    "name: \"unterminated\n",
    "name: \"\\q\"\n",
    "name: \"x\" y\n",
    "list: [a, b\n",
  ];
  for (const input of inputs) {
    assert.throws(() => parseYaml(input, { label: "bad.yml" }), /bad\.yml 解析失败/, input);
  }
});

test("configPaths resolves Oh My Pi env overrides and profiles", () => {
  const home = path.resolve("D:/tmp/modelport-home");
  const plain = configPaths(home, {});
  assert.equal(plain.omp.dir, path.join(home, ".omp", "agent"));
  assert.equal(plain.omp.models, path.join(home, ".omp", "agent", "models.yml"));
  assert.equal(plain.omp.modelsYaml, path.join(home, ".omp", "agent", "models.yaml"));

  const renamed = configPaths(home, { PI_CONFIG_DIR: ".omp-dev" });
  assert.equal(renamed.omp.models, path.join(home, ".omp-dev", "agent", "models.yml"));

  const customAgent = configPaths(home, { PI_CODING_AGENT_DIR: path.join(home, "custom-agent") });
  assert.equal(customAgent.omp.dir, path.join(home, "custom-agent"));

  const profiled = configPaths(home, {
    PI_CONFIG_DIR: ".omp-dev",
    OMP_PROFILE: "work",
    PI_PROFILE: "ignored",
    PI_CODING_AGENT_DIR: path.join(home, "custom-agent"),
  });
  assert.equal(profiled.omp.dir, path.join(home, ".omp-dev", "profiles", "work", "agent"));
  assert.equal(profiled.omp.models, path.join(home, ".omp-dev", "profiles", "work", "agent", "models.yml"));

  const piProfile = configPaths(home, { PI_PROFILE: "legacy" });
  assert.equal(piProfile.omp.dir, path.join(home, ".omp", "profiles", "legacy", "agent"));
  const emptyOmpProfile = configPaths(home, { OMP_PROFILE: "", PI_PROFILE: "legacy" });
  assert.equal(emptyOmpProfile.omp.dir, path.join(home, ".omp", "agent"));
  const invalidProfile = configPaths(home, { OMP_PROFILE: "Bad/Name" });
  assert.equal(invalidProfile.omp.dir, path.join(home, ".omp", "agent"));
  const explicitDefault = configPaths(home, { OMP_PROFILE: "default" });
  assert.equal(explicitDefault.omp.dir, path.join(home, ".omp", "agent"));
});

test("configPaths resolves the VS Code user chatLanguageModels.json inside home", () => {
  const home = path.resolve("D:/tmp/modelport-home");
  const plain = configPaths(home, {});
  assert.equal(plain.vscode.config, path.join(plain.vscode.dir, "chatLanguageModels.json"));
  assert.ok(plain.vscode.config.endsWith(path.join("Code", "User", "chatLanguageModels.json")));
  assert.ok(plain.vscode.config.startsWith(home));
  if (process.platform === "win32") {
    const appData = path.join(home, "RoamingData");
    const custom = configPaths(home, { APPDATA: appData });
    assert.equal(custom.vscode.config, path.join(appData, "Code", "User", "chatLanguageModels.json"));
    const outside = configPaths(home, { APPDATA: path.resolve("C:/OutsideAppData") });
    assert.ok(outside.vscode.config.startsWith(home));
  }
});
