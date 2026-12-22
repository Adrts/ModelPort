"""End-to-end API tests (ported from api.test.mjs)."""
from __future__ import annotations

import copy
import json
import os
import random
import re
import shutil
import string
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modelport.core.util import UserError
from modelport.core.yaml import parse_yaml
from tests.support.mock_provider import start_mock_provider


def find_item(items: Any, key: str, value: Any) -> Any:
    for item in items:
        if isinstance(item, dict) and item.get(key) == value:
            return item
    return None


def read_text(path: Any) -> str:
    return Path(path).read_bytes().decode("utf-8")


def write_text(path: Any, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as handle:
        handle.write(text.encode("utf-8"))


def json_text(value: Any, pretty: bool = False) -> str:
    if pretty:
        return json.dumps(value, ensure_ascii=False, indent=2)
    return json.dumps(value, ensure_ascii=False)


class ApiTests(unittest.TestCase):
    mock: Any = None
    app: Any = None
    openai_connection: Any = None
    temp_root: Path
    home: str
    data_dir: str

    @classmethod
    def setUpClass(cls):
        cls.mock = start_mock_provider()
        suffix = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(6))
        cls.temp_root = ROOT / ".tmp" / f"run-{int(time.time() * 1000)}-{suffix}"
        cls.home = str(cls.temp_root / "home")
        cls.data_dir = str(cls.temp_root / "data")
        Path(cls.home).mkdir(parents=True, exist_ok=True)
        Path(cls.data_dir).mkdir(parents=True, exist_ok=True)

        env_keys = [
            "AMC_HOME",
            "AMC_DATA_DIR",
            "DSH_PROFILE_DIR",
            "ZCODE_PERSONAL_PROVIDER_CONFIG_FILE",
            "PI_CONFIG_DIR",
            "PI_CODING_AGENT_DIR",
            "OMP_PROFILE",
            "PI_PROFILE",
            "XDG_CONFIG_HOME",
            "MIMOCODE_HOME",
            "DSH_HOME",
            "DSH_PROFILE",
        ]
        cls._env_backup = {key: os.environ.get(key) for key in env_keys}
        os.environ["AMC_HOME"] = cls.home
        os.environ["AMC_DATA_DIR"] = cls.data_dir
        os.environ["DSH_PROFILE_DIR"] = os.path.join(cls.home, ".dsh", "profiles", "desktop")
        # ZCode 桌面端会向子进程注入该变量；测试里必须指向临时 home，避免读到真实配置。
        os.environ["ZCODE_PERSONAL_PROVIDER_CONFIG_FILE"] = os.path.join(
            cls.home, ".zcode", "v2", "provider_config.json"
        )
        # OMP 沿用 Pi 的环境变量名；显式固定到临时 home，避免读到宿主机真实配置。
        os.environ["PI_CONFIG_DIR"] = ".omp"
        for key in (
            "PI_CODING_AGENT_DIR",
            "OMP_PROFILE",
            "PI_PROFILE",
            "XDG_CONFIG_HOME",
            "MIMOCODE_HOME",
            "DSH_HOME",
            "DSH_PROFILE",
        ):
            os.environ.pop(key, None)

        from modelport.api import create_core

        cls.app = create_core()
        cls.openai_connection = None

    @classmethod
    def tearDownClass(cls):
        if cls.mock is not None:
            cls.mock.close()
        shutil.rmtree(cls.temp_root, ignore_errors=True)
        for key, value in cls._env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def request(self, pathname: str, method: str = "GET", body: Any = None) -> tuple[int, Any]:
        try:
            result = self.app["dispatch"](method, pathname, {} if body is None else body)
            payload = result.get("payload")
            return result["status"], payload
        except UserError as error:
            status = getattr(error, "status", None) or 500
            payload = {
                "error": {
                    "message": error.message or "服务器内部错误",
                    "code": error.code or "internal_error",
                }
            }
            if error.details is not None:
                payload["error"]["details"] = error.details
            return status, payload
        except Exception as error:  # noqa: BLE001
            status = getattr(error, "status", None)
            status = int(status) if status else 500
            return status, {
                "error": {
                    "message": str(error) or "服务器内部错误",
                    "code": getattr(error, "code", None) or "internal_error",
                }
            }

    def create_connection(self, body: Any) -> dict[str, Any]:
        status, payload = self.request("/api/connections", method="POST", body=body)
        self.assertEqual(status, 201, json_text(payload))
        return payload["connection"]

    def discover(self, connection: Any) -> dict[str, Any]:
        status, payload = self.request(
            f"/api/connections/{connection['id']}/discover", method="POST", body={}
        )
        self.assertEqual(status, 200, json_text(payload))
        return payload

    def plan(self, body: Any) -> tuple[int, Any]:
        return self.request("/api/plan", method="POST", body=body)

    # 1
    def test_001_bootstrap_exposes_seven_targets_and_provider_only_metadata(self):
        status, payload = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(payload["app"]["name"], "ModelPort")
        self.assertEqual(len(payload["targets"]), 7)
        self.assertEqual(
            sorted(t["id"] for t in payload["targets"]),
            ["dsh", "mimo", "omp", "opencode", "pi", "vscode", "zcode"],
        )
        dsh = find_item(payload["targets"], "id", "dsh")
        self.assertEqual(dsh["defaults"], {"enabled": True, "keyMode": "env", "configPath": ""})
        self.assertEqual(dsh["keyModes"], ["env", "none"])
        self.assertEqual(dsh["mark"], "DSH")
        self.assertIn("apiKeyEnv", dsh["hint"])
        mimo = find_item(payload["targets"], "id", "mimo")
        self.assertEqual(mimo["defaults"], {"enabled": True, "keyMode": "literal", "configPath": ""})
        self.assertEqual(mimo["mark"], "MiMo")
        self.assertIn("anthropic", mimo["compatibleProtocols"])
        self.assertIn("mimocode", mimo["path"])
        self.assertRegex(mimo["path"], r"mimocode\.jsonc?$")
        omp = find_item(payload["targets"], "id", "omp")
        self.assertEqual(omp["defaults"], {"enabled": True, "keyMode": "literal", "configPath": ""})
        self.assertEqual(omp["keyModes"], ["literal", "env", "none"])
        self.assertEqual(omp["mark"], "OMP")
        self.assertEqual(omp["keyModeLabels"]["env"], "写入环境变量名")
        self.assertIn("Oh My Pi", omp["name"])
        self.assertTrue(omp["path"].endswith(os.path.join(".omp", "agent", "models.yml")))
        self.assertEqual(omp["exists"], False)
        self.assertIn("anthropic", omp["compatibleProtocols"])
        self.assertIn("openai-responses", omp["compatibleProtocols"])
        zcode = find_item(payload["targets"], "id", "zcode")
        self.assertEqual(zcode["defaults"], {"enabled": True, "keyMode": "literal", "configPath": ""})
        self.assertEqual(zcode["keyModes"], ["literal", "none"])
        self.assertEqual(zcode["mark"], "Z")
        self.assertIn("anthropic", zcode["compatibleProtocols"])
        self.assertIn("openai-responses", zcode["compatibleProtocols"])
        self.assertTrue(zcode["path"].endswith(os.path.join(".zcode", "v2", "provider_config.json")))
        self.assertEqual(zcode["exists"], False)
        vscode = find_item(payload["targets"], "id", "vscode")
        self.assertEqual(vscode["defaults"], {"enabled": True, "keyMode": "literal", "configPath": ""})
        self.assertEqual(vscode["keyModes"], ["literal", "none"])
        self.assertEqual(vscode["keyModeLabels"]["literal"], "明文写入请求头")
        self.assertEqual(vscode["mark"], "VS")
        self.assertIn("anthropic", vscode["compatibleProtocols"])
        self.assertIn("openai-responses", vscode["compatibleProtocols"])
        self.assertTrue(
            vscode["path"].endswith(os.path.join("Code", "User", "chatLanguageModels.json"))
        )
        self.assertTrue(vscode["path"].startswith(self.home))
        self.assertEqual(vscode["exists"], False)
        self.assertEqual(
            [p["id"] for p in payload["protocols"]],
            ["openai-chat", "openai-responses", "anthropic"],
        )
        self.assertTrue(all(p.get("short") and p.get("hint") for p in payload["protocols"]))
        self.assertNotIn("catalog", payload)
        self.assertTrue(payload["app"]["home"].endswith("home"))
        status, payload = self.request("/api/unknown")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")

    # 2
    def test_002_discovers_openai_compatible_models_and_keeps_provider_values_as_is(self):
        connection = self.create_connection(
            {
                "label": "Mock Provider",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.assertEqual(connection["providerId"], "mock-provider")
        self.assertEqual(connection["hasKey"], True)
        self.assertNotIn("test-key", json_text(connection))

        result = self.discover(connection)
        self.assertEqual(result["count"], 10)
        self.assertEqual(result["endpoint"], f"{self.mock.url}/v1/models")
        self.assertTrue(any("报成" in warning for warning in result["warnings"]))

        models = result["connection"]["models"]
        vision = find_item(models, "id", "mock-vision-1")
        self.assertEqual(vision["contextWindow"], 200000)
        self.assertEqual(vision["maxOutput"], 32000)
        self.assertEqual(vision["vision"], True)
        self.assertEqual(vision["reasoning"], True)
        self.assertEqual(vision["tools"], True)
        self.assertEqual(vision["sources"]["contextWindow"], "provider")

        flat = find_item(models, "id", "flat-a")
        self.assertEqual(flat["contextWindow"], 999999)
        self.assertEqual(flat["maxOutput"], 32768)
        self.assertEqual(flat["sources"]["contextWindow"], "provider")
        self.assertNotIn("contextWindow", flat["estimated"])

        text = find_item(models, "id", "mock-text-1")
        self.assertIsNone(text["vision"])
        self.assertEqual(text["contextWindow"], 128000)

        embedding = find_item(models, "id", "text-embedding-3-large")
        self.assertEqual(embedding["type"], "other")

        self.__class__.openai_connection = connection

    # 3
    def test_003_rejects_providers_that_return_an_excessive_number_of_models(self):
        connection = self.create_connection(
            {
                "label": "Many Models",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/many/v1",
                "apiKey": "test-key",
            }
        )
        status, payload = self.request(
            f"/api/connections/{connection['id']}/discover", method="POST", body={}
        )
        self.assertEqual(status, 502, json_text(payload))
        self.assertRegex(payload["error"]["message"], r"5000")

    # 4
    def test_004_discovery_survives_non_finite_and_out_of_range_created_timestamps(self):
        connection = self.create_connection(
            {
                "label": "Weird Created",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/weird/v1",
                "apiKey": "test-key",
            }
        )
        result = self.discover(connection)
        models = result["connection"]["models"]
        self.assertIsNone(find_item(models, "id", "weird-inf")["createdAt"])
        self.assertIsNone(find_item(models, "id", "weird-huge")["createdAt"])
        self.assertEqual(
            find_item(models, "id", "weird-ok")["createdAt"], "2025-01-01T00:00:00.000Z"
        )

    # 5
    def test_005_probes_chat_and_vision_endpoints(self):
        connection = self.__class__.openai_connection
        status, payload = self.request(
            f"/api/connections/{connection['id']}/probe",
            method="POST",
            body={"modelId": "mock-vision-1", "kind": "chat"},
        )
        self.assertEqual(status, 200, json_text(payload))
        self.assertEqual(payload["result"]["ok"], True)

        status, payload = self.request(
            f"/api/connections/{connection['id']}/probe",
            method="POST",
            body={"modelId": "mock-text-1", "kind": "vision"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["supported"], False)

    # 6
    def test_006_vision_toggle_persists_and_is_exported(self):
        connection = self.__class__.openai_connection
        status, payload = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"vision": True}}},
        )
        self.assertEqual(status, 200, json_text(payload))
        model = find_item(payload["connection"]["models"], "id", "mock-text-1")
        self.assertEqual(model["vision"], True)
        self.assertEqual(model["sources"]["vision"], "manual")

        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "default": {"connectionId": connection["id"], "modelId": "mock-text-1"},
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"writeDefault": True, "keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"writeDefault": True, "keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        opencode = json.loads(find_item(plan_payload["plan"]["files"], "targetId", "opencode")["contentMasked"])
        self.assertEqual(
            opencode["providers"]["mock-provider"]["models"]["mock-text-1"]["capabilities"]["input"],
            ["text", "image"],
        )
        pi = json.loads(find_item(plan_payload["plan"]["files"], "targetId", "pi")["contentMasked"])
        self.assertEqual(
            find_item(pi["providers"]["mock-provider"]["models"], "id", "mock-text-1")["input"],
            ["text", "image"],
        )

        status, payload = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {}},
        )
        self.assertEqual(status, 200)
        self.assertIsNone(
            find_item(payload["connection"]["models"], "id", "mock-text-1")["vision"]
        )

    # 7
    def test_007_builds_opencode_and_pi_configs_without_touching_framework_defaults(self):
        connection = self.__class__.openai_connection
        status, plan_payload = self.plan(
            {
                "selections": [
                    {"connectionId": connection["id"], "modelIds": ["mock-vision-1", "mock-text-1"]}
                ],
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"keyMode": "literal"}},
                    {"id": "pi", "enabled": True, "options": {"keyMode": "literal"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        plan_data = plan_payload["plan"]
        self.assertEqual(len(plan_data["files"]), 2)

        for file_entry in plan_data["files"]:
            self.assertNotIn("test-key", file_entry["contentMasked"], f"key leaked in {file_entry['path']}")
            self.assertIn("••••", file_entry["contentMasked"], f"mask missing in {file_entry['path']}")

        opencode_file = find_item(plan_data["files"], "targetId", "opencode")
        parsed = json.loads(opencode_file["contentMasked"].replace("••••••••••••", "test-key"))
        self.assertEqual(
            parsed["providers"]["mock-provider"]["package"],
            "@opencode/ai/providers/openai-compatible",
        )
        self.assertIsNone(parsed.get("model"))
        self.assertEqual(
            parsed["providers"]["mock-provider"]["models"]["mock-vision-1"]["capabilities"]["input"],
            ["text", "image"],
        )
        self.assertEqual(
            parsed["providers"]["mock-provider"]["models"]["mock-vision-1"]["limit"],
            {"context": 200000, "output": 32000},
        )

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_data["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        self.assertEqual(len([r for r in apply_payload["results"] if r.get("applied")]), 2)

        opencode_text = read_text(os.path.join(self.home, ".config", "opencode", "opencode.json"))
        self.assertRegex(opencode_text, r'"mock-provider"')
        self.assertRegex(opencode_text, r"test-key")
        pi_models = read_text(os.path.join(self.home, ".pi", "agent", "models.json"))
        pi_doc = json.loads(pi_models)
        self.assertEqual(pi_doc["providers"]["mock-provider"]["api"], "openai-completions")
        self.assertEqual(
            find_item(pi_doc["providers"]["mock-provider"]["models"], "id", "mock-vision-1")[
                "contextWindow"
            ],
            200000,
        )
        self.assertEqual(
            find_item(pi_doc["providers"]["mock-provider"]["models"], "id", "mock-vision-1")["maxTokens"],
            32000,
        )
        with self.assertRaises(FileNotFoundError):
            read_text(os.path.join(self.home, ".pi", "agent", "settings.json"))

    # 8
    def test_008_builds_a_mimo_code_config_in_the_legacy_provider_format(self):
        connection = self.__class__.openai_connection
        mimo_file = os.path.join(self.home, ".config", "mimocode", "mimocode.jsonc")
        write_text(
            mimo_file,
            json_text(
                {
                    "$schema": "https://mimo.xiaomi.com/mimocode/config.json",
                    "model": "keep/this",
                    "provider": {
                        "mock-provider": {
                            "options": {"timeout": 1000},
                            "models": {"old-model": {"name": "Old"}},
                        },
                        "other-provider": {
                            "npm": "@ai-sdk/openai-compatible",
                            "options": {"baseURL": "https://other.example/v1"},
                            "models": {},
                        },
                    },
                },
                pretty=True,
            ),
        )

        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "targets": [{"id": "mimo", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        file_entry = find_item(plan_payload["plan"]["files"], "targetId", "mimo")
        self.assertEqual(file_entry["path"], mimo_file)
        self.assertNotIn("test-key", file_entry["contentMasked"])
        parsed = json.loads(file_entry["contentMasked"].replace("••••••••••••", "test-key"))
        self.assertEqual(parsed["$schema"], "https://mimo.xiaomi.com/mimocode/config.json")
        self.assertEqual(parsed["model"], "keep/this")
        provider = parsed["provider"]["mock-provider"]
        self.assertEqual(provider["npm"], "@ai-sdk/openai-compatible")
        self.assertEqual(provider["name"], "Mock Provider")
        self.assertEqual(provider["options"]["baseURL"], f"{self.mock.url}/v1")
        self.assertEqual(provider["options"]["apiKey"], "test-key")
        self.assertEqual(provider["options"]["timeout"], 1000)
        model = provider["models"]["mock-vision-1"]
        self.assertEqual(model["limit"], {"context": 200000, "output": 32000})
        self.assertEqual(model["tool_call"], True)
        self.assertEqual(model["attachment"], True)
        self.assertEqual(model["reasoning"], True)
        self.assertIsNone(provider["models"].get("old-model"))
        self.assertIsNone(parsed["provider"].get("other-provider"))

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_payload["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        text = read_text(mimo_file)
        self.assertRegex(text, r'"provider"')
        self.assertNotRegex(text, r'"providers"')

    # 9
    def test_009_maps_mimo_code_protocols_to_ai_sdk_packages_and_supports_env_keys(self):
        anthropic = self.create_connection(
            {
                "label": "Mock Claude",
                "protocol": "anthropic",
                "baseUrl": f"{self.mock.url}/anthropic",
                "apiKey": "anthropic-key",
                "keyEnv": "MOCK_CLAUDE_API_KEY",
            }
        )
        self.discover(anthropic)
        responses = self.create_connection(
            {
                "label": "Mock Responses Mimo",
                "protocol": "openai-responses",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.discover(responses)

        status, plan_payload = self.plan(
            {
                "selections": [
                    {"connectionId": anthropic["id"], "modelIds": ["mock-claude-3-5-sonnet"]},
                    {"connectionId": responses["id"], "modelIds": ["mock-vision-1"]},
                ],
                "targets": [{"id": "mimo", "enabled": True, "options": {"keyMode": "env"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        file_entry = find_item(plan_payload["plan"]["files"], "targetId", "mimo")
        self.assertNotIn("anthropic-key", file_entry["contentMasked"])
        self.assertNotIn("test-key", file_entry["contentMasked"])
        self.assertRegex(file_entry["contentMasked"], r"\{env:MOCK_CLAUDE_API_KEY\}")
        self.assertRegex(file_entry["contentMasked"], r"\{env:MOCK_RESPONSES_MIMO_API_KEY\}")
        parsed = json.loads(file_entry["contentMasked"])
        self.assertEqual(parsed["provider"]["mock-claude"]["npm"], "@ai-sdk/anthropic")
        self.assertEqual(parsed["provider"]["mock-claude"]["options"]["baseURL"], f"{self.mock.url}/anthropic/v1")
        self.assertEqual(parsed["provider"]["mock-responses-mimo"]["npm"], "@ai-sdk/openai")
        self.assertEqual(parsed["provider"]["mock-responses-mimo"]["options"]["baseURL"], f"{self.mock.url}/v1")

    # 10
    def test_010_builds_oh_my_pi_models_yml_and_preserves_unrelated_settings(self):
        connection = self.create_connection(
            {
                "label": "Mock OMP",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_OMP_API_KEY",
                "headers": {"X-Team": "infra"},
            }
        )
        self.discover(connection)
        file_path = os.path.join(self.home, ".omp", "agent", "models.yml")
        yaml_text = (
            "# user comment should warn when dropped\n"
            "modelRoles:\n"
            "  default: old/model\n"
            "providers:\n"
            f"  {connection['label']}:\n"
            "    baseUrl: https://stale.example/v1\n"
            "    api: openai-completions\n"
            "    customProviderField: keep-me\n"
            "    headers:\n"
            "      X-Existing: keep\n"
            "    models:\n"
            "      - id: stale-model\n"
            "  old-provider:\n"
            "    baseUrl: https://old.example/v1\n"
            "    api: openai-completions\n"
            "    models:\n"
            "      - id: old-model\n"
            "fallbackImageCountBudget: 7\n"
            "providerIcons:\n"
            f"  {connection['providerId']}: provider:openai\n"
        )
        write_text(file_path, yaml_text)
        selections = [{"connectionId": connection["id"], "modelIds": ["mock-vision-1", "mock-text-1"]}]
        status, plan_payload = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "omp", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        omp_file = find_item(plan_payload["plan"]["files"], "targetId", "omp")
        self.assertTrue(omp_file, json_text(plan_payload))
        self.assertEqual(omp_file["path"], file_path)
        self.assertEqual(omp_file["format"], "yaml")
        self.assertEqual(omp_file["status"], "update")
        self.assertNotIn("test-key", omp_file["contentMasked"])
        self.assertIn("••••••••••••", omp_file["contentMasked"])
        self.assertTrue(any("注释" in w for w in omp_file["warnings"]), json_text(omp_file["warnings"]))
        self.assertTrue(any("明文" in w for w in omp_file["warnings"]), json_text(omp_file["warnings"]))
        self.assertRegex(omp_file["contentMasked"], r"api: openai-completions")
        self.assertRegex(omp_file["contentMasked"], r"supportsTools: true")
        self.assertRegex(omp_file["contentMasked"], r"contextWindow: 200000")
        self.assertRegex(omp_file["contentMasked"], r"maxTokens: 32000")
        doc = parse_yaml(
            omp_file["contentMasked"].replace("••••••••••••", "test-key"), label=file_path
        )["value"]
        self.assertEqual(doc["modelRoles"]["default"], "old/model")
        self.assertEqual(doc["fallbackImageCountBudget"], 7)
        self.assertEqual(doc["providerIcons"][connection["providerId"]], "provider:openai")
        self.assertEqual(list(doc["providers"].keys()), ["Mock OMP"])
        self.assertEqual(connection["label"], "Mock OMP")
        provider = doc["providers"]["Mock OMP"]
        self.assertEqual(provider["baseUrl"], f"{self.mock.url}/v1")
        self.assertEqual(provider["api"], "openai-completions")
        self.assertEqual(provider["apiKey"], "test-key")
        self.assertEqual(provider["customProviderField"], "keep-me")
        self.assertEqual(provider["headers"], {"X-Existing": "keep", "X-Team": "infra"})
        self.assertEqual(sorted(m["id"] for m in provider["models"]), ["mock-text-1", "mock-vision-1"])
        vision = find_item(provider["models"], "id", "mock-vision-1")
        self.assertEqual(vision["name"], "Mock Vision One")
        self.assertEqual(vision["reasoning"], True)
        self.assertEqual(vision["input"], ["text", "image"])
        self.assertEqual(vision["supportsTools"], True)
        self.assertEqual(vision["contextWindow"], 200000)
        self.assertEqual(vision["maxTokens"], 32000)
        text = find_item(provider["models"], "id", "mock-text-1")
        self.assertNotIn("input", text)
        self.assertNotIn("reasoning", text)
        self.assertEqual(text["supportsTools"], True)
        self.assertEqual(text["contextWindow"], 128000)
        self.assertEqual(text["maxTokens"], 16384)

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_payload["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        written = read_text(file_path)
        self.assertNotRegex(written, r"old-provider|old-model|stale-model|user comment")
        saved = parse_yaml(written, label=file_path)["value"]
        self.assertEqual(saved["modelRoles"]["default"], "old/model")
        self.assertEqual(saved["providers"]["Mock OMP"]["apiKey"], "test-key")
        with self.assertRaises(FileNotFoundError):
            read_text(os.path.join(self.home, ".omp", "agent", "config.yml"))

        status, replan_payload = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "omp", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(replan_payload))
        again = find_item(replan_payload["plan"]["files"], "targetId", "omp")
        self.assertEqual(again["status"], "unchanged")

    # 11
    def test_011_maps_oh_my_pi_protocols_and_key_modes_without_leaking_secrets(self):
        env_connection = self.create_connection(
            {
                "label": "OMP Env",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_OMP_ENV_KEY",
            }
        )
        self.discover(env_connection)
        claude = self.create_connection(
            {
                "label": "OMP Claude",
                "protocol": "anthropic",
                "baseUrl": f"{self.mock.url}/anthropic",
                "apiKey": "anthropic-key",
                "keyEnv": "MOCK_OMP_CLAUDE_KEY",
            }
        )
        self.discover(claude)
        responses = self.create_connection(
            {
                "label": "OMP Responses",
                "protocol": "openai-responses",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.discover(responses)
        file_path = os.path.join(self.home, ".omp", "agent", "models.yml")
        selections = [
            {"connectionId": env_connection["id"], "modelIds": ["mock-text-1"]},
            {"connectionId": claude["id"], "modelIds": ["mock-claude-3-5-sonnet"]},
            {"connectionId": responses["id"], "modelIds": ["mock-vision-1"]},
        ]

        status, env_plan = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "omp", "enabled": True, "options": {"keyMode": "env"}}],
            }
        )
        self.assertEqual(status, 200, json_text(env_plan))
        env_file = find_item(env_plan["plan"]["files"], "targetId", "omp")
        for secret in ("test-key", "anthropic-key"):
            self.assertNotIn(secret, env_file["contentMasked"], secret)
        env_doc = parse_yaml(env_file["contentMasked"], label=file_path)["value"]
        self.assertEqual(
            sorted(env_doc["providers"].keys()), ["OMP Claude", "OMP Env", "OMP Responses"]
        )
        env_provider = env_doc["providers"]["OMP Env"]
        self.assertEqual(env_provider["apiKey"], "MOCK_OMP_ENV_KEY")
        self.assertEqual(env_provider["api"], "openai-completions")
        claude_provider = env_doc["providers"]["OMP Claude"]
        self.assertEqual(claude_provider["apiKey"], "MOCK_OMP_CLAUDE_KEY")
        self.assertEqual(claude_provider["api"], "anthropic-messages")
        self.assertEqual(claude_provider["auth"], "apiKey")
        self.assertEqual(claude_provider["baseUrl"], f"{self.mock.url}/anthropic")
        responses_provider = env_doc["providers"]["OMP Responses"]
        self.assertEqual(responses_provider["apiKey"], "OMP_RESPONSES_API_KEY")
        self.assertEqual(responses_provider["api"], "openai-responses")
        self.assertTrue(
            any("MOCK_OMP_ENV_KEY" in w and "启动 OMP 前" in w for w in env_file["warnings"]),
            json_text(env_file["warnings"]),
        )
        self.assertTrue(
            any("OMP_RESPONSES_API_KEY" in w and "启动 OMP 前" in w for w in env_file["warnings"]),
            json_text(env_file["warnings"]),
        )

        write_text(
            file_path,
            "providers:\n"
            f"  {env_connection['label']}:\n"
            "    baseUrl: https://stale.example/v1\n"
            "    api: openai-completions\n"
            "    apiKey: OLD_LITERAL_KEY\n"
            "    auth: oauth\n"
            "    models:\n"
            "      - id: stale-model\n",
        )
        status, none_plan = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "omp", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(none_plan))
        none_file = find_item(none_plan["plan"]["files"], "targetId", "omp")
        for secret in ("test-key", "anthropic-key", "OLD_LITERAL_KEY"):
            self.assertNotIn(secret, none_file["contentMasked"], secret)
        none_doc = parse_yaml(none_file["contentMasked"], label=file_path)["value"]
        self.assertEqual(none_doc["providers"]["OMP Env"]["auth"], "oauth")
        self.assertNotIn("apiKey", none_doc["providers"]["OMP Env"])
        self.assertEqual(none_doc["providers"]["OMP Claude"]["auth"], "none")
        self.assertEqual(none_doc["providers"]["OMP Responses"]["auth"], "none")
        self.assertNotIn("apiKey", none_doc["providers"]["OMP Responses"])
        self.assertTrue(
            any("未写入 API Key" in w for w in none_file["warnings"]),
            json_text(none_file["warnings"]),
        )

    # 12
    def test_012_refuses_to_rewrite_oh_my_pi_yaml_with_anchors_or_tags(self):
        connection = self.__class__.openai_connection
        file_path = os.path.join(self.home, ".omp", "agent", "models.yml")
        anchored = (
            "providers:\n"
            "  mock-provider: &base\n"
            "    baseUrl: https://anchor.example/v1\n"
            "    api: openai-completions\n"
            "    models: []\n"
            "  other-provider: *base\n"
        )
        write_text(file_path, anchored)
        try:
            status, payload = self.plan(
                {
                    "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                    "targets": [
                        {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
                        {"id": "omp", "enabled": True, "options": {"keyMode": "none"}},
                    ],
                }
            )
            self.assertEqual(status, 200, json_text(payload))
            target = find_item(payload["plan"]["targets"], "id", "omp")
            self.assertEqual(target["ok"], False)
            self.assertRegex(target["error"], r"锚点|别名|标签")
            self.assertIsNone(find_item(payload["plan"]["files"], "targetId", "omp"))
            self.assertEqual(read_text(file_path), anchored)
        finally:
            Path(file_path).unlink(missing_ok=True)

    # 13
    def test_013_writes_back_to_an_existing_oh_my_pi_models_yaml(self):
        connection = self.__class__.openai_connection
        directory = os.path.join(self.home, ".omp", "agent")
        yml = os.path.join(directory, "models.yml")
        yaml_path = os.path.join(directory, "models.yaml")
        Path(directory).mkdir(parents=True, exist_ok=True)
        Path(yml).unlink(missing_ok=True)
        write_text(yaml_path, "providers: {}\n")
        try:
            status, payload = self.plan(
                {
                    "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                    "targets": [{"id": "omp", "enabled": True, "options": {"keyMode": "none"}}],
                }
            )
            self.assertEqual(status, 200, json_text(payload))
            file_entry = find_item(payload["plan"]["files"], "targetId", "omp")
            self.assertEqual(file_entry["path"], yaml_path)
            status, state = self.request("/api/state")
            omp = find_item(state["targets"], "id", "omp")
            self.assertEqual(omp["path"], yaml_path)
            self.assertEqual(omp["exists"], True)
        finally:
            Path(yaml_path).unlink(missing_ok=True)

    # 14
    def test_014_writes_and_merges_zcode_provider_config_json_without_touching_other_rules(self):
        connection = self.__class__.openai_connection
        file_path = os.path.join(self.home, ".zcode", "v2", "provider_config.json")
        selections = [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}]

        def zcode_only(key_mode):
            return [{"id": "zcode", "enabled": True, "options": {"keyMode": key_mode}}]

        def zcode_file(payload):
            return find_item(payload["plan"]["files"], "targetId", "zcode")

        def rule_of(doc, provider_id):
            return find_item(doc["config"]["providerConfigRules"]["providerRules"], "providerId", provider_id)

        def unmask(content):
            return json.loads(content.replace("••••••••••••", "test-key"))

        status, created = self.plan({"selections": selections, "targets": zcode_only("literal")})
        self.assertEqual(status, 200, json_text(created))
        self.assertEqual(
            len([f for f in created["plan"]["files"] if f["targetId"] == "zcode"]), 1
        )
        self.assertEqual(zcode_file(created)["path"], file_path)
        self.assertEqual(zcode_file(created)["status"], "new")
        self.assertNotIn("test-key", zcode_file(created)["contentMasked"])
        fresh = unmask(zcode_file(created)["contentMasked"])
        self.assertEqual(
            fresh,
            {
                "schemaVersion": 1,
                "config": {
                    "providerOrder": ["mock-provider"],
                    "providerConfigRules": {
                        "providerRules": [
                            {
                                "providerId": "mock-provider",
                                "providerName": "Mock Provider",
                                "config": {
                                    "group": "standard-personal",
                                    "access": {"type": "api-key", "apiKey": "test-key"},
                                    "api": {
                                        "type": "openai-chat-completions",
                                        "baseUrl": f"{self.mock.url}/v1",
                                    },
                                    "personalModelIds": ["mock-vision-1"],
                                    "modelOrder": ["mock-vision-1"],
                                },
                            }
                        ]
                    },
                    "modelConfigRules": {
                        "providerModelRules": [
                            {
                                "modelId": "mock-vision-1",
                                "config": {
                                    "properties": {
                                        "contextWindow": 200000,
                                        "inputFormat": {"supportsImage": True},
                                    },
                                    "optionSpecs": {"maxOutputTokens": {"max": 32000}},
                                },
                                "providerId": "mock-provider",
                            }
                        ],
                        "manualProviderModelRules": [],
                    },
                },
            },
        )

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": created["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        self.assertEqual(json.loads(read_text(file_path)), fresh)

        existing = {
            "schemaVersion": 1,
            "config": {
                "providerOrder": ["old-provider"],
                "providerConfigRules": {
                    "providerRules": [
                        {
                            "providerId": "builtin:zai",
                            "templateId": "builtin:zai",
                            "config": {"access": {"type": "api-key", "apiKey": "zai-override-key"}},
                        },
                        {
                            "providerId": "old-provider",
                            "providerName": "Old Provider",
                            "config": {
                                "group": "standard-personal",
                                "access": {"type": "api-key", "apiKey": "old-key"},
                                "api": {
                                    "type": "openai-chat-completions",
                                    "baseUrl": "https://old.example/v1",
                                },
                                "personalModelIds": ["old-model"],
                                "modelOrder": ["old-model"],
                            },
                        },
                    ]
                },
                "modelConfigRules": {
                    "providerModelRules": [
                        {
                            "providerId": "old-provider",
                            "modelId": "old-model",
                            "config": {"properties": {"contextWindow": 64000}},
                        }
                    ],
                    "manualProviderModelRules": [],
                },
                "defaultModelSelection": {"providerId": "old-provider", "modelId": "old-model"},
            },
        }
        write_text(file_path, json_text(existing, pretty=True))

        status, merged = self.plan({"selections": selections, "targets": zcode_only("literal")})
        self.assertEqual(status, 200, json_text(merged))
        self.assertEqual(zcode_file(merged)["status"], "update")
        merged_doc = unmask(zcode_file(merged)["contentMasked"])
        self.assertEqual(merged_doc["config"]["providerOrder"], ["mock-provider"])
        rules = merged_doc["config"]["providerConfigRules"]["providerRules"]
        builtin_rule, mock_rule = rules[0], rules[1]
        self.assertEqual(
            builtin_rule,
            {
                "providerId": "builtin:zai",
                "templateId": "builtin:zai",
                "config": {"access": {"type": "api-key", "apiKey": "test-key"}},
            },
        )
        self.assertFalse(any(rule["providerId"] == "old-provider" for rule in rules))
        self.assertEqual(mock_rule, rule_of(fresh, "mock-provider"))
        self.assertEqual(
            merged_doc["config"]["modelConfigRules"]["providerModelRules"],
            [fresh["config"]["modelConfigRules"]["providerModelRules"][0]],
        )
        self.assertEqual(merged_doc["config"]["modelConfigRules"]["manualProviderModelRules"], [])
        self.assertEqual(
            merged_doc["config"]["defaultModelSelection"],
            existing["config"]["defaultModelSelection"],
        )

        tuned = copy.deepcopy(merged_doc)
        rule_of(tuned, "mock-provider")["config"]["api"]["headers"] = {"x-custom": "kept"}
        rule_of(tuned, "mock-provider")["enabled"] = False
        rule_of(tuned, "mock-provider")["config"]["visibility"] = "hidden"
        tuned_model_rule = find_item(
            tuned["config"]["modelConfigRules"]["providerModelRules"], "providerId", "mock-provider"
        )
        tuned_model_rule["config"]["properties"]["inputFormat"] = {"supportsImage": True}
        tuned_model_rule["config"]["optionSpecs"]["reasoningLevel"] = {
            "values": ["off", "high"],
            "map": "{}",
        }
        write_text(file_path, json_text(tuned, pretty=True))
        status, retuned = self.plan({"selections": selections, "targets": zcode_only("literal")})
        self.assertEqual(status, 200, json_text(retuned))
        retuned_rule = rule_of(unmask(zcode_file(retuned)["contentMasked"]), "mock-provider")
        self.assertEqual(retuned_rule["config"]["api"]["headers"], {"x-custom": "kept"})
        self.assertEqual(retuned_rule["enabled"], False)
        self.assertEqual(retuned_rule["config"]["visibility"], "hidden")
        retuned_doc = unmask(zcode_file(retuned)["contentMasked"])
        retuned_model_rule = find_item(
            retuned_doc["config"]["modelConfigRules"]["providerModelRules"],
            "providerId",
            "mock-provider",
        )
        self.assertEqual(
            retuned_model_rule["config"]["properties"],
            {"contextWindow": 200000, "inputFormat": {"supportsImage": True}},
        )
        self.assertEqual(
            retuned_model_rule["config"]["optionSpecs"],
            {
                "reasoningLevel": {"values": ["off", "high"], "map": "{}"},
                "maxOutputTokens": {"max": 32000},
            },
        )
        retuned_target = find_item(retuned["plan"]["targets"], "id", "zcode")
        self.assertTrue(
            any("enabled: false" in w for w in retuned_target["warnings"]),
            json_text(retuned_target["warnings"]),
        )
        self.assertTrue(
            any("visibility: hidden" in w for w in retuned_target["warnings"]),
            json_text(retuned_target["warnings"]),
        )

        for key_mode in ("none", "env"):
            status, result = self.plan({"selections": selections, "targets": zcode_only(key_mode)})
            self.assertEqual(status, 200, json_text(result))
            content = zcode_file(result)["contentMasked"]
            self.assertNotIn("test-key", content)
            self.assertEqual(
                rule_of(json.loads(content), "mock-provider")["config"]["access"],
                {"type": "api-key"},
            )

        write_text(file_path, json_text(merged_doc, pretty=True) + "\n")
        status, replan = self.plan({"selections": selections, "targets": zcode_only("literal")})
        self.assertEqual(zcode_file(replan)["status"], "unchanged")

        manual = copy.deepcopy(merged_doc)
        manual["config"]["modelConfigRules"]["manualProviderModelRules"].append(
            {
                "providerId": "mock-provider",
                "modelId": "mock-vision-1",
                "config": {
                    "properties": {
                        "contextWindow": 123456,
                        "supportsJsonSchemaOutput": False,
                        "supportsNativeWebSearch": False,
                        "inputFormat": {
                            "supportsImage": True,
                            "supportsVideo": False,
                            "supportsPdf": False,
                        },
                    },
                    "optionSpecs": {
                        "reasoningLevel": {"values": ["off", "high"], "map": "{}"},
                        "maxOutputTokens": {"max": 12345},
                    },
                },
            }
        )
        write_text(file_path, json_text(manual, pretty=True))
        status, manual_plan = self.plan({"selections": selections, "targets": zcode_only("literal")})
        self.assertEqual(status, 200, json_text(manual_plan))
        manual_doc = unmask(zcode_file(manual_plan)["contentMasked"])
        self.assertFalse(
            any(
                r["providerId"] == "mock-provider"
                for r in manual_doc["config"]["modelConfigRules"]["providerModelRules"]
            )
        )
        self.assertEqual(
            manual_doc["config"]["modelConfigRules"]["manualProviderModelRules"],
            manual["config"]["modelConfigRules"]["manualProviderModelRules"],
        )
        manual_target = find_item(manual_plan["plan"]["targets"], "id", "zcode")
        self.assertTrue(
            any("manualProviderModelRules" in w for w in manual_target["warnings"]),
            json_text(manual_plan["plan"]["targets"]),
        )

    # 15
    def test_015_zcode_clears_a_stale_output_cap_when_none_is_configured(self):
        connection = self.create_connection(
            {
                "label": "Mock ZCode No Output",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_ZCODE_NO_OUTPUT_API_KEY",
            }
        )
        self.discover(connection)
        status, payload = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={
                "overrides": {
                    "mock-text-1": {"maxOutput": None},
                    "mock-vision-1": {"maxOutput": None},
                    "flat-a": {"contextWindow": None, "maxOutput": None},
                }
            },
        )
        self.assertEqual(status, 200, json_text(payload))

        file_path = os.path.join(self.home, ".zcode", "v2", "provider_config.json")
        keep_reasoning = {"values": ["off", "high"], "map": "{}"}
        write_text(
            file_path,
            json_text(
                {
                    "schemaVersion": 1,
                    "config": {
                        "modelConfigRules": {
                            "providerModelRules": [
                                {
                                    "providerId": connection["providerId"],
                                    "modelId": "mock-text-1",
                                    "config": {
                                        "properties": {"contextWindow": 999999},
                                        "optionSpecs": {
                                            "reasoningLevel": keep_reasoning,
                                            "maxOutputTokens": {"max": 100004},
                                        },
                                    },
                                },
                                {
                                    "providerId": connection["providerId"],
                                    "modelId": "mock-vision-1",
                                    "config": {
                                        "properties": {"contextWindow": 999999},
                                        "optionSpecs": {"maxOutputTokens": {"max": 100004}},
                                    },
                                },
                                {
                                    "providerId": connection["providerId"],
                                    "modelId": "flat-a",
                                    "config": {"optionSpecs": {"maxOutputTokens": {"max": 100004}}},
                                },
                            ],
                            "manualProviderModelRules": [],
                        }
                    },
                },
                pretty=True,
            ),
        )

        status, result = self.plan(
            {
                "selections": [
                    {
                        "connectionId": connection["id"],
                        "modelIds": ["mock-text-1", "mock-vision-1", "flat-a"],
                    }
                ],
                "limits": {"maxOutput": 0},
                "targets": [{"id": "zcode", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        doc = json.loads(find_item(result["plan"]["files"], "targetId", "zcode")["contentMasked"])
        rules = doc["config"]["modelConfigRules"]["providerModelRules"]

        def by_model(model_id):
            return find_item(rules, "modelId", model_id)

        text_rule = by_model("mock-text-1")
        self.assertEqual(text_rule["config"]["properties"]["contextWindow"], 128000)
        self.assertEqual(text_rule["config"]["optionSpecs"], {"reasoningLevel": keep_reasoning})

        vision_rule = by_model("mock-vision-1")
        self.assertEqual(vision_rule["config"]["properties"]["contextWindow"], 200000)
        self.assertNotIn("optionSpecs", vision_rule["config"])

        self.assertIsNone(by_model("flat-a"))

    # 16
    def test_016_zcode_exports_provider_declared_image_support_and_reasoning_levels(self):
        connection = self.create_connection(
            {
                "label": "Mock Caps",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/caps/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_CAPS_API_KEY",
            }
        )
        discovered = self.discover(connection)
        self.assertEqual(discovered["count"], 2)
        all_model = find_item(discovered["connection"]["models"], "id", "caps-all")
        self.assertEqual(all_model["vision"], True)
        self.assertIsNone(all_model.get("video"))
        self.assertIsNone(all_model.get("pdf"))
        self.assertEqual(all_model["tools"], True)
        self.assertEqual(all_model["modalities"]["input"], ["text", "image", "video", "file"])
        self.assertIsNone(all_model.get("structuredOutput"))
        self.assertIsNone(all_model.get("webSearch"))
        self.assertEqual(all_model["reasoningEfforts"], ["low", "high"])

        status, result = self.plan(
            {
                "selections": [
                    {"connectionId": connection["id"], "modelIds": ["caps-all", "caps-text"]}
                ],
                "limits": {"maxOutput": 0},
                "targets": [{"id": "zcode", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        doc = json.loads(find_item(result["plan"]["files"], "targetId", "zcode")["contentMasked"])
        rules = doc["config"]["modelConfigRules"]["providerModelRules"]

        def by_model(model_id):
            return find_item(rules, "modelId", model_id)

        all_rule = by_model("caps-all")
        self.assertEqual(
            all_rule["config"]["properties"],
            {"contextWindow": 128000, "inputFormat": {"supportsImage": True}},
        )
        self.assertEqual(
            all_rule["config"]["optionSpecs"],
            {
                "maxOutputTokens": {"max": 16000},
                "reasoningLevel": {
                    "values": ["low", "high"],
                    "map": '{"reasoning_effort": reasoningLevel}',
                },
            },
        )

        text_rule = by_model("caps-text")
        self.assertEqual(
            text_rule["config"]["properties"],
            {"contextWindow": 64000, "inputFormat": {"supportsImage": False}},
        )
        self.assertNotIn("optionSpecs", text_rule["config"])

        saved = json.loads(read_text(os.path.join(self.data_dir, "modelport.json")))
        saved_provider = find_item(saved["providers"], "id", connection["providerId"])
        saved_model = find_item(saved_provider["models"], "id", "caps-all")
        self.assertIsNone(saved_model.get("structuredOutput"))
        self.assertIsNone(saved_model.get("webSearch"))
        self.assertIsNone(saved_model.get("video"))
        self.assertIsNone(saved_model.get("pdf"))
        self.assertEqual(saved_model["tools"], True)
        self.assertEqual(saved_model["input"], ["text", "image", "video", "file"])
        self.assertEqual(saved_model["reasoningEfforts"], ["low", "high"])
        self.assertNotIn("capabilities", saved_model)
        self.assertNotIn("modalities", saved_model)

    # 17
    def test_017_parses_deepseek_style_effort_levels(self):
        connection = self.create_connection(
            {
                "label": "Mock DeepSeek",
                "protocol": "openai-responses",
                "baseUrl": f"{self.mock.url}/deepseek/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_DEEPSEEK_API_KEY",
            }
        )
        discovered = self.discover(connection)
        self.assertEqual(discovered["count"], 2)
        flash = find_item(discovered["connection"]["models"], "id", "ds-flash")
        self.assertEqual(flash["contextWindow"], 1048576)
        self.assertEqual(flash["maxOutput"], 393216)
        self.assertEqual(flash["vision"], True)
        self.assertIsNone(flash.get("video"))
        self.assertIsNone(flash.get("pdf"))
        self.assertEqual(flash["reasoning"], True)
        self.assertEqual(flash["reasoningEfforts"], ["low", "high", "max"])
        pro = find_item(discovered["connection"]["models"], "id", "ds-pro")
        self.assertEqual(pro["vision"], False)
        self.assertEqual(pro["reasoning"], True)
        self.assertEqual(pro["reasoningEfforts"], ["low", "high", "max"])

        status, result = self.plan(
            {
                "selections": [
                    {"connectionId": connection["id"], "modelIds": ["ds-flash", "ds-pro"]}
                ],
                "limits": {"maxOutput": 0},
                "targets": [{"id": "zcode", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        doc = json.loads(find_item(result["plan"]["files"], "targetId", "zcode")["contentMasked"])
        rule = find_item(
            doc["config"]["modelConfigRules"]["providerModelRules"], "modelId", "ds-flash"
        )
        self.assertEqual(
            rule["config"]["properties"],
            {"contextWindow": 1048576, "inputFormat": {"supportsImage": True}},
        )
        self.assertEqual(
            rule["config"]["optionSpecs"],
            {
                "maxOutputTokens": {"max": 393216},
                "reasoningLevel": {
                    "values": ["low", "high", "max"],
                    "map": '{"reasoning": {"effort": reasoningLevel}}',
                },
            },
        )

    # 18
    def test_018_refuses_to_rewrite_a_zcode_config_with_an_unsupported_schemaversion(self):
        connection = self.__class__.openai_connection
        file_path = os.path.join(self.home, ".zcode", "v2", "provider_config.json")
        future = (
            json_text(
                {"schemaVersion": 2, "config": {"providerConfigRules": {"providerRules": []}}},
                pretty=True,
            )
            + "\n"
        )
        write_text(file_path, future)
        selections = [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}]

        status, mixed = self.plan(
            {
                "selections": selections,
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {}},
                    {"id": "zcode", "enabled": True, "options": {"keyMode": "literal"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(mixed))
        zcode_target = find_item(mixed["plan"]["targets"], "id", "zcode")
        self.assertEqual(zcode_target["ok"], False)
        self.assertIn("schemaVersion", zcode_target["error"])
        self.assertIsNone(find_item(mixed["plan"]["files"], "targetId", "zcode"))

        status, refused = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "zcode", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 400, json_text(refused))
        self.assertEqual(refused["error"]["code"], "no_writable_targets")
        self.assertEqual(read_text(file_path), future)
        Path(file_path).unlink(missing_ok=True)

    # 19
    def test_019_vscode_adapter_writes_customendpoint_groups_with_schema_required_fields(self):
        caps = self.create_connection(
            {
                "label": "VS Code Caps",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/caps/v1",
                "apiKey": "test-key",
                "headers": {"X-Team": "infra"},
            }
        )
        self.discover(caps)
        status, plan_payload = self.plan(
            {
                "selections": [
                    {"connectionId": caps["id"], "modelIds": ["caps-all", "caps-text"]}
                ],
                "targets": [{"id": "vscode", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        file_entry = find_item(plan_payload["plan"]["files"], "targetId", "vscode")
        self.assertTrue(file_entry)
        self.assertTrue(
            file_entry["path"].endswith(os.path.join("Code", "User", "chatLanguageModels.json"))
        )
        self.assertEqual(file_entry["status"], "new")
        self.assertNotIn("test-key", file_entry["contentMasked"])
        self.assertTrue(any("明文" in w for w in file_entry["warnings"]))
        groups = json.loads(file_entry["contentMasked"])
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group["name"], "VS Code Caps")
        self.assertEqual(group["vendor"], "customendpoint")
        self.assertEqual(group["apiType"], "chat-completions")
        self.assertIsNone(group.get("apiKey"))
        self.assertEqual(len(group["models"]), 2)
        all_model = find_item(group["models"], "id", "caps-all")
        self.assertEqual(all_model["name"], "Caps All")
        self.assertEqual(all_model["url"], f"{self.mock.url}/caps/v1/chat/completions")
        self.assertEqual(all_model["toolCalling"], True)
        self.assertEqual(all_model["vision"], True)
        self.assertEqual(all_model["contextWindow"], 128000)
        self.assertEqual(all_model["maxOutputTokens"], 16000)
        self.assertIsNone(all_model.get("maxInputTokens"))
        self.assertEqual(all_model["thinking"], True)
        self.assertEqual(all_model["supportsReasoningEffort"], ["low", "high"])
        self.assertEqual(all_model["reasoningEffortFormat"], "chat-completions")
        self.assertEqual(list(all_model["requestHeaders"].keys()), ["Authorization", "X-Team"])
        self.assertEqual(all_model["requestHeaders"]["X-Team"], "infra")
        text_model = find_item(group["models"], "id", "caps-text")
        self.assertEqual(text_model["name"], "Caps Text")
        self.assertEqual(text_model["toolCalling"], False)
        self.assertEqual(text_model["vision"], False)
        self.assertEqual(text_model["contextWindow"], 64000)
        self.assertEqual(text_model["maxOutputTokens"], 16000)
        self.assertIsNone(text_model.get("maxInputTokens"))
        self.assertIsNone(text_model.get("thinking"))
        self.assertTrue(any("未声明最大输出" in w for w in file_entry["warnings"]))

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_payload["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        applied = json.loads(read_text(file_entry["path"]))
        applied_group = find_item(applied, "name", "VS Code Caps")
        for model in applied_group["models"]:
            self.assertEqual(
                model["requestHeaders"], {"Authorization": "Bearer test-key", "X-Team": "infra"}
            )

    # 20
    def test_020_vscode_adapter_maps_all_protocols_and_preserves_other_provider_groups(self):
        anthropic = self.create_connection(
            {
                "label": "VS Code Claude",
                "protocol": "anthropic",
                "baseUrl": f"{self.mock.url}/anthropic",
                "apiKey": "anthropic-key",
            }
        )
        self.discover(anthropic)
        responses = self.create_connection(
            {
                "label": "VS Code Responses",
                "protocol": "openai-responses",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.discover(responses)

        status, state = self.request("/api/state")
        file_path = find_item(state["targets"], "id", "vscode")["path"]
        existing = [
            {
                "name": "Azure",
                "vendor": "azure",
                "models": [
                    {
                        "id": "azure-deploy",
                        "name": "Azure Model",
                        "url": "https://example.openai.azure.com",
                        "toolCalling": True,
                        "vision": False,
                        "maxInputTokens": 1000,
                        "maxOutputTokens": 100,
                    }
                ],
            },
            {
                "name": "Old Custom",
                "vendor": "customendpoint",
                "apiType": "chat-completions",
                "models": [
                    {
                        "id": "old",
                        "name": "Old",
                        "url": "https://old.example/v1/chat/completions",
                        "toolCalling": True,
                        "vision": False,
                        "maxInputTokens": 1000,
                        "maxOutputTokens": 100,
                    }
                ],
            },
            {
                "name": "VS Code Claude",
                "vendor": "customendpoint",
                "apiType": "chat-completions",
                "apiKey": "${input:chat.lm.secret.abc}",
                "url": "https://old.example/v1",
                "settings": {"keep": {"temperature": 0.2}},
                "models": [
                    {
                        "id": "stale",
                        "name": "Stale",
                        "url": "https://old.example/v1/chat/completions",
                        "toolCalling": True,
                        "vision": False,
                        "maxInputTokens": 1000,
                        "maxOutputTokens": 100,
                    }
                ],
            },
        ]
        write_text(file_path, json_text(existing, pretty=True) + "\n")

        status, plan_payload = self.plan(
            {
                "selections": [
                    {"connectionId": anthropic["id"], "modelIds": ["mock-claude-3-5-sonnet"]},
                    {"connectionId": responses["id"], "modelIds": ["mock-vision-1"]},
                ],
                "targets": [{"id": "vscode", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        file_entry = find_item(plan_payload["plan"]["files"], "targetId", "vscode")
        self.assertEqual(file_entry["status"], "update")
        self.assertTrue(any("Old Custom" in w for w in file_entry["warnings"]))
        self.assertTrue(any("原有的 apiKey 已被移除" in w for w in file_entry["warnings"]))
        self.assertTrue(any("明文" in w for w in file_entry["warnings"]))
        groups = json.loads(file_entry["contentMasked"])
        self.assertEqual(len(groups), 3)
        self.assertEqual(groups[0], existing[0])

        claude = find_item(groups, "name", "VS Code Claude")
        self.assertEqual(claude["vendor"], "customendpoint")
        self.assertEqual(claude["apiType"], "messages")
        self.assertIsNone(claude.get("apiKey"))
        self.assertIsNone(claude.get("url"))
        self.assertEqual(claude["settings"], {"keep": {"temperature": 0.2}})
        claude_model = claude["models"][0]
        self.assertEqual(claude_model["id"], "mock-claude-3-5-sonnet")
        self.assertEqual(claude_model["name"], "Mock Claude One")
        self.assertEqual(claude_model["url"], f"{self.mock.url}/anthropic/v1/messages")
        self.assertEqual(claude_model["toolCalling"], False)
        self.assertEqual(claude_model["vision"], False)
        self.assertEqual(claude_model["contextWindow"], 128000)
        self.assertEqual(claude_model["maxOutputTokens"], 16000)
        self.assertIsNone(claude_model.get("maxInputTokens"))
        self.assertEqual(list(claude_model["requestHeaders"].keys()), ["x-api-key"])
        self.assertIsNone(claude_model.get("statefulResponses"))

        responses_group = find_item(groups, "name", "VS Code Responses")
        self.assertEqual(responses_group["apiType"], "responses")
        responses_model = responses_group["models"][0]
        self.assertEqual(responses_model["id"], "mock-vision-1")
        self.assertEqual(responses_model["url"], f"{self.mock.url}/v1/responses")
        self.assertEqual(responses_model["statefulResponses"], False)
        self.assertEqual(list(responses_model["requestHeaders"].keys()), ["Authorization"])
        self.assertTrue(any("statefulResponses" in n for n in file_entry["notes"]))

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_payload["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        applied = json.loads(read_text(file_path))
        applied_claude = find_item(applied, "name", "VS Code Claude")
        self.assertEqual(applied_claude["models"][0]["requestHeaders"], {"x-api-key": "anthropic-key"})
        applied_responses = find_item(applied, "name", "VS Code Responses")
        self.assertEqual(
            applied_responses["models"][0]["requestHeaders"], {"Authorization": "Bearer test-key"}
        )

    # 21
    def test_021_vscode_adapter_sanitizes_request_headers_and_supports_key_mode_none(self):
        connection = self.create_connection(
            {
                "label": "VS Code Headers",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "headers": {
                    "X-Team": "infra",
                    "content-type": "application/json",
                    "Proxy-Test": "1",
                },
            }
        )
        self.discover(connection)
        selections = [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}]

        status, literal = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "vscode", "enabled": True, "options": {"keyMode": "literal"}}],
            }
        )
        self.assertEqual(status, 200, json_text(literal))
        literal_file = find_item(literal["plan"]["files"], "targetId", "vscode")
        self.assertTrue(
            any("content-type" in w and "Proxy-Test" in w for w in literal_file["warnings"])
        )
        literal_group = find_item(json.loads(literal_file["contentMasked"]), "name", "VS Code Headers")
        self.assertEqual(
            list(literal_group["models"][0]["requestHeaders"].keys()), ["Authorization", "X-Team"]
        )
        self.assertEqual(
            literal_group["models"][0]["requestHeaders"]["Authorization"], "••••••••••••"
        )

        status, none = self.plan(
            {
                "selections": selections,
                "targets": [{"id": "vscode", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(none))
        none_file = find_item(none["plan"]["files"], "targetId", "vscode")
        self.assertNotIn("test-key", none_file["contentMasked"])
        none_group = find_item(json.loads(none_file["contentMasked"]), "name", "VS Code Headers")
        self.assertEqual(list(none_group["models"][0]["requestHeaders"].keys()), ["X-Team"])
        self.assertEqual(none_group["models"][0]["requestHeaders"]["X-Team"], "infra")
        self.assertFalse(any("明文" in w for w in none_file["warnings"]))

    # 22
    def test_022_providers_can_be_edited_after_creation(self):
        connection = self.__class__.openai_connection
        status, result = self.request(
            f"/api/connections/{connection['id']}",
            method="PATCH",
            body={"label": "Mock Provider Renamed"},
        )
        self.assertEqual(status, 200, json_text(result))
        self.assertEqual(result["connection"]["label"], "Mock Provider Renamed")
        self.assertEqual(len(result["connection"]["models"]), 10)

        status, state = self.request("/api/state")
        updated = find_item(state["connections"], "id", connection["id"])
        self.assertEqual(updated["label"], "Mock Provider Renamed")
        self.assertEqual(len(updated["models"]), 10)

        status, restore = self.request(
            f"/api/connections/{connection['id']}",
            method="PATCH",
            body={"label": "Mock Provider"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(restore["connection"]["label"], "Mock Provider")

    # 23
    def test_023_changing_a_provider_endpoint_clears_discovered_models(self):
        connection = self.__class__.openai_connection
        status, result = self.request(
            f"/api/connections/{connection['id']}",
            method="PATCH",
            body={"baseUrl": f"{self.mock.url}/v2"},
        )
        self.assertEqual(status, 200, json_text(result))
        self.assertEqual(len(result["connection"]["models"]), 0)
        self.assertEqual(result["connection"]["baseUrl"], f"{self.mock.url}/v2")

        status, restored = self.request(
            f"/api/connections/{connection['id']}",
            method="PATCH",
            body={"baseUrl": f"{self.mock.url}/v1"},
        )
        self.assertEqual(status, 200)
        rediscovered = self.discover(restored["connection"])
        self.assertEqual(rediscovered["count"], 10)

    # 24
    def test_024_preserves_existing_framework_settings_in_opencode_config(self):
        connection = self.__class__.openai_connection
        file_path = os.path.join(self.home, ".config", "opencode", "opencode.json")
        existing = json.loads(read_text(file_path))
        existing["model"] = "existing/keep-me"
        existing["theme"] = "tokyonight"
        write_text(file_path, json_text(existing, pretty=True) + "\n")

        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "targets": [{"id": "opencode", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        status, _ = self.request(
            "/api/apply", method="POST", body={"planId": plan_payload["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200)
        parsed = json.loads(read_text(file_path))
        self.assertEqual(parsed["model"], "existing/keep-me")
        self.assertEqual(parsed["theme"], "tokyonight")

    # 25
    def test_025_export_removes_unselected_models_from_every_target(self):
        connection = self.__class__.openai_connection
        opencode_file = os.path.join(self.home, ".config", "opencode", "opencode.json")
        pi_file = os.path.join(self.home, ".pi", "agent", "models.json")
        write_text(
            opencode_file,
            json_text(
                {
                    "$schema": "https://opencode.ai/config.json",
                    "model": "keep/this",
                    "providers": {
                        "mock-provider": {
                            "models": {
                                "old-model": {"modelID": "old-model"},
                                "flat-a": {"modelID": "flat-a"},
                            }
                        },
                        "other-provider": {"models": {"other-model": {"modelID": "other-model"}}},
                    },
                },
                pretty=True,
            ),
        )
        write_text(
            pi_file,
            json_text(
                {
                    "providers": {
                        "mock-provider": {"models": [{"id": "old-model"}, {"id": "flat-a"}]},
                        "other-provider": {"models": [{"id": "other-model"}]},
                    }
                },
                pretty=True,
            ),
        )

        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        files = result["plan"]["files"]
        opencode_text = find_item(files, "targetId", "opencode")["contentMasked"]
        opencode = json.loads(opencode_text)
        pi = json.loads(find_item(files, "targetId", "pi")["contentMasked"])
        self.assertEqual(
            list(opencode["providers"]["mock-provider"]["models"].keys()), ["mock-vision-1"]
        )
        self.assertNotRegex(opencode_text, r'"other-provider"')
        self.assertEqual(opencode["model"], "keep/this")
        self.assertEqual(
            [m["id"] for m in pi["providers"]["mock-provider"]["models"]], ["mock-vision-1"]
        )
        self.assertIsNone(pi["providers"].get("other-provider"))

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": result["plan"]["id"], "backup": True}
        )
        self.assertEqual(status, 200, json_text(apply_payload))
        applied_opencode = json.loads(read_text(opencode_file))
        applied_pi = json.loads(read_text(pi_file))
        self.assertEqual(
            list(applied_opencode["providers"]["mock-provider"]["models"].keys()), ["mock-vision-1"]
        )
        self.assertIsNone(applied_opencode["providers"].get("other-provider"))
        self.assertEqual(
            [m["id"] for m in applied_pi["providers"]["mock-provider"]["models"]],
            ["mock-vision-1"],
        )
        self.assertIsNone(applied_pi["providers"].get("other-provider"))

    # 26
    def test_026_caps_max_output_and_writes_provider_context_as_is(self):
        connection = self.__class__.openai_connection
        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "default": {"connectionId": connection["id"], "modelId": "mock-vision-1"},
                "limits": {"maxOutput": 30000},
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"writeDefault": True, "keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"writeDefault": True, "keyMode": "none"}},
                    {"id": "dsh", "enabled": True, "options": {"keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        files = result["plan"]["files"]
        opencode = json.loads(find_item(files, "targetId", "opencode")["contentMasked"])
        self.assertEqual(
            opencode["providers"]["mock-provider"]["models"]["mock-vision-1"]["limit"],
            {"context": 200000, "output": 30000},
        )
        pi = json.loads(find_item(files, "targetId", "pi")["contentMasked"])
        pi_model = find_item(pi["providers"]["mock-provider"]["models"], "id", "mock-vision-1")
        self.assertEqual(pi_model["contextWindow"], 200000)
        self.assertEqual(pi_model["maxTokens"], 30000)
        dsh = find_item(files, "targetId", "dsh")["contentMasked"]
        self.assertRegex(dsh, r"contextWindow: 200000")
        self.assertRegex(dsh, r"maxTokens: 30000")

    # 27
    def test_027_caps_context_and_output_across_all_adapters(self):
        connection = self.__class__.openai_connection
        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "limits": {"maxContext": 131072, "maxOutput": 30000},
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "mimo", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "omp", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "dsh", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "zcode", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "vscode", "enabled": True, "options": {"keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        files = result["plan"]["files"]

        def file_of(target_id):
            return find_item(files, "targetId", target_id)

        opencode_file = file_of("opencode")
        opencode = json.loads(opencode_file["contentMasked"])
        self.assertEqual(
            opencode["providers"]["mock-provider"]["models"]["mock-vision-1"]["limit"],
            {"context": 131072, "output": 30000},
        )
        self.assertTrue(any("最大上下文上限 131072" in w for w in opencode_file["warnings"]))
        self.assertTrue(any("最大输出上限 30000" in w for w in opencode_file["warnings"]))

        mimo = json.loads(file_of("mimo")["contentMasked"])
        self.assertEqual(
            mimo["provider"]["mock-provider"]["models"]["mock-vision-1"]["limit"],
            {"context": 131072, "output": 30000},
        )

        pi = json.loads(file_of("pi")["contentMasked"])
        pi_model = find_item(pi["providers"]["mock-provider"]["models"], "id", "mock-vision-1")
        self.assertEqual(pi_model["contextWindow"], 131072)
        self.assertEqual(pi_model["maxTokens"], 30000)
        self.assertTrue(any("最大上下文上限 131072" in w for w in file_of("pi")["warnings"]))

        omp_file = file_of("omp")
        omp = parse_yaml(omp_file["contentMasked"], label="omp")["value"]
        omp_model = find_item(omp["providers"]["Mock Provider"]["models"], "id", "mock-vision-1")
        self.assertEqual(omp_model["contextWindow"], 131072)
        self.assertEqual(omp_model["maxTokens"], 30000)
        self.assertTrue(any("最大上下文上限 131072" in w for w in omp_file["warnings"]))
        self.assertTrue(any("最大输出上限 30000" in w for w in omp_file["warnings"]))

        dsh = file_of("dsh")["contentMasked"]
        self.assertRegex(dsh, r"contextWindow: 131072")
        self.assertRegex(dsh, r"maxTokens: 30000")
        self.assertTrue(any("最大上下文上限 131072" in w for w in file_of("dsh")["warnings"]))

        zcode = json.loads(file_of("zcode")["contentMasked"])
        zcode_model = find_item(
            [
                r
                for r in zcode["config"]["modelConfigRules"]["providerModelRules"]
                if r.get("providerId") == "mock-provider"
            ],
            "modelId",
            "mock-vision-1",
        )
        self.assertEqual(zcode_model["config"]["properties"]["contextWindow"], 131072)
        self.assertEqual(zcode_model["config"]["optionSpecs"]["maxOutputTokens"]["max"], 30000)
        self.assertTrue(any("最大上下文上限 131072" in w for w in file_of("zcode")["warnings"]))

        vscode = json.loads(file_of("vscode")["contentMasked"])
        vscode_group = find_item(vscode, "name", "Mock Provider")
        vscode_model = find_item(vscode_group["models"], "id", "mock-vision-1")
        self.assertEqual(vscode_model["contextWindow"], 131072)
        self.assertIsNone(vscode_model.get("maxInputTokens"))
        self.assertEqual(vscode_model["maxOutputTokens"], 30000)
        self.assertIsNone(vscode_model.get("requestHeaders"))
        self.assertTrue(any("最大上下文上限 131072" in w for w in file_of("vscode")["warnings"]))
        self.assertTrue(any("最大输出上限 30000" in w for w in file_of("vscode")["warnings"]))

    # 28
    def test_028_env_key_mode_writes_environment_references_instead_of_secrets(self):
        connection = self.__class__.openai_connection
        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "default": {"connectionId": connection["id"], "modelId": "mock-text-1"},
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"writeDefault": True, "keyMode": "env"}},
                    {"id": "pi", "enabled": True, "options": {"writeDefault": True, "keyMode": "env"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        files = plan_payload["plan"]["files"]
        opencode = find_item(files, "targetId", "opencode")
        pi = find_item(files, "targetId", "pi")
        self.assertRegex(opencode["contentMasked"], r"\{env:MOCK_PROVIDER_API_KEY\}")
        self.assertRegex(pi["contentMasked"], r"\$MOCK_PROVIDER_API_KEY")
        for file_entry in files:
            self.assertNotIn("test-key", file_entry["contentMasked"])

    # 29
    def test_029_backs_up_and_restores_a_changed_config(self):
        connection = self.__class__.openai_connection
        status, _ = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"contextWindow": 64000}}},
        )
        self.assertEqual(status, 200)

        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "default": {"connectionId": connection["id"], "modelId": "mock-text-1"},
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"writeDefault": True, "keyMode": "literal"}},
                    {"id": "pi", "enabled": True, "options": {"writeDefault": True, "keyMode": "literal"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        status, _ = self.request(
            "/api/apply",
            method="POST",
            body={"planId": plan_payload["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 200)
        status, backups = self.request("/api/backups")
        self.assertGreaterEqual(len(backups["backups"]), 2, json_text(backups))
        latest = backups["backups"][0]
        self.assertTrue(latest.get("backupPath"))

        status, restore = self.request(
            f"/api/backups/{latest['id']}/restore", method="POST", body={}
        )
        self.assertEqual(status, 200, json_text(restore))
        restored_text = read_text(latest["originalPath"])
        self.assertGreater(len(restored_text), 0)

    # 30
    def test_030_clearing_backups_removes_files_and_records(self):
        status, before = self.request("/api/backups")
        self.assertGreater(len(before["backups"]), 0, "precondition: backups exist")

        status, clear = self.request("/api/backups", method="DELETE", body={})
        self.assertEqual(status, 200, json_text(clear))
        self.assertEqual(clear["removed"], len(before["backups"]))

        status, after = self.request("/api/backups")
        self.assertEqual(len(after["backups"]), 0)
        for record in before["backups"]:
            self.assertEqual(os.path.exists(record["backupPath"]), False, record["backupPath"])
        status, state = self.request("/api/state")
        self.assertEqual(state["backups"]["count"], 0)

    # 31
    def test_031_writes_a_dsh_profile_patch_and_preserves_other_entries(self):
        connection = self.create_connection(
            {
                "label": "Mock Responses",
                "protocol": "openai-responses",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_RESPONSES_API_KEY",
            }
        )
        discovered = self.discover(connection)
        self.assertGreaterEqual(discovered["count"], 10)

        profile_dir = os.path.join(self.home, ".dsh", "profiles", "desktop")
        Path(profile_dir).mkdir(parents=True, exist_ok=True)
        write_text(
            os.path.join(profile_dir, "cordis.patch.yml"),
            """# keep me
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
""",
        )

        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "limits": {"maxOutput": 30000, "contextMode": "input", "contextIncludesOutput": True},
                "targets": [{"id": "dsh", "enabled": True, "options": {"keyMode": "env"}}],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        plan_data = plan_payload["plan"]
        self.assertEqual(len(plan_data["files"]), 1)
        file_entry = plan_data["files"][0]
        self.assertEqual(file_entry["path"], os.path.join(profile_dir, "cordis.patch.yml"))
        self.assertRegex(file_entry["contentMasked"], r"# keep me")
        self.assertRegex(file_entry["contentMasked"], r"ui-theme")
        self.assertNotRegex(file_entry["contentMasked"], r"existing:")
        self.assertNotRegex(file_entry["contentMasked"], r"existing-model")
        self.assertRegex(file_entry["contentMasked"], r"mock-responses:")
        self.assertRegex(file_entry["contentMasked"], r"api: openai-responses")
        self.assertRegex(file_entry["contentMasked"], r"apiKeyEnv: MOCK_RESPONSES_API_KEY")
        self.assertRegex(file_entry["contentMasked"], r"contextWindow: 200000")
        self.assertRegex(file_entry["contentMasked"], r"maxTokens: 30000")
        self.assertRegex(file_entry["contentMasked"], r"- image")
        self.assertNotIn("test-key", file_entry["contentMasked"])

        status, apply_payload = self.request(
            "/api/apply", method="POST", body={"planId": plan_data["id"], "backup": True}
        )
        self.assertEqual(status, 200)
        content = read_text(os.path.join(profile_dir, "cordis.patch.yml"))
        self.assertRegex(content, r"# keep me")
        self.assertNotRegex(content, r"existing:")
        self.assertNotRegex(content, r"existing-model")
        self.assertRegex(content, r"mock-responses:")
        self.assertEqual(
            len(re.findall(r'name: "@deepseek-ai/dsh-llm-pi-ai"', content)), 1
        )

    # 32
    def test_032_dsh_omits_the_credential_reference_in_none_mode(self):
        connection = self.__class__.openai_connection
        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "targets": [{"id": "dsh", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        content = result["plan"]["files"][0]["contentMasked"]
        block = content[content.index("mock-provider:") :]
        head = block[: block.index("models:")]
        self.assertNotRegex(head, r"apiKeyEnv")

    # 33
    def test_033_dsh_omits_capacities_the_provider_did_not_declare(self):
        connection = self.create_connection(
            {
                "label": "Mock No Output",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "keyEnv": "MOCK_NO_OUTPUT_API_KEY",
            }
        )
        self.discover(connection)
        status, payload = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"contextWindow": None, "maxOutput": None}}},
        )
        self.assertEqual(status, 200, json_text(payload))

        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "limits": {"maxOutput": 0},
                "targets": [{"id": "dsh", "enabled": True, "options": {"keyMode": "none"}}],
            }
        )
        self.assertEqual(status, 200, json_text(result))
        content = find_item(result["plan"]["files"], "targetId", "dsh")["contentMasked"]
        self.assertRegex(content, r"mock-text-1")
        self.assertNotRegex(content, r"undefined")
        self.assertNotRegex(content, r"contextWindow:")
        self.assertNotRegex(content, r"maxTokens:")

    # 34
    def test_034_rejects_config_paths_outside_the_user_home(self):
        connection = self.__class__.openai_connection
        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "default": {"connectionId": connection["id"], "modelId": "mock-text-1"},
                "targets": [
                    {
                        "id": "opencode",
                        "enabled": True,
                        "options": {
                            "writeDefault": True,
                            "keyMode": "literal",
                            "configPath": os.path.join(
                                tempfile.gettempdir(), "evil", "opencode.json"
                            ),
                        },
                    }
                ],
            }
        )
        self.assertEqual(status, 400, json_text(result))
        self.assertRegex(result["error"]["message"], r"用户目录|路径")

    # 35
    def test_035_unknown_connection_and_model_inputs_fail_cleanly(self):
        status, missing = self.plan(
            {
                "selections": [{"connectionId": "nope", "modelIds": ["x"]}],
                "targets": [{"id": "opencode", "enabled": True, "options": {}}],
            }
        )
        self.assertEqual(status, 400)
        self.assertRegex(missing["error"]["message"], r"不存在")

    # 36
    def test_036_leaves_provider_undeclared_capabilities_empty_without_name_inference(self):
        connection = self.__class__.openai_connection
        status, state = self.request("/api/state")
        current = find_item(state["connections"], "id", connection["id"])
        flat = find_item(current["models"], "id", "flat-a")
        text = find_item(current["models"], "id", "mock-text-1")
        self.assertEqual(flat["contextWindow"], 999999)
        self.assertEqual(flat["maxOutput"], 32768)
        self.assertIsNone(flat["vision"])
        self.assertIsNone(flat["reasoning"])
        self.assertIsNone(flat["tools"])
        self.assertEqual(flat["estimated"], [])
        self.assertEqual(flat["sources"], {"contextWindow": "provider", "maxOutput": "provider"})
        self.assertIsNone(text["vision"])
        self.assertIsNone(text["reasoning"])
        self.assertEqual(text["tools"], True)
        self.assertEqual(text["sources"]["tools"], "provider")

        status, exported = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["flat-a"]}],
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "dsh", "enabled": True, "options": {"keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(exported))
        opencode = json.loads(
            find_item(exported["plan"]["files"], "targetId", "opencode")["contentMasked"]
        )
        pi = json.loads(find_item(exported["plan"]["files"], "targetId", "pi")["contentMasked"])
        dsh = find_item(exported["plan"]["files"], "targetId", "dsh")["contentMasked"]
        opencode_model = opencode["providers"]["mock-provider"]["models"]["flat-a"]
        self.assertNotIn("tools", opencode_model["capabilities"])
        self.assertNotIn("input", opencode_model["capabilities"])
        self.assertNotIn("maxOutput", opencode_model["limit"])
        pi_model = find_item(pi["providers"]["mock-provider"]["models"], "id", "flat-a")
        self.assertNotIn("reasoning", pi_model)
        self.assertNotIn("input", pi_model)
        self.assertEqual(pi_model["maxTokens"], 32768)
        self.assertNotRegex(dsh, r"maxTokens: 0")

    # 37
    def test_037_manual_model_edits_are_written_flat_into_the_internal_config(self):
        connection = self.__class__.openai_connection
        status, updated = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"vision": True, "reasoning": True, "tools": True}}},
        )
        self.assertEqual(status, 200, json_text(updated))

        config_file = os.path.join(self.data_dir, "modelport.json")
        saved_doc = json.loads(read_text(config_file))
        saved_provider = find_item(saved_doc["providers"], "id", connection["providerId"])
        saved_model = find_item(saved_provider["models"], "id", "mock-text-1")
        self.assertEqual(saved_model["vision"], True)
        self.assertEqual(saved_model["reasoning"], True)
        self.assertEqual(saved_model["tools"], True)
        self.assertNotIn("capabilities", saved_model)
        self.assertNotIn("modalities", saved_model)
        self.assertNotIn("provenance", saved_model)
        self.assertNotIn("nativeVision", saved_model)
        self.assertNotIn("discoveredAt", saved_provider)

        status, reloaded = self.request("/api/config/reload", method="POST", body={})
        self.assertEqual(status, 200, json_text(reloaded))
        status, state = self.request("/api/state")
        after = find_item(state["connections"], "id", connection["id"])
        model = find_item(after["models"], "id", "mock-text-1")
        self.assertEqual(model["vision"], True)
        self.assertEqual(model["reasoning"], True)
        self.assertEqual(model["tools"], True)
        self.assertEqual(model["sources"]["vision"], "manual")

    # 38
    def test_038_maintains_a_human_readable_internal_config_and_reloads_edits(self):
        config_file = os.path.join(self.data_dir, "modelport.json")
        config = json.loads(read_text(config_file))
        self.assertEqual(config["$schema"], "./modelport.schema.json")
        self.assertEqual(config["version"], 2)
        self.assertTrue(any(p["id"] == "mock-provider" for p in config["providers"]))
        self.assertNotIn("test-key", json_text(config))
        mock_provider_doc = find_item(config["providers"], "id", "mock-provider")
        self.assertTrue(any(m["id"] == "mock-vision-1" for m in mock_provider_doc["models"]))
        self.assertEqual(config["limits"]["contextMode"], "input")

        status, prefs = self.request(
            "/api/preferences",
            method="PUT",
            body={
                "selection": {"mock-provider": ["mock-vision-1"]},
                "default": {"provider": "mock-provider", "model": "mock-vision-1"},
                "agents": {"opencode": {"enabled": True, "keyMode": "env"}},
                "limits": {
                    "maxOutput": 30000,
                    "maxContext": 131072,
                    "contextMode": "input",
                    "contextIncludesOutput": True,
                },
            },
        )
        self.assertEqual(status, 200, json_text(prefs))
        config = json.loads(read_text(config_file))
        self.assertEqual(config["selection"], {"mock-provider": ["mock-vision-1"]})
        self.assertIsNone(config.get("defaultModel"))
        self.assertEqual(config["agents"]["opencode"]["keyMode"], "env")
        self.assertIsNone(config["agents"]["opencode"].get("writeDefault"))
        self.assertEqual(
            config["limits"],
            {"maxOutput": 30000, "maxContext": 131072, "contextMode": "input", "contextIncludesOutput": True},
        )

        find_item(config["providers"], "id", "mock-provider")["name"] = "Mock Provider Edited"
        find_item(
            find_item(config["providers"], "id", "mock-provider")["models"], "id", "mock-vision-1"
        )["contextWindow"] = 65536
        status, saved = self.request(
            "/api/config", method="PUT", body={"text": json_text(config, pretty=True)}
        )
        self.assertEqual(status, 200, json_text(saved))
        status, state = self.request("/api/state")
        connection = find_item(state["connections"], "id", "mock-provider")
        self.assertEqual(connection["label"], "Mock Provider Edited")
        self.assertEqual(
            find_item(connection["models"], "id", "mock-vision-1")["contextWindow"], 65536
        )

        find_item(config["providers"], "id", "mock-provider")["name"] = "Mock Provider Reloaded"
        write_text(config_file, json_text(config, pretty=True) + "\n")
        status, reloaded = self.request("/api/config/reload", method="POST", body={})
        self.assertEqual(status, 200, json_text(reloaded))
        status, state = self.request("/api/state")
        connection = find_item(state["connections"], "id", "mock-provider")
        self.assertEqual(connection["label"], "Mock Provider Reloaded")

    # 39
    def test_039_reasoningmode_overrides_provider_declaration_for_opencode_and_pi(self):
        connection = self.__class__.openai_connection
        targets = [
            {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
            {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
        ]

        def body(reasoning_mode):
            return {
                "selections": [{"connectionId": connection["id"], "modelIds": ["flat-a"]}],
                "targets": targets,
                "reasoningMode": reasoning_mode,
            }

        status, on = self.plan(body("on"))
        self.assertEqual(status, 200, json_text(on))
        on_files = on["plan"]["files"]
        on_oc = json.loads(find_item(on_files, "targetId", "opencode")["contentMasked"])
        on_pi = json.loads(find_item(on_files, "targetId", "pi")["contentMasked"])
        self.assertEqual(
            on_oc["providers"]["mock-provider"]["models"]["flat-a"]["capabilities"]["reasoning"],
            {"supported": True},
        )
        self.assertEqual(
            find_item(on_pi["providers"]["mock-provider"]["models"], "id", "flat-a")["reasoning"],
            True,
        )

        status, off = self.plan(body("off"))
        self.assertEqual(status, 200, json_text(off))
        off_files = off["plan"]["files"]
        off_oc = json.loads(find_item(off_files, "targetId", "opencode")["contentMasked"])
        off_pi = json.loads(find_item(off_files, "targetId", "pi")["contentMasked"])
        self.assertNotIn(
            "reasoning", off_oc["providers"]["mock-provider"]["models"]["flat-a"]["capabilities"]
        )
        self.assertEqual(
            find_item(off_pi["providers"]["mock-provider"]["models"], "id", "flat-a")["reasoning"],
            False,
        )

        status, state = self.request("/api/state")
        stored = find_item(
            find_item(state["connections"], "id", connection["id"])["models"], "id", "flat-a"
        )
        self.assertIsNone(stored["reasoning"])

    # 40
    def test_040_capability_modes_adjust_exported_capabilities_without_touching_stored_metadata(self):
        connection = self.__class__.openai_connection
        targets = [
            {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
            {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
            {"id": "zcode", "enabled": True, "options": {"keyMode": "none"}},
        ]
        status, result = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "targets": targets,
                "capabilityModes": {
                    "vision": "off",
                    "tools": "off",
                    "video": "on",
                    "pdf": "on",
                    "structuredOutput": "on",
                    "webSearch": "on",
                },
            }
        )
        self.assertEqual(status, 200, json_text(result))
        files = result["plan"]["files"]
        oc = json.loads(find_item(files, "targetId", "opencode")["contentMasked"])
        oc_model = oc["providers"]["mock-provider"]["models"]["mock-vision-1"]
        self.assertEqual(oc_model["capabilities"]["input"], ["text"])
        self.assertEqual(oc_model["capabilities"]["tools"], False)
        pi = json.loads(find_item(files, "targetId", "pi")["contentMasked"])
        self.assertEqual(
            find_item(pi["providers"]["mock-provider"]["models"], "id", "mock-vision-1")["input"],
            ["text"],
        )
        zcode = json.loads(find_item(files, "targetId", "zcode")["contentMasked"])
        rule = find_item(
            zcode["config"]["modelConfigRules"]["providerModelRules"],
            "modelId",
            "mock-vision-1",
        )
        self.assertEqual(rule["config"]["properties"]["inputFormat"]["supportsImage"], False)
        self.assertIsNone(rule["config"]["properties"]["inputFormat"].get("supportsVideo"))
        self.assertIsNone(rule["config"]["properties"]["inputFormat"].get("supportsPdf"))
        self.assertIsNone(rule["config"]["properties"].get("supportsJsonSchemaOutput"))
        self.assertIsNone(rule["config"]["properties"].get("supportsNativeWebSearch"))

        status, before_state = self.request("/api/state")
        current_model = find_item(
            find_item(before_state["connections"], "id", connection["id"])["models"],
            "id",
            "mock-vision-1",
        )
        status, all_on = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-vision-1"]}],
                "targets": [{"id": "zcode", "enabled": True, "options": {"keyMode": "none"}}],
                "capabilityModes": {
                    "vision": "on",
                    "tools": "on",
                    "video": "on",
                    "pdf": "on",
                },
            }
        )
        self.assertEqual(status, 200, json_text(all_on))
        all_on_doc = json.loads(
            find_item(all_on["plan"]["files"], "targetId", "zcode")["contentMasked"]
        )
        all_on_rule = find_item(
            all_on_doc["config"]["modelConfigRules"]["providerModelRules"],
            "modelId",
            "mock-vision-1",
        )
        self.assertEqual(
            all_on_rule["config"]["properties"],
            {
                "contextWindow": current_model["contextWindow"],
                "inputFormat": {"supportsImage": True},
            },
        )

        status, state = self.request("/api/state")
        stored = find_item(
            find_item(state["connections"], "id", connection["id"])["models"],
            "id",
            "mock-vision-1",
        )
        self.assertEqual(stored["vision"], True)
        self.assertIsNone(stored.get("structuredOutput"))
        self.assertIsNone(stored.get("video"))
        self.assertIsNone(stored.get("pdf"))

    # 41
    def test_041_dsh_always_disables_reasoning_regardless_of_reasoningmode(self):
        connection = self.__class__.openai_connection
        targets = [{"id": "dsh", "enabled": True, "options": {"keyMode": "none"}}]

        def body(reasoning_mode):
            return {
                "selections": [
                    {"connectionId": connection["id"], "modelIds": ["flat-a", "mock-vision-1"]}
                ],
                "targets": targets,
                "reasoningMode": reasoning_mode,
            }

        for mode in ("follow", "on", "off"):
            status, result = self.plan(body(mode))
            self.assertEqual(status, 200, json_text(result))
            text = find_item(result["plan"]["files"], "targetId", "dsh")["contentMasked"]
            self.assertEqual(
                len(re.findall(r"reasoningEfforts: false", text)), 2, f"{mode}: {text}"
            )
            self.assertNotRegex(text, r"reasoningEfforts: \{\}")

    # 42
    def test_042_persists_discoverpath_and_manual_overrides_across_reload_and_can_reset_them(self):
        connection = self.create_connection(
            {
                "label": "Persist Test",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "discoverPath": "/models",
            }
        )
        self.discover(connection)
        status, updated = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"contextWindow": 64000, "vision": True}}},
        )
        self.assertEqual(status, 200, json_text(updated))

        saved = json.loads(read_text(os.path.join(self.data_dir, "modelport.json")))
        saved_provider = find_item(saved["providers"], "id", connection["providerId"])
        self.assertEqual(saved_provider["discoverPath"], "/models")
        self.assertEqual(
            saved_provider["overrides"]["mock-text-1"], {"contextWindow": 64000, "vision": True}
        )
        self.assertTrue(any(m["id"] == "mock-text-1" for m in saved_provider["baseModels"]))

        status, reloaded = self.request("/api/config/reload", method="POST", body={})
        self.assertEqual(status, 200, json_text(reloaded))
        status, state = self.request("/api/state")
        restored = find_item(state["connections"], "id", connection["id"])
        self.assertEqual(restored["discoverPath"], "/models")
        self.assertEqual(
            restored["overrides"]["mock-text-1"], {"contextWindow": 64000, "vision": True}
        )
        model = find_item(restored["models"], "id", "mock-text-1")
        self.assertEqual(model["contextWindow"], 64000)
        self.assertEqual(model["vision"], True)
        self.assertEqual(model["sources"]["vision"], "manual")

        status, reset = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {}},
        )
        self.assertEqual(status, 200, json_text(reset))
        status, state = self.request("/api/state")
        restored = find_item(state["connections"], "id", connection["id"])
        model = find_item(restored["models"], "id", "mock-text-1")
        self.assertEqual(model["contextWindow"], 128000)
        self.assertIsNone(model["vision"])

    # 43
    def test_043_rejects_plans_when_target_files_or_provider_state_changed_and_blocks_reapplying(self):
        connection = self.create_connection(
            {
                "label": "Stale Plan Test",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.discover(connection)
        stale_dir = os.path.join(self.home, "stale-test")
        stale_file = os.path.join(stale_dir, "models.json")
        source_stale_file = os.path.join(stale_dir, "source-stale", "models.json")
        consumed_file = os.path.join(stale_dir, "consumed", "models.json")

        def make_plan(config_path):
            return self.plan(
                {
                    "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                    "targets": [
                        {"id": "pi", "enabled": True, "options": {"keyMode": "none", "configPath": config_path}}
                    ],
                }
            )

        status, file_plan = make_plan(stale_file)
        self.assertEqual(status, 200, json_text(file_plan))
        Path(stale_dir).mkdir(parents=True, exist_ok=True)
        write_text(stale_file, "external edit\n")
        status, stale_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": file_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 409, json_text(stale_apply))
        self.assertEqual(stale_apply["error"]["code"], "plan_stale")
        self.assertEqual(read_text(stale_file), "external edit\n")

        status, source_plan = make_plan(source_stale_file)
        self.assertEqual(status, 200, json_text(source_plan))
        status, changed = self.request(
            f"/api/connections/{connection['id']}/overrides",
            method="PUT",
            body={"overrides": {"mock-text-1": {"vision": True}}},
        )
        self.assertEqual(status, 200, json_text(changed))
        status, source_stale_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": source_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 409, json_text(source_stale_apply))
        self.assertEqual(source_stale_apply["error"]["code"], "plan_stale")
        self.assertEqual(os.path.exists(source_stale_file), False)

        status, consumed_plan = make_plan(consumed_file)
        self.assertEqual(status, 200, json_text(consumed_plan))
        status, first_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": consumed_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 200, json_text(first_apply))
        self.assertTrue(any(r.get("applied") for r in first_apply["results"]))
        status, second_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": consumed_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 409, json_text(second_apply))
        self.assertEqual(second_apply["error"]["code"], "plan_consumed")

    # 44
    def test_044_removed_connection_headers_disappear_on_next_apply_while_unrelated_target_headers_stay(self):
        connection = self.create_connection(
            {
                "label": "Header Ownership Test",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
                "headers": {"x-auth": "old", "x-keep": "one"},
            }
        )
        self.discover(connection)
        target_options = {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}}
        select = {
            "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
            "targets": [target_options],
        }
        file_path = os.path.join(self.home, ".config", "opencode", "opencode.json")

        status, first_plan = self.plan(select)
        self.assertEqual(status, 200, json_text(first_plan))
        status, first_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": first_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 200, json_text(first_apply))
        doc = json.loads(read_text(file_path))
        self.assertEqual(
            doc["providers"][connection["providerId"]]["headers"],
            {"x-auth": "old", "x-keep": "one"},
        )

        doc["providers"][connection["providerId"]]["headers"]["x-manual"] = "keep-me"
        write_text(file_path, json_text(doc, pretty=True) + "\n")

        status, patched = self.request(
            f"/api/connections/{connection['id']}",
            method="PATCH",
            body={"headers": {"x-keep": "two"}},
        )
        self.assertEqual(status, 200, json_text(patched))

        status, second_plan = self.plan(select)
        self.assertEqual(status, 200, json_text(second_plan))
        status, second_apply = self.request(
            "/api/apply",
            method="POST",
            body={"planId": second_plan["plan"]["id"], "backup": True},
        )
        self.assertEqual(status, 200, json_text(second_apply))
        doc = json.loads(read_text(file_path))
        self.assertEqual(
            doc["providers"][connection["providerId"]]["headers"],
            {"x-manual": "keep-me", "x-keep": "two"},
        )

    # 45
    def test_045_apply_with_empty_target_ids_writes_nothing(self):
        connection = self.create_connection(
            {
                "label": "Empty Target Filter",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        self.discover(connection)
        status, plan_payload = self.plan(
            {
                "selections": [{"connectionId": connection["id"], "modelIds": ["mock-text-1"]}],
                "targets": [
                    {"id": "opencode", "enabled": True, "options": {"keyMode": "none"}},
                    {"id": "pi", "enabled": True, "options": {"keyMode": "none"}},
                ],
            }
        )
        self.assertEqual(status, 200, json_text(plan_payload))
        self.assertGreaterEqual(len(plan_payload["plan"]["files"]), 2)
        status, applied = self.request(
            "/api/apply",
            method="POST",
            body={"planId": plan_payload["plan"]["id"], "targetIds": [], "backup": False},
        )
        self.assertEqual(status, 200, json_text(applied))
        self.assertEqual(applied["results"], [])

    # 46
    def test_046_reload_missing_config_returns_clear_error(self):
        config_path = Path(self.data_dir) / "modelport.json"
        saved = config_path.read_bytes()
        try:
            config_path.unlink()
            status, payload = self.request("/api/config/reload", method="POST", body={})
            self.assertEqual(status, 404, json_text(payload))
            self.assertEqual(payload["error"]["code"], "config_missing")
        finally:
            config_path.write_bytes(saved)

    # 47
    def test_047_restore_rejects_backup_path_outside_data_dir(self):
        outside = Path(self.temp_root) / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        target = Path(self.home) / ".config" / "opencode" / "opencode.json"
        record = {
            "id": "tampered-backup",
            "originalPath": str(target),
            "backupPath": str(outside),
            "targetId": "opencode",
            "targetName": "OpenCode",
            "createdAt": "2026-01-01T00:00:00.000Z",
            "size": 7,
        }
        self.app["store"].mutate(lambda state: state["backups"].append(record))
        try:
            status, payload = self.request("/api/backups/tampered-backup/restore", method="POST", body={})
            self.assertEqual(status, 403, json_text(payload))
            self.assertEqual(payload["error"]["code"], "unsafe_path")
        finally:
            self.app["store"].mutate(
                lambda state: state.__setitem__(
                    "backups", [item for item in state["backups"] if item.get("id") != "tampered-backup"]
                )
            )

    # 48
    def test_048_patch_rejects_blank_api_key_and_empty_label(self):
        connection = self.create_connection(
            {
                "label": "Patch Validation",
                "protocol": "openai-chat",
                "baseUrl": f"{self.mock.url}/v1",
                "apiKey": "test-key",
            }
        )
        status, payload = self.request(
            f"/api/connections/{connection['id']}", method="PATCH", body={"apiKey": "   "}
        )
        self.assertEqual(status, 400, json_text(payload))
        status, payload = self.request(
            f"/api/connections/{connection['id']}", method="PATCH", body={"label": ""}
        )
        self.assertEqual(status, 400, json_text(payload))
        status, state = self.request("/api/state")
        saved = find_item(state["connections"], "id", connection["id"])
        self.assertEqual(saved["hasKey"], True)
        self.assertEqual(saved["label"], "Patch Validation")


if __name__ == "__main__":
    unittest.main(verbosity=2)
