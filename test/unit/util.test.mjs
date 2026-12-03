import test from "node:test";
import assert from "node:assert/strict";
import {
  discoveryUrl,
  normalizeBaseUrl,
  parseJsonc,
  stripVersionSuffix,
  maskSecretText,
} from "../../src/core/util.mjs";
import { resolveModelLimits, targetBaseUrl } from "../../src/core/adapters/shared.mjs";
import { unifiedDiff } from "../../src/core/diff.mjs";
import { updateDshProviders, yamlScalar } from "../../src/core/yaml-edit.mjs";
import { prettyModelName } from "../../src/core/heuristics.mjs";
import { protocolFromPackage } from "../../src/core/importers.mjs";

test("resolveModelLimits writes context when output is missing", () => {
  const applied = resolveModelLimits({ contextWindow: 128000, maxOutput: null }, { contextIncludesOutput: true });
  assert.equal(applied.rawContext, 128000);
  assert.equal(applied.maxOutput, null);
  assert.equal(applied.maxInput, 128000);
  assert.equal(applied.totalContext, 128000);
  assert.equal(applied.exportContext, 128000);

  const window = resolveModelLimits(
    { contextWindow: 128000, maxOutput: null },
    { contextIncludesOutput: false, contextMode: "window" },
  );
  assert.equal(window.totalContext, 128000);
  assert.equal(window.exportContext, 128000);
});

test("resolveModelLimits applies the global output cap when the provider omits output", () => {
  const applied = resolveModelLimits(
    { contextWindow: 1000000, maxOutput: null },
    { contextIncludesOutput: true, maxOutput: 32768 },
  );
  assert.equal(applied.maxOutput, 32768);
  assert.equal(applied.maxInput, 967232);
  assert.equal(applied.totalContext, 1000000);
  assert.equal(applied.capped, false);

  const uncapped = resolveModelLimits(
    { contextWindow: 1000000, maxOutput: null },
    { contextIncludesOutput: true, maxOutput: 0 },
  );
  assert.equal(uncapped.maxOutput, null);
  assert.equal(uncapped.maxInput, 1000000);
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

test("yamlScalar quotes unsafe strings", () => {
  assert.equal(yamlScalar("openai-completions"), "openai-completions");
  assert.equal(yamlScalar("Model: Pro"), '"Model: Pro"');
  assert.equal(yamlScalar("true"), '"true"');
  assert.equal(yamlScalar(128000), "128000");
});

test("opencode package detection", () => {
  assert.equal(protocolFromPackage("@opencode/ai/providers/openai-compatible"), "openai-chat");
  assert.equal(protocolFromPackage("@opencode/ai/providers/openai-compatible/responses"), "openai-responses");
  assert.equal(protocolFromPackage("@opencode/ai/providers/anthropic-compatible"), "anthropic");
  assert.equal(protocolFromPackage("@opencode/ai/providers/google"), null);
  assert.equal(protocolFromPackage("@ai-sdk/openai-compatible"), "openai-chat");
  assert.equal(protocolFromPackage("@opencode/ai/providers/openai/chat"), "openai-chat");
  assert.equal(protocolFromPackage("@opencode/ai/providers/openai/responses"), "openai-responses");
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
