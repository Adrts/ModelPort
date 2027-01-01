"""Unit tests for core helpers (ported from util.test.mjs)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modelport.core.adapters.shared import merge_headers, resolve_model_limits, target_base_url
from modelport.core.cap_badges import capability_badges
from modelport.core.capability_modes import apply_capability_modes, normalize_capability_modes
from modelport.core.diff import unified_diff
from modelport.core.discovery import make_headers
from modelport.core.enrich import apply_overrides, enrich_model
from modelport.core.modelport_config import normalize_config, normalize_limits, state_from_config
from modelport.core.paths import config_paths
from modelport.core.reasoning_mode import apply_reasoning_mode, normalize_reasoning_mode
from modelport.core.util import (
    UserError,
    dedupe_slug,
    discovery_url,
    mask_secret_text,
    normalize_base_url,
    parse_jsonc,
    slugify,
    strip_version_suffix,
)
from modelport.core.yaml import parse_yaml, stringify_yaml
from modelport.core.yaml_edit import update_dsh_providers, yaml_scalar
from modelport.ui.dialogs import ModelDialog
from modelport.ui.page_targets import TargetsMixin
from modelport.ui.theme import BORDER, TOOLTIP_BG, TOOLTIP_BORDER, TOOLTIP_FG, Tooltip
from modelport.ui.util import (
    EXPORT_CONTEXT_PRESETS,
    EXPORT_OUTPUT_PRESETS,
    MODEL_CONTEXT_PRESETS,
    MODEL_OUTPUT_PRESETS,
    build_model_limit_preview,
    fit_window_to_work_area,
    match_token_preset,
    preset_labels,
)


class UtilTests(unittest.TestCase):
    def test_resolve_model_limits_writes_context_when_output_is_missing(self):
        applied = resolve_model_limits({"contextWindow": 128000, "maxOutput": None}, {})
        self.assertEqual(applied["rawContext"], 128000)
        self.assertIsNone(applied["maxOutput"])
        self.assertFalse(applied["capped"])

    def test_resolve_model_limits_applies_global_output_cap_when_provider_omits_output(self):
        applied = resolve_model_limits({"contextWindow": 1000000, "maxOutput": None}, {"maxOutput": 32768})
        self.assertEqual(applied["maxOutput"], 32768)
        self.assertFalse(applied["capped"])
        uncapped = resolve_model_limits({"contextWindow": 1000000, "maxOutput": None}, {"maxOutput": 0})
        self.assertIsNone(uncapped["maxOutput"])

    def test_normalize_base_url(self):
        self.assertEqual(normalize_base_url("https://api.example.com/v1/"), "https://api.example.com/v1")
        self.assertEqual(normalize_base_url("api.example.com"), "https://api.example.com")
        self.assertEqual(normalize_base_url("localhost:11434/v1"), "http://localhost:11434/v1")
        self.assertEqual(normalize_base_url("https://api.example.com/v1/chat/completions"), "https://api.example.com/v1")
        self.assertEqual(normalize_base_url("https://api.example.com/v1/models"), "https://api.example.com/v1")
        self.assertEqual(normalize_base_url("[::1]:8080/v1"), "http://[::1]:8080/v1")
        self.assertEqual(normalize_base_url("127.0.0.1:11434"), "http://127.0.0.1:11434")
        with self.assertRaises(UserError):
            normalize_base_url("localhost:99999/v1")

    def test_slugify_and_dedupe_never_exceed_provider_id_limit(self):
        base = slugify("a" * 60)
        self.assertEqual(len(base), 48)
        self.assertFalse(base.endswith("-"))
        self.assertEqual(slugify("a" * 47 + " b"), "a" * 47)
        second = dedupe_slug(base, {base})
        self.assertLessEqual(len(second), 48)
        self.assertNotEqual(second, base)
        self.assertFalse(second.endswith("-"))

    def test_normalize_config_dedupes_long_provider_ids_within_limit(self):
        raw = {
            "version": 2,
            "providers": [
                {"id": "a" * 48, "protocol": "openai-chat", "baseUrl": "https://x.test/v1", "models": []},
                {"id": "a" * 48, "protocol": "openai-chat", "baseUrl": "https://x.test/v1", "models": []},
            ],
        }
        ids = [provider["id"] for provider in normalize_config(raw)["config"]["providers"]]
        self.assertEqual(len(ids), 2)
        self.assertNotEqual(ids[0], ids[1])
        self.assertTrue(all(len(provider_id) <= 48 for provider_id in ids))

    def test_normalize_config_rejects_invalid_header_names_and_control_chars(self):
        def raw(headers):
            return {
                "version": 2,
                "providers": [
                    {
                        "id": "p",
                        "protocol": "openai-chat",
                        "baseUrl": "https://x.test/v1",
                        "headers": headers,
                    }
                ],
            }

        with self.assertRaises(UserError):
            normalize_config(raw({"Bad Header": "x"}))
        with self.assertRaises(UserError):
            normalize_config(raw({"X-Ok": "line1\nline2"}))
        normalized = normalize_config(raw({"X-Ok": "value"}))
        self.assertEqual(normalized["config"]["providers"][0]["headers"], {"X-Ok": "value"})

    def test_store_rejects_non_object_state_and_drops_invalid_entries(self):
        import json
        import tempfile

        from modelport.core.store import Store

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "状态文件"):
                Store(directory).load()
            path.write_text(
                json.dumps({"connections": ["oops", {"id": "p1"}], "backups": ["bad", {"id": "b1"}]}),
                encoding="utf-8",
            )
            state = Store(directory).load().get()
            self.assertEqual([item.get("id") for item in state["connections"]], ["p1"])
            self.assertEqual([item.get("id") for item in state["backups"]], ["b1"])

    def test_make_headers_respects_custom_header_case(self):
        headers = make_headers(
            {"protocol": "openai-chat", "headers": {"Authorization": "Bearer custom"}},
            "real-key",
        )
        self.assertEqual([name.lower() for name in headers].count("authorization"), 1)
        self.assertEqual(headers["Authorization"], "Bearer custom")
        anthropic = make_headers(
            {
                "protocol": "anthropic",
                "headers": {"Anthropic-Version": "2024-01-01", "X-Api-Key": "custom"},
            },
            "real-key",
        )
        self.assertEqual([name.lower() for name in anthropic].count("anthropic-version"), 1)
        self.assertEqual(anthropic["Anthropic-Version"], "2024-01-01")
        self.assertEqual(anthropic["X-Api-Key"], "custom")

    def test_discovery_url_and_target_base(self):
        self.assertEqual(discovery_url("openai-chat", "https://api.openai.com/v1", ""), "https://api.openai.com/v1/models")
        self.assertEqual(discovery_url("openai-chat", "https://api.deepseek.com", ""), "https://api.deepseek.com/v1/models")
        self.assertEqual(
            discovery_url("openai-chat", "https://open.bigmodel.cn/api/paas/v4", ""),
            "https://open.bigmodel.cn/api/paas/v4/models",
        )
        self.assertEqual(discovery_url("anthropic", "https://api.anthropic.com/v1", ""), "https://api.anthropic.com/v1/models")
        self.assertEqual(target_base_url("anthropic", "https://api.anthropic.com/v1"), "https://api.anthropic.com")
        self.assertEqual(target_base_url("openai-chat", "https://api.example.com"), "https://api.example.com")
        self.assertEqual(target_base_url("openai-chat", "https://api.deepseek.com/"), "https://api.deepseek.com")
        self.assertEqual(target_base_url("openai-chat", "https://api.deepseek.com/v1"), "https://api.deepseek.com/v1")
        self.assertEqual(strip_version_suffix("https://x/v1beta", ["v1beta", "v1"]), "https://x")

    def test_parse_jsonc_handles_comments_and_trailing_commas(self):
        text = """{
    // a comment in a string "not a comment"
    "$schema": "https://opencode.ai/config.json",
    "providers": { "x": { "baseURL": "https://example.com/v1", /* block */ "n": 1, }, },
  }"""
        parsed = parse_jsonc(text)
        self.assertEqual(parsed["value"]["providers"]["x"]["baseURL"], "https://example.com/v1")
        self.assertTrue(parsed["hadComments"])
        with self.assertRaisesRegex(UserError, "解析失败"):
            parse_jsonc("{ bad")

    def test_unified_diff_marks_changes(self):
        diff = unified_diff("a\nb\nc\n", "a\nB\nc\n", old_label="old", new_label="new")
        self.assertRegex(diff, r"--- old")
        self.assertRegex(diff, r"-b")
        self.assertRegex(diff, r"\+B")
        self.assertEqual(unified_diff("same\n", "same\n"), "")

    def test_unified_diff_falls_back_for_very_large_inputs(self):
        old_lines = [f"old line {i}" for i in range(3000)]
        new_lines = [f"new line {i}" for i in range(3000)]
        diff = unified_diff("\n".join(old_lines), "\n".join(new_lines), old_label="old", new_label="new")
        self.assertRegex(diff, r"^--- old")
        self.assertRegex(diff, r"@@ -1,3000 \+1,3000 @@")
        self.assertRegex(diff, r"-old line 0")
        self.assertRegex(diff, r"\+new line 2999")

    def test_normalize_limits_clamps_to_token_ceiling(self):
        self.assertEqual(normalize_limits({"maxOutput": 30000})["maxOutput"], 30000)
        self.assertEqual(normalize_limits({"maxOutput": 1e15})["maxOutput"], 20_000_000)
        self.assertEqual(normalize_limits({"maxOutput": 0})["maxOutput"], 0)
        self.assertEqual(normalize_limits({"maxOutput": -5})["maxOutput"], 0)
        self.assertEqual(normalize_limits({"maxContext": 128000})["maxContext"], 128000)
        self.assertEqual(normalize_limits({"maxContext": 1e15})["maxContext"], 20_000_000)
        self.assertEqual(normalize_limits({"maxContext": 0})["maxContext"], 0)
        self.assertEqual(normalize_limits({"maxContext": -5})["maxContext"], 0)

    def test_state_from_config_restores_flat_capabilities_and_modalities(self):
        state = state_from_config(
            {
                "$schema": "./modelport.schema.json",
                "version": 2,
                "providers": [
                    {
                        "id": "p1",
                        "name": "P1",
                        "protocol": "openai-chat",
                        "baseUrl": "https://p1.example/v1",
                        "models": [
                            {
                                "id": "m1",
                                "name": "M1",
                                "contextWindow": 128000,
                                "maxOutput": 16000,
                                "vision": True,
                                "reasoning": True,
                                "tools": True,
                                "input": ["text", "image", "video", "file"],
                                "output": ["text"],
                                "reasoningEfforts": ["low", "high"],
                            }
                        ],
                    }
                ],
                "limits": {"maxOutput": 0, "maxContext": 0, "contextMode": "input", "contextIncludesOutput": True},
            }
        )
        model = state["connections"][0]["models"][0]
        self.assertTrue(model["tools"])
        self.assertNotIn("video", model)
        self.assertNotIn("pdf", model)
        self.assertNotIn("structuredOutput", model)
        self.assertNotIn("webSearch", model)
        self.assertEqual(model["modalities"], {"input": ["text", "image", "video", "file"], "output": ["text"]})
        self.assertEqual(model["reasoningEfforts"], ["low", "high"])
        self.assertEqual(model["sources"]["tools"], "config")
        self.assertNotIn("video", model["sources"])
        self.assertNotIn("pdf", model["sources"])
        self.assertNotIn("structuredOutput", model["sources"])
        self.assertEqual(model["sources"]["vision"], "config")
        self.assertNotIn("webSearch", model["confidence"])
        self.assertFalse(model["hasOverrides"])

    def test_update_dsh_providers_replaces_providers_with_exactly_selected_set(self):
        original = """# keep this comment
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
"""
        result = update_dsh_providers(
            original,
            [
                {
                    "id": "newprov",
                    "displayName": "New Provider",
                    "api": "openai-responses",
                    "baseURL": "https://new.example/v1",
                    "apiKeyEnv": "NEWPROV_API_KEY",
                    "models": [
                        {
                            "id": "new-model",
                            "name": "New Model",
                            "contextWindow": 200000,
                            "maxTokens": 32000,
                            "input": ["text", "image"],
                            "reasoningEfforts": {"low": "low", "high": "high"},
                        }
                    ],
                }
            ],
        )
        self.assertRegex(result, r"# keep this comment")
        self.assertRegex(result, r"ui-theme")
        self.assertRegex(result, r"agent-default-model")
        self.assertRegex(result, r"retryPolicy:")
        self.assertRegex(result, r"newprov:")
        self.assertNotRegex(result, r"(?m)^\s{6}existing:")
        self.assertNotRegex(result, r"existing-model")
        self.assertRegex(result, r"NEWPROV_API_KEY")
        self.assertRegex(result, r"contextWindow: 200000")
        self.assertRegex(result, r"maxTokens: 32000")
        self.assertRegex(result, r"- image")
        self.assertRegex(result, r"reasoningEfforts:")
        self.assertNotRegex(result, r"providers:\n\s*newprov:\n\s*existing:")

    def test_update_dsh_providers_keeps_config_under_llm_pi_ai_when_blank_line_precedes_next_entry(self):
        original = """- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"

- id: other
  name: other-plugin
"""
        result = update_dsh_providers(
            original,
            [
                {
                    "id": "p1",
                    "displayName": "P1",
                    "api": "openai-completions",
                    "baseURL": "https://p1/v1",
                    "models": [],
                }
            ],
        )
        parsed = parse_yaml(result)["value"]
        self.assertEqual(parsed[0]["id"], "llm-pi-ai")
        self.assertIn("config", parsed[0])
        self.assertEqual(parsed[1], {"id": "other", "name": "other-plugin"})

    def test_update_dsh_providers_appends_entry_when_missing(self):
        original = """- id: ui-theme
  name: "@deepseek-ai/dsh-client-ui-theme"
  config:
    preference: dark
"""
        result = update_dsh_providers(
            original,
            [
                {
                    "id": "p1",
                    "displayName": "P1",
                    "api": "openai-completions",
                    "baseURL": "https://p1/v1",
                    "apiKeyEnv": "P1_KEY",
                    "models": [{"id": "m1", "contextWindow": 128000, "maxTokens": 16000, "input": ["text"]}],
                }
            ],
        )
        self.assertRegex(result, r"@deepseek-ai/dsh-llm-pi-ai")
        self.assertRegex(result, r"p1:")
        self.assertRegex(result, r"ui-theme")
        self.assertEqual(len([line for line in result.splitlines() if line.startswith("- id:")]), 2)

    def test_update_dsh_providers_renders_reasoning_efforts_false(self):
        result = update_dsh_providers(
            "",
            [
                {
                    "id": "p1",
                    "displayName": "P1",
                    "api": "openai-completions",
                    "baseURL": "https://p1/v1",
                    "models": [{"id": "m1", "contextWindow": 128000, "maxTokens": 16000, "reasoningEfforts": False}],
                }
            ],
        )
        self.assertRegex(result, r"reasoningEfforts: false")

    def test_update_dsh_providers_omits_capacities_not_declared(self):
        result = update_dsh_providers(
            "",
            [
                {
                    "id": "p1",
                    "displayName": "P1",
                    "api": "openai-completions",
                    "baseURL": "https://p1/v1",
                    "models": [{"id": "m1", "reasoningEfforts": False}],
                }
            ],
        )
        self.assertNotRegex(result, r"undefined")
        self.assertNotRegex(result, r"contextWindow:")
        self.assertNotRegex(result, r"maxTokens:")

    def test_resolve_model_limits_caps_context_like_output(self):
        applied = resolve_model_limits(
            {"contextWindow": 200000, "maxOutput": 64000},
            {"maxContext": 131072, "maxOutput": 30000},
        )
        self.assertEqual(applied["rawContext"], 200000)
        self.assertEqual(applied["contextWindow"], 131072)
        self.assertTrue(applied["contextCapped"])
        self.assertEqual(applied["rawOutput"], 64000)
        self.assertEqual(applied["maxOutput"], 30000)
        self.assertTrue(applied["capped"])
        lower = resolve_model_limits(
            {"contextWindow": 64000, "maxOutput": 8000},
            {"maxContext": 131072, "maxOutput": 30000},
        )
        self.assertEqual(lower["contextWindow"], 64000)
        self.assertFalse(lower["contextCapped"])
        self.assertEqual(lower["maxOutput"], 8000)
        self.assertFalse(lower["capped"])

    def test_resolve_model_limits_fills_missing_context_from_cap(self):
        applied = resolve_model_limits({"contextWindow": None, "maxOutput": None}, {"maxContext": 131072})
        self.assertIsNone(applied["rawContext"])
        self.assertEqual(applied["contextWindow"], 131072)
        self.assertFalse(applied["contextCapped"])
        self.assertIsNone(applied["maxOutput"])
        uncapped = resolve_model_limits({"contextWindow": None, "maxOutput": None}, {"maxContext": 0})
        self.assertIsNone(uncapped["contextWindow"])

    def test_resolve_model_limits_keeps_capacities_as_positive_integers(self):
        applied = resolve_model_limits(
            {"contextWindow": 128000.7, "maxOutput": 32000.4},
            {"maxContext": 100000.6},
        )
        self.assertEqual(applied["rawContext"], 128001)
        self.assertEqual(applied["contextWindow"], 100001)
        self.assertTrue(applied["contextCapped"])
        self.assertEqual(applied["rawOutput"], 32000)
        self.assertEqual(applied["maxOutput"], 32000)

    def test_yaml_scalar_quotes_unsafe_strings(self):
        self.assertEqual(yaml_scalar("openai-completions"), "openai-completions")
        self.assertEqual(yaml_scalar("Model: Pro"), '"Model: Pro"')
        self.assertEqual(yaml_scalar("true"), '"true"')
        self.assertEqual(yaml_scalar(128000), "128000")
        self.assertEqual(yaml_scalar("@cf/meta/llama"), '"@cf/meta/llama"')

    def test_mask_secret_text_hides_keys_in_json_and_toml(self):
        masked = mask_secret_text(
            '{"apiKey":"plain-secret-value","ANTHROPIC_AUTH_TOKEN":"abc"}\nexperimental_bearer_token = "toml-secret"\nsk-abcdefghijklmnop',
            ["another-secret"],
        )
        self.assertNotIn("plain-secret-value", masked)
        self.assertNotIn("toml-secret", masked)
        self.assertNotIn("sk-abcdefghijklmnop", masked)
        self.assertRegex(masked, r"••••")

    def test_enrich_model_keeps_provider_display_name_without_beautifying(self):
        with_name = enrich_model({"id": "deepseek/deepseek-v4.1-flash-1017", "displayName": "  Provider Name  "})
        self.assertEqual(with_name["displayName"], "Provider Name")
        self.assertEqual(with_name["displayNameSource"], "provider")
        without_name = enrich_model({"id": "deepseek/deepseek-v4.1-flash-1017"})
        self.assertEqual(without_name["displayName"], "deepseek/deepseek-v4.1-flash-1017")
        self.assertEqual(without_name["displayNameSource"], "derived")

    def test_capability_badges_keep_identical_labels(self):
        labels = lambda model: [badge["label"] for badge in capability_badges(model)]
        expected = ["多模态", "推理", "工具"]
        self.assertEqual(labels({"vision": True, "reasoning": True, "tools": True}), expected)
        self.assertEqual(labels({"vision": False, "reasoning": False, "tools": False}), expected)
        self.assertEqual(labels({"vision": None, "reasoning": None, "tools": None}), expected)

    def test_capability_badges_highlight_only_active_capabilities(self):
        classes = lambda model: [badge["cls"] for badge in capability_badges(model)]
        self.assertEqual(classes({"vision": True, "reasoning": True, "tools": True}), ["on", "reason", "on"])
        self.assertEqual(classes({"vision": None, "reasoning": False, "tools": None}), ["none", "none", "none"])
        self.assertEqual(
            classes({"vision": True, "sources": {"vision": "manual"}}),
            ["on", "none", "none"],
        )

    def test_normalize_reasoning_mode(self):
        self.assertEqual(normalize_reasoning_mode("on"), "on")
        self.assertEqual(normalize_reasoning_mode("off"), "off")
        self.assertEqual(normalize_reasoning_mode("follow"), "follow")
        self.assertEqual(normalize_reasoning_mode(None), "follow")
        self.assertEqual(normalize_reasoning_mode("bogus"), "follow")

    def test_merge_headers_removes_managed_and_keeps_unrelated(self):
        merged = merge_headers(
            {"X-Auth": "old", "X-Keep": "1", "X-Manual": "manual"},
            {"x-keep": "2"},
            ["x-auth", "x-keep"],
        )
        self.assertEqual(merged, {"X-Manual": "manual", "x-keep": "2"})
        self.assertEqual(merge_headers({"X-Manual": "manual"}, {}, ["x-auth"]), {"X-Manual": "manual"})

    def test_update_dsh_providers_refuses_inline_mappings(self):
        base = '- id: llm-pi-ai\n  name: "@deepseek-ai/dsh-llm-pi-ai"\n  config:\n'
        with self.assertRaisesRegex(ValueError, r"providers.*内联写法"):
            update_dsh_providers(f"{base}    providers: {{}}\n    other: keep\n", [])
        with self.assertRaisesRegex(ValueError, r"config.*内联写法"):
            update_dsh_providers('- id: llm-pi-ai\n  name: "@deepseek-ai/dsh-llm-pi-ai"\n  config: {}\n', [])

    def test_apply_reasoning_mode_overrides_on_copy(self):
        model = {"id": "m", "reasoning": False, "reasoningEfforts": ["low"], "sources": {"reasoning": "provider"}}
        on = apply_reasoning_mode(model, "on")
        self.assertTrue(on["reasoning"])
        self.assertEqual(on["reasoningEfforts"], ["low"])
        self.assertIsNot(on, model)
        self.assertFalse(model["reasoning"])
        off = apply_reasoning_mode(model, "off")
        self.assertFalse(off["reasoning"])
        self.assertNotIn("reasoningEfforts", off)
        self.assertEqual(model["reasoningEfforts"], ["low"])
        self.assertIs(apply_reasoning_mode(model, "follow"), model)

    def test_capability_modes_only_override_explicit_choices(self):
        model = {"vision": True, "tools": True}
        modes = normalize_capability_modes(
            {
                "vision": "off",
                "tools": "bogus",
                "video": "on",
                "pdf": "on",
                "structuredOutput": "on",
                "webSearch": "on",
            }
        )
        self.assertEqual(modes, {"vision": "off", "tools": "follow"})
        nxt = apply_capability_modes(model, modes)
        self.assertFalse(nxt["vision"])
        self.assertTrue(nxt["tools"])
        self.assertNotIn("video", nxt)
        self.assertNotIn("pdf", nxt)
        self.assertNotIn("structuredOutput", nxt)
        self.assertNotIn("webSearch", nxt)
        self.assertIsNot(nxt, model)
        self.assertTrue(model["vision"])

    def test_parse_yaml_reads_omp_style_yaml(self):
        source = "\r\n".join(
            [
                "---",
                "# header",
                "modelRoles:",
                "  default: old/model # inline",
                "providers:",
                "  gateway:",
                "    baseUrl: https://gateway.example/v1",
                "    api: openai-completions",
                '    apiKey: "!echo secret"',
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
                '        name: "Quoted # hash"',
                "    empty:",
                "    list: []",
                "flag: true",
                "count: 0x10",
                "ratio: 1.5e2",
                "nothing: ~",
                "...",
            ]
        )
        parsed = parse_yaml("\ufeff" + source, label="test.yml")
        self.assertTrue(parsed["hadComments"])
        value = parsed["value"]
        self.assertEqual(value["modelRoles"]["default"], "old/model")
        provider = value["providers"]["gateway"]
        self.assertEqual(provider["baseUrl"], "https://gateway.example/v1")
        self.assertEqual(provider["api"], "openai-completions")
        self.assertEqual(provider["apiKey"], "!echo secret")
        self.assertEqual(provider["headers"]["X-Team"], "infra")
        self.assertEqual(provider["headers"]["X-Note"], "line one\n# kept literal\nline three\n")
        self.assertEqual(provider["headers"]["X-Color"], "red#not-comment")
        self.assertEqual(provider["models"][0]["id"], "m1")
        self.assertEqual(provider["models"][0]["name"], "It's a model")
        self.assertEqual(provider["models"][0]["input"], ["text", "image"])
        self.assertEqual(provider["models"][0]["contextWindow"], 128000)
        self.assertEqual(provider["models"][0]["cost"], {"input": 2.5, "output": 10, "cacheRead": 1.25})
        self.assertEqual(provider["models"][1]["id"], "m2")
        self.assertEqual(provider["models"][1]["name"], "Quoted # hash")
        self.assertIsNone(provider["empty"])
        self.assertEqual(provider["list"], [])
        self.assertTrue(value["flag"])
        self.assertEqual(value["count"], 16)
        self.assertEqual(value["ratio"], 150)
        self.assertIsNone(value["nothing"])

        clean = parse_yaml("providers:\n  p:\n    models: []\n", label="clean.yml")
        self.assertFalse(clean["hadComments"])
        self.assertEqual(clean["value"], {"providers": {"p": {"models": []}}})
        self.assertEqual(parse_yaml("note: >-\n  first\n  second\n\n  third\n")["value"]["note"], "first second\nthird")
        self.assertEqual(parse_yaml("name: a:b\nurl: \"http://x/#frag\"\n")["value"]["name"], "a:b")
        self.assertEqual(parse_yaml("url: \"http://x/#frag\"\n")["value"]["url"], "http://x/#frag")

    def test_stringify_yaml_round_trips_models_with_safe_quoting(self):
        doc = {
            "providers": {
                "Gateway Chat": {
                    "baseUrl": "https://gateway.example/v1",
                    "api": "openai-completions",
                    "apiKey": "!echo secret",
                    "headers": {"X-Team": "infra: platform", "X-Empty": ""},
                    "models": [
                        {
                            "id": "mock-vision-1",
                            "name": "Model: One",
                            "reasoning": True,
                            "input": ["text", "image"],
                            "supportsTools": False,
                            "contextWindow": 200000,
                            "maxTokens": 32000,
                            "cost": {"input": 1.5, "output": 10, "cacheRead": 0, "cacheWrite": 0},
                        }
                    ],
                }
            },
            "weird": ["true", "123", "0x10", "- dash", "a: b", "#tag", "@home", "...", "yes", "a\nb"],
            "emptyObject": {},
            "emptyArray": [],
            "nullValue": None,
        }
        text = stringify_yaml(doc)
        self.assertRegex(text, r'"Gateway Chat":')
        self.assertRegex(text, r'apiKey: "!echo secret"')
        self.assertRegex(text, r'name: "Model: One"')
        self.assertRegex(text, r'X-Empty: ""')
        parsed = parse_yaml(text, label="roundtrip.yml")
        self.assertFalse(parsed["hadComments"])
        self.assertEqual(parsed["value"], doc)
        self.assertEqual(stringify_yaml(parsed["value"]), text)

    def test_parse_yaml_rejects_anchors_aliases_tags_and_malformed_input(self):
        inputs = [
            "providers:\n  a: &base\n    baseUrl: x\n",
            "providers:\n  a: *base\n",
            "providers:\n  a: !!str x\n",
            "tags: [&a x]\n",
            "providers:\n\ta: 1\n",
            "providers:\n  a: 1\n b: 2\n",
            'name: "unterminated\n',
            'name: "\\q"\n',
            'name: "x" y\n',
            "list: [a, b\n",
        ]
        for text in inputs:
            with self.assertRaisesRegex(UserError, r"bad\.yml 解析失败", msg=text):
                parse_yaml(text, label="bad.yml")

    def test_config_paths_resolves_omp_env_overrides_and_profiles(self):
        home = os.path.abspath("D:/tmp/modelport-home")
        plain = config_paths(home, {})
        self.assertEqual(plain["omp"]["dir"], os.path.join(home, ".omp", "agent"))
        self.assertEqual(plain["omp"]["models"], os.path.join(home, ".omp", "agent", "models.yml"))
        self.assertEqual(plain["omp"]["modelsYaml"], os.path.join(home, ".omp", "agent", "models.yaml"))

        renamed = config_paths(home, {"PI_CONFIG_DIR": ".omp-dev"})
        self.assertEqual(renamed["omp"]["models"], os.path.join(home, ".omp-dev", "agent", "models.yml"))

        custom_agent = config_paths(home, {"PI_CODING_AGENT_DIR": os.path.join(home, "custom-agent")})
        self.assertEqual(custom_agent["omp"]["dir"], os.path.join(home, "custom-agent"))

        profiled = config_paths(
            home,
            {
                "PI_CONFIG_DIR": ".omp-dev",
                "OMP_PROFILE": "work",
                "PI_PROFILE": "ignored",
                "PI_CODING_AGENT_DIR": os.path.join(home, "custom-agent"),
            },
        )
        self.assertEqual(profiled["omp"]["dir"], os.path.join(home, ".omp-dev", "profiles", "work", "agent"))
        self.assertEqual(
            profiled["omp"]["models"], os.path.join(home, ".omp-dev", "profiles", "work", "agent", "models.yml")
        )

        pi_profile = config_paths(home, {"PI_PROFILE": "legacy"})
        self.assertEqual(pi_profile["omp"]["dir"], os.path.join(home, ".omp", "profiles", "legacy", "agent"))
        empty_omp_profile = config_paths(home, {"OMP_PROFILE": "", "PI_PROFILE": "legacy"})
        self.assertEqual(empty_omp_profile["omp"]["dir"], os.path.join(home, ".omp", "agent"))
        invalid_profile = config_paths(home, {"OMP_PROFILE": "Bad/Name"})
        self.assertEqual(invalid_profile["omp"]["dir"], os.path.join(home, ".omp", "agent"))
        explicit_default = config_paths(home, {"OMP_PROFILE": "default"})
        self.assertEqual(explicit_default["omp"]["dir"], os.path.join(home, ".omp", "agent"))

    def test_config_paths_resolves_vscode_user_config_inside_home(self):
        home = os.path.abspath("D:/tmp/modelport-home")
        plain = config_paths(home, {})
        self.assertEqual(plain["vscode"]["config"], os.path.join(plain["vscode"]["dir"], "chatLanguageModels.json"))
        self.assertTrue(plain["vscode"]["config"].endswith(os.path.join("Code", "User", "chatLanguageModels.json")))
        self.assertTrue(plain["vscode"]["config"].startswith(home))
        if sys.platform.startswith("win"):
            appdata = os.path.join(home, "RoamingData")
            custom = config_paths(home, {"APPDATA": appdata})
            self.assertEqual(custom["vscode"]["config"], os.path.join(appdata, "Code", "User", "chatLanguageModels.json"))
            outside = config_paths(home, {"APPDATA": os.path.abspath("C:/OutsideAppData")})
            self.assertTrue(outside["vscode"]["config"].startswith(home))


class _FakeVar:
    def __init__(self, value: Any = ""):
        self.value = value
        self.listeners: list[Any] = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in list(self.listeners):
            callback()

    def trace_add(self, _mode, callback):
        self.listeners.append(callback)


class _FakeWidget:
    def __init__(self, text="", style=""):
        self.options = {"text": text, "style": style}

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def cget(self, key):
        return self.options.get(key)


class TokenPresetTests(unittest.TestCase):
    def _make_model_dialog(self, ctx="", out="", limits=None):
        dialog = cast(Any, ModelDialog.__new__(ModelDialog))
        dialog.context_var = _FakeVar(ctx)
        dialog.output_var = _FakeVar(out)
        dialog.name_var = _FakeVar("Demo Model")
        dialog.vision_var = _FakeVar(True)
        dialog.reasoning_var = _FakeVar(False)
        dialog.tools_var = _FakeVar(True)
        dialog.limit_note_label = _FakeWidget()
        dialog.result_label = _FakeWidget()
        for attr in ("save_btn", "reset_btn", "chat_btn", "vision_btn"):
            setattr(dialog, attr, _FakeWidget())
        dialog.model_id = "m1"
        dialog.connection = {"id": "c1", "overrides": {}}
        dialog._busy = False
        dialog.closed = False
        dialog.close = lambda: setattr(dialog, "closed", True)
        requests: list[tuple[str, dict]] = []
        edited: list[tuple[str, str]] = []

        def fake_put(url, body):
            requests.append((url, body))
            return {"status": 200}

        dialog.app = SimpleNamespace(
            limits=limits if limits is not None else {"maxContext": 0, "maxOutput": 0},
            api=SimpleNamespace(put=fake_put),
            run_async=lambda work, ok, _fail: ok(work()),
            after_model_edited=lambda mid, msg: edited.append((mid, msg)),
        )
        dialog.context_var.trace_add("write", dialog._refresh_limit_note)
        dialog.output_var.trace_add("write", dialog._refresh_limit_note)
        dialog._refresh_limit_note()
        return dialog, requests, edited

    def _make_targets_mixin(self):
        mixer = cast(Any, TargetsMixin.__new__(TargetsMixin))
        mixer.limits = {"maxContext": 0, "maxOutput": 0, "contextMode": "input", "contextIncludesOutput": True}
        mixer.max_context_var = _FakeVar("")
        mixer.max_output_var = _FakeVar("")
        mixer.max_context_entry = object()
        mixer.max_output_entry = object()
        mixer.context_preview = _FakeWidget()
        mixer.max_preview = _FakeWidget()
        mixer.reasoning_mode = "on"
        mixer.capability_modes = {"vision": "follow", "tools": "on"}
        mixer._reasoning_var = _FakeVar("开启")
        mixer._vision_var = _FakeVar("跟随")
        mixer._tools_var = _FakeVar("开启")
        focus_box = {"current": None}
        mixer.root = SimpleNamespace(focus_get=lambda: focus_box["current"])
        changed: list[bool] = []
        mixer.handle_options_changed = lambda refresh_models=False: changed.append(bool(refresh_models))
        mixer._refresh_context_preview()
        mixer._refresh_max_preview()
        return mixer, focus_box, changed

    def test_preset_lists_have_valid_bounds_and_sorted_tiers(self):
        self.assertIsNone(MODEL_CONTEXT_PRESETS[0][1])
        self.assertIsNone(MODEL_OUTPUT_PRESETS[0][1])
        for presets, low, high in (
            (MODEL_CONTEXT_PRESETS[1:], 1000, 20_000_000),
            (MODEL_OUTPUT_PRESETS[1:], 128, 20_000_000),
        ):
            values = [value for _label, value in presets if value is not None]
            self.assertTrue(all(low <= v <= high for v in values))
            self.assertEqual(values, sorted(set(values)))
        for presets in (EXPORT_CONTEXT_PRESETS, EXPORT_OUTPUT_PRESETS):
            self.assertEqual(presets[0], ("不限制", 0))
            values = [value for _label, value in presets[1:]]
            self.assertTrue(all(0 < v <= 20_000_000 for v in values))
            self.assertEqual(values, sorted(set(values)))
        for presets in (MODEL_CONTEXT_PRESETS, MODEL_OUTPUT_PRESETS, EXPORT_CONTEXT_PRESETS, EXPORT_OUTPUT_PRESETS):
            self.assertEqual(len(preset_labels(presets)), len({label for label, _ in presets}))

    def test_match_token_preset_maps_labels_exactly(self):
        self.assertEqual(match_token_preset(MODEL_CONTEXT_PRESETS, " 128K · 131,072 "), (True, 131072))
        self.assertEqual(match_token_preset(MODEL_CONTEXT_PRESETS, "跟随提供商"), (True, None))
        self.assertEqual(match_token_preset(EXPORT_CONTEXT_PRESETS, "不限制"), (True, 0))
        self.assertEqual(match_token_preset(MODEL_OUTPUT_PRESETS, "999K"), (False, None))

    def test_build_model_limit_preview_formats_caps_and_provider_fallback(self):
        self.assertEqual(
            build_model_limit_preview(131072, 8192, 0, 0),
            "导出限制预览：上下文 131,072 / 输出 8,192",
        )
        capped = build_model_limit_preview(200000, 32768, 131072, 16384)
        self.assertIn("上下文 131,072 ↓", capped)
        self.assertIn("输出 16,384 ↓", capped)
        self.assertIn("截断", capped)
        fallback = build_model_limit_preview(None, None, 131072, 0)
        self.assertIn("上下文 提供商原值（上限 131,072）", fallback)
        self.assertIn("输出 提供商原值", fallback)

    def test_model_dialog_live_preview_refreshes_on_input_and_preset(self):
        dialog, _requests, _edited = self._make_model_dialog(
            ctx="131072", out="8192", limits={"maxContext": 100000, "maxOutput": 0}
        )
        self.assertIn("上下文 100,000 ↓", dialog.limit_note_label.cget("text"))
        self.assertIn("输出 8,192", dialog.limit_note_label.cget("text"))

        dialog.context_var.set("65536")
        self.assertIn("上下文 65,536", dialog.limit_note_label.cget("text"))
        self.assertEqual(dialog.limit_note_label.cget("style"), "CardFaint.TLabel")

        dialog.context_var.set("128K · 131,072")
        ModelDialog._apply_model_preset(dialog.context_var, MODEL_CONTEXT_PRESETS)
        self.assertEqual(dialog.context_var.get(), "131072")

        dialog.context_var.set("跟随提供商")
        ModelDialog._apply_model_preset(dialog.context_var, MODEL_CONTEXT_PRESETS)
        self.assertEqual(dialog.context_var.get(), "")
        self.assertIn("提供商原值", dialog.limit_note_label.cget("text"))

        dialog.context_var.set("abc")
        self.assertEqual(dialog.limit_note_label.cget("style"), "CardWarn.TLabel")
        self.assertIn("必须是整数", dialog.limit_note_label.cget("text"))

        dialog.context_var.set("32768")
        dialog.output_var.set("65536")
        self.assertEqual(dialog.limit_note_label.cget("style"), "CardDanger.TLabel")
        self.assertIn("最大输出超过上下文窗口", dialog.limit_note_label.cget("text"))

    def test_model_dialog_save_omits_blank_fields_instead_of_writing_null(self):
        dialog, requests, edited = self._make_model_dialog(ctx="", out="")
        dialog._save()
        self.assertEqual(len(requests), 1)
        _url, body = requests[0]
        patch = body["overrides"]["m1"]
        self.assertNotIn("contextWindow", patch)
        self.assertNotIn("maxOutput", patch)
        provider_model = {"id": "m1", "contextWindow": 200000, "maxOutput": 8192}
        effective = apply_overrides(provider_model, patch)
        self.assertEqual(effective["contextWindow"], 200000)
        self.assertEqual(effective["maxOutput"], 8192)
        self.assertEqual(len(edited), 1)

    def test_model_dialog_save_accepts_commas_and_presets_and_blocks_output_above_context(self):
        dialog, requests, _edited = self._make_model_dialog(ctx="65,536", out="8,192")
        dialog._save()
        patch = requests[0][1]["overrides"]["m1"]
        self.assertEqual(patch["contextWindow"], 65536)
        self.assertEqual(patch["maxOutput"], 8192)

        dialog.closed = False
        dialog._busy = False
        dialog.context_var.set("32,768")
        dialog.output_var.set("65,536")
        dialog._save()
        self.assertEqual(len(requests), 1)
        self.assertIn("不能超过上下文窗口", dialog.result_label.cget("text"))
        self.assertFalse(dialog._busy)

        dialog.output_var.set("4,096")
        with self.assertRaises(ValueError):
            ModelDialog._parse_optional_int("500", "上下文 tokens", 1000, 20_000_000)

    def test_targets_limit_commit_supports_presets_blank_commas_and_invalid_revert(self):
        mixer, focus_box, changed = self._make_targets_mixin()

        mixer.max_context_var.set("128K · 131,072")
        mixer._commit_max_context()
        self.assertEqual(mixer.limits["maxContext"], 131072)
        self.assertEqual(mixer.max_context_var.get(), "131,072")
        self.assertEqual(mixer.context_preview.cget("text"), "≤ 131,072")
        self.assertEqual(changed, [True])

        mixer.max_context_var.set("不限制")
        mixer._commit_max_context()
        self.assertEqual(mixer.limits["maxContext"], 0)
        self.assertEqual(mixer.max_context_var.get(), "")
        self.assertEqual(mixer.context_preview.cget("text"), "不限制")

        mixer.max_context_var.set("65,536")
        mixer._commit_max_context()
        self.assertEqual(mixer.limits["maxContext"], 65536)
        self.assertEqual(mixer.max_context_var.get(), "65,536")

        mixer.max_context_var.set("abc")
        mixer._commit_max_context()
        self.assertEqual(mixer.limits["maxContext"], 65536)
        self.assertEqual(mixer.max_context_var.get(), "65,536")

        mixer.max_output_var.set("16K · 16,384")
        mixer._commit_max_output()
        self.assertEqual(mixer.limits["maxOutput"], 16384)
        self.assertEqual(mixer.max_output_var.get(), "16,384")
        self.assertEqual(mixer.max_preview.cget("text"), "≤ 16,384")

        mixer.max_output_var.set("0")
        mixer._commit_max_output()
        self.assertEqual(mixer.limits["maxOutput"], 0)
        self.assertEqual(mixer.max_output_var.get(), "")

        focus_box["current"] = mixer.max_context_entry
        mixer.max_context_var.set("12")
        mixer.limits["maxContext"] = 131072
        mixer._sync_limits_ui()
        self.assertEqual(mixer.max_context_var.get(), "12")

        focus_box["current"] = None
        mixer._sync_limits_ui()
        self.assertEqual(mixer.max_context_var.get(), "131,072")


class TooltipTests(unittest.TestCase):
    def _fake_widget(self):
        handlers: dict[str, Any] = {}
        pending: dict[str, Any] = {}
        cancelled: list[str] = []

        def fake_after(delay, callback):
            key = f"after-{len(pending) + 1}"
            pending[key] = (delay, callback)
            return key

        widget = SimpleNamespace(
            handlers=handlers,
            pending=pending,
            cancelled=cancelled,
            bind=lambda event, cb, add=None: handlers.__setitem__(event, cb),
            after=fake_after,
            after_cancel=lambda key: (cancelled.append(key), pending.pop(key, None)),
        )
        return widget, handlers, pending, cancelled

    def test_tooltip_palette_is_soft_light(self):
        self.assertEqual(TOOLTIP_BG, "#F8FAFC")
        self.assertEqual(TOOLTIP_FG, "#334155")
        self.assertEqual(TOOLTIP_BORDER, BORDER)
        # 柔和的浅色气泡，不再是高反差黑底白字
        self.assertNotEqual(TOOLTIP_BG, "#222C36")
        self.assertNotEqual(TOOLTIP_FG, "#FFFFFF")

    def test_tooltip_delays_show_and_cancels_on_leave(self):
        widget, handlers, pending, cancelled = self._fake_widget()
        tip = Tooltip(widget, "提示文本", delay=450)
        tip._show = mock.Mock()  # 避免无头环境下创建真实 Toplevel

        handlers["<Enter>"]()
        self.assertEqual(len(pending), 1)
        delay = next(iter(pending.values()))[0]
        self.assertEqual(delay, 450)
        tip._show.assert_not_called()

        handlers["<Leave>"]()
        self.assertEqual(len(pending), 0)
        self.assertEqual(len(cancelled), 1)
        tip._show.assert_not_called()

    def test_tooltip_click_suppresses_until_mouse_leaves(self):
        widget, handlers, pending, _cancelled = self._fake_widget()
        tip = Tooltip(widget, "提示文本", delay=10)
        fake_tip_window = mock.Mock()
        tip.tip = fake_tip_window

        handlers["<ButtonPress>"]()
        self.assertTrue(tip._suppressed)
        self.assertIsNone(tip.tip)
        fake_tip_window.destroy.assert_called_once()

        handlers["<Enter>"]()
        self.assertEqual(len(pending), 0)

        handlers["<Leave>"]()
        self.assertFalse(tip._suppressed)
        self.assertFalse(tip._hovering)

        handlers["<Enter>"]()
        self.assertEqual(len(pending), 1)

    def test_tooltip_combobox_events_and_destroy_clean_up(self):
        widget, handlers, _pending, _cancelled = self._fake_widget()
        tip = Tooltip(widget, "提示文本", delay=10)
        tip._show = mock.Mock()

        handlers["<Enter>"]()
        handlers["<<ComboboxSelected>>"]()
        self.assertEqual(len(tip.widget.pending), 0)

        handlers["<Enter>"]()
        tip.tip = mock.Mock()
        handlers["<Destroy>"](SimpleNamespace(widget=widget))
        self.assertIsNone(tip.tip)
        self.assertEqual(len(tip.widget.pending), 0)


class FitWindowToWorkAreaTests(unittest.TestCase):
    def test_normal_screen_keeps_desired_size_and_centering(self):
        work = (0, 0, 2560, 1528)
        anchor = (400, 300, 1800, 1100)
        side, top_off = 11, 45
        w, h, gx, gy = fit_window_to_work_area(960, 705, anchor, work, 24, 540, 360, outer_insets=(side, top_off))
        self.assertEqual((w, h), (960, 705))
        self.assertEqual(gx + side, 400 + (1800 - 960) // 2)
        self.assertEqual(gy + top_off, 300 + (1100 - 705) // 2)

    def test_small_high_dpi_work_area_clamps_outer_frame_inside_work(self):
        cases = [
            ((0, 0, 1366, 728), (120, 40, 1100, 600), 8, 30),    # 768p @125% work area
            ((0, 0, 1920, 1032), (100, 10, 1700, 960), 11, 45),  # 1080p @150%
            ((0, 0, 2560, 1368), (40, 30, 2400, 1250), 15, 60),  # 1440p @200%
            ((-1920, 0, 1920, 1040), (-1700, 50, 1500, 900), 11, 45),  # 副屏负坐标工作区
        ]
        for work, anchor, side, top_off in cases:
            margin = 24
            bottom = side + 2
            for desired_w, desired_h in ((960, 990), (1280, 1320)):
                w, h, gx, gy = fit_window_to_work_area(
                    desired_w, desired_h, anchor, work, margin, 540, 360, outer_insets=(side, top_off)
                )
                # Outer frame stays strictly inside work area with margin
                self.assertGreaterEqual(gx, work[0] + margin)
                self.assertGreaterEqual(gy, work[1] + margin)
                self.assertLessEqual(gx + w + 2 * side, work[0] + work[2] - margin + 1)
                self.assertLessEqual(gy + h + top_off + bottom, work[1] + work[3] - margin + 1)


if __name__ == "__main__":
    unittest.main()
