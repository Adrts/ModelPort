"""Model discovery and probing (OpenAI / Anthropic compatible endpoints)."""
from __future__ import annotations

import errno
import functools
import json
import re
from typing import Any
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from .enrich import detect_uniform, enrich_model
from .util import (
    UserError,
    discovery_url,
    ensure_openai_base,
    is_finite_number,
    js_json_dumps,
    js_number,
    js_round,
    js_str,
    js_trim,
    js_truthy,
    js_values,
    mask_secret_text,
    now_iso,
    parse_js_date,
    strip_version_suffix,
)

PROBE_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nK0AAAAASUVORK5CYII="
MAX_PAGES = 10
MAX_MODELS = 5000
MAX_RESPONSE_BYTES = 32 * 1024 * 1024


def make_headers(connection, api_key):
    headers = {
        "accept": "application/json",
        "user-agent": "modelport/0.1",
    }
    custom = connection.get("headers")
    if isinstance(custom, dict):
        headers.update(custom)
    lower_names = {name.lower() for name in headers}
    if connection.get("protocol") == "anthropic":
        if api_key and "x-api-key" not in lower_names:
            headers["x-api-key"] = api_key
        if "anthropic-version" not in lower_names:
            headers["anthropic-version"] = "2023-06-01"
    elif api_key and "authorization" not in lower_names:
        headers["authorization"] = f"Bearer {api_key}"
    return headers


def _timeout_error(url, timeout_ms):
    return UserError(
        f"请求超时（{js_round(timeout_ms / 1000)} 秒）：{url}",
        code="timeout",
        status=504,
    )


def _decode_body(response, url):
    chunks = []
    received = 0
    while True:
        chunk = response.read(65536)
        if not chunk:
            break
        received += len(chunk)
        if received > MAX_RESPONSE_BYTES:
            raise UserError(
                f"提供商响应超过 {js_round(MAX_RESPONSE_BYTES / 1024 / 1024)} MB，已中止读取。",
                code="response_too_large",
                status=502,
                details={"url": url},
            )
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", errors="replace")


def _origin(url):
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port is None and scheme in ("http", "https"):
        port = 443 if scheme == "https" else 80
    return (scheme, host, port)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects without leaking credentials to another origin or over plain HTTP."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() not in ("http", "https"):
            raise urllib.error.HTTPError(req.full_url, code, "不允许的重定向协议", headers, fp)
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect is None:
            return None
        downgrade = _origin(req.full_url)[0] == "https" and _origin(newurl)[0] == "http"
        if downgrade or _origin(newurl) != _origin(req.full_url):
            redirect.headers.clear()
            redirect.add_header("accept", "application/json")
            redirect.add_header("user-agent", "modelport/0.1")
        return redirect


def _open_request(request, timeout_seconds):
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    return opener.open(request, timeout=timeout_seconds)


def _network_cause(reason):
    if isinstance(reason, BaseException):
        code = getattr(reason, "strerror", None) or str(reason)
        if isinstance(reason, socket.gaierror):
            return "ENOTFOUND"
        if isinstance(reason, ConnectionRefusedError) or getattr(reason, "errno", None) == errno.ECONNREFUSED:
            return "ECONNREFUSED"
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "ETIMEDOUT"
        return str(code)
    return str(reason)


def fetch_json(url, *, connection, api_key, method="GET", body=None, timeout_ms=45_000):
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        raise UserError("提供商地址必须使用 http 或 https 协议。", code="invalid_url", status=400)
    headers = make_headers(connection, api_key)
    data = None
    if body is not None and js_truthy(body):
        if not any(name.lower() == "content-type" for name in headers):
            headers["content-type"] = "application/json"
        data = js_json_dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    for name, value in headers.items():
        request.add_header(name, value)
    timeout_seconds = max(0.001, timeout_ms / 1000.0)
    try:
        response = _open_request(request, timeout_seconds)
        status = getattr(response, "status", None) or response.getcode()
        try:
            text = _decode_body(response, url)
        finally:
            response.close()
        response_headers = dict(response.headers.items()) if response.headers else {}
    except urllib.error.HTTPError as error:
        status = error.code
        try:
            text = _decode_body(error, url)
        finally:
            try:
                error.close()
            except Exception:  # noqa: BLE001
                pass
        response_headers = dict(error.headers.items()) if error.headers else {}
    except UserError:
        raise
    except TimeoutError:
        raise _timeout_error(url, timeout_ms) from None
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise _timeout_error(url, timeout_ms) from None
        raise UserError(
            f"无法连接提供商：{_network_cause(reason)}",
            code="network",
            status=502,
            details={"url": url},
        ) from None
    except OSError as error:
        if isinstance(error, (socket.timeout, TimeoutError)):
            raise _timeout_error(url, timeout_ms) from None
        raise UserError(
            f"无法连接提供商：{_network_cause(error)}",
            code="network",
            status=502,
            details={"url": url},
        ) from None

    parsed = None
    if text:
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            parsed = None
    if not (200 <= int(status) < 300):
        snippet = mask_secret_text(re.sub(r"\s+", " ", text[:300]).strip(), [api_key])
        if status in (401, 403):
            message = f"认证失败（HTTP {status}），请检查 API Key 是否有权限。" + (f" 提供商返回：{snippet}" if snippet else "")
        elif status == 404:
            message = f"接口不存在（HTTP 404）：{url}。请确认 Base URL 是否需要包含 /v1，或查看服务商文档。"
        elif status == 429:
            message = "请求被限流（HTTP 429），请稍后再试。"
        else:
            message = f"提供商返回 HTTP {status}" + (f"：{snippet}" if snippet else "")
        raise UserError(
            message,
            code="provider_http",
            status=502,
            details={"httpStatus": int(status), "url": url},
        )
    if parsed is None:
        snippet = mask_secret_text(re.sub(r"\s+", " ", text[:200]).strip(), [api_key])
        raise UserError(
            "提供商返回的不是 JSON，可能地址不是 API 根路径。" + (f" 响应开头：{snippet}" if snippet else ""),
            code="invalid_response",
            status=502,
            details={"url": url},
        )
    return {"json": parsed, "status": int(status), "headers": response_headers}


def _first_number(*values):
    for value in values:
        number = js_number(value)
        if is_finite_number(number) and number > 0:
            return number
    return None


def _bool_from(*values):
    for value in values:
        if isinstance(value, bool):
            return value
    return None


def _first_truthy(*values):
    for value in values:
        if js_truthy(value):
            return value
    return None


def normalize_raw_model(raw, protocol):
    if isinstance(raw, str):
        raw = {"id": raw}
    if not isinstance(raw, dict):
        return None
    model_id = _first_truthy(raw.get("id"), raw.get("model"), raw.get("name"), raw.get("model_id"), raw.get("modelId"))
    if not isinstance(model_id, str) or not model_id:
        return None
    model_id = re.sub(r"^models/", "", model_id)
    model_id = js_trim(model_id)
    if not model_id:
        return None
    raw_name = raw.get("name")
    display = _first_truthy(
        raw.get("display_name"),
        raw.get("displayName"),
        raw.get("friendly_name"),
        raw.get("friendlyName"),
        raw.get("title"),
        raw_name if js_truthy(raw_name) and raw_name != model_id else None,
    )
    modalities = _first_truthy(raw.get("modalities"), raw.get("architecture"), raw.get("capabilities"))
    if not isinstance(modalities, dict):
        modalities = {}
    raw_capabilities = raw.get("capabilities")
    capabilities: dict[str, Any] = raw_capabilities if isinstance(raw_capabilities, dict) else {}
    input_modalities = _first_truthy(
        raw.get("input_modalities"),
        raw.get("inputModalities"),
        modalities.get("input_modalities"),
        modalities.get("input"),
    )
    output_modalities = _first_truthy(
        raw.get("output_modalities"),
        raw.get("outputModalities"),
        modalities.get("output_modalities"),
        modalities.get("output"),
    )
    supported_raw = _first_truthy(
        raw.get("supported_parameters"),
        raw.get("supportedParameters"),
        capabilities.get("supported_parameters"),
    )
    supported = set()
    if isinstance(supported_raw, list):
        for item in supported_raw:
            supported.add(js_str(item).lower())
    modality_raw = raw.get("modality")
    modality_image = None
    if isinstance(modality_raw, str):
        modality_image = True if "image" in modality_raw else None
    elif isinstance(modality_raw, list):
        modality_image = True if "image" in modality_raw else None
    vision = _bool_from(
        raw.get("supports_vision"),
        raw.get("supportsVision"),
        raw.get("vision"),
        capabilities.get("vision"),
        capabilities.get("image_input"),
        ("image" in input_modalities) if isinstance(input_modalities, list) else None,
        modality_image,
    )
    reasoning_options = raw.get("reasoning_options")
    effort_raw = raw.get("effort")
    effort = effort_raw if isinstance(effort_raw, dict) else {}
    reasoning = _bool_from(
        raw.get("supports_reasoning"),
        raw.get("supportsReasoning"),
        capabilities.get("reasoning"),
        True if isinstance(reasoning_options, list) and reasoning_options else None,
        True if isinstance(effort.get("supported_levels"), list) and effort["supported_levels"] else None,
        True if supported & {"reasoning", "reasoning_effort", "include_reasoning"} else None,
    )
    tools = _bool_from(
        raw.get("supports_tools"),
        raw.get("supportsTools"),
        capabilities.get("tools"),
        capabilities.get("tool_calls"),
        raw.get("tool_call"),
        True if supported & {"tools", "tool_choice"} else None,
    )
    created_raw = raw.get("created")
    if created_raw is None:
        created_raw = raw.get("created_at")
    if created_raw is None:
        created_raw = raw.get("createdAt")
    created = parse_js_date(created_raw)

    if isinstance(raw.get("reasoning_efforts"), list):
        reasoning_efforts = list(raw["reasoning_efforts"])
    elif isinstance(reasoning_options, list):
        reasoning_efforts = []
        for item in reasoning_options:
            values = item.get("values") if isinstance(item, dict) else None
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, str):
                        reasoning_efforts.append(value)
    elif isinstance(effort.get("supported_levels"), list):
        reasoning_efforts = [value for value in effort["supported_levels"] if isinstance(value, str)]
    else:
        reasoning_efforts = []

    raw_limits = raw.get("limits")
    limits_obj: dict[str, Any] = raw_limits if isinstance(raw_limits, dict) else {}
    raw_limit = raw.get("limit")
    limit_obj: dict[str, Any] = raw_limit if isinstance(raw_limit, dict) else {}
    raw_top = raw.get("top_provider")
    top_obj: dict[str, Any] = raw_top if isinstance(raw_top, dict) else {}
    if isinstance(input_modalities, list) or isinstance(output_modalities, list):
        modalities_out = {
            "input": [js_str(x) for x in input_modalities] if isinstance(input_modalities, list) else ["text"],
            "output": [js_str(x) for x in output_modalities] if isinstance(output_modalities, list) else ["text"],
        }
    else:
        modalities_out = None
    return {
        "id": model_id,
        "displayName": js_trim(display) if isinstance(display, str) else None,
        "created": created,
        "ownedBy": _first_truthy(raw.get("owned_by"), raw.get("ownedBy"), raw.get("provider")),
        "contextWindow": _first_number(
            raw.get("context_length"),
            raw.get("contextLength"),
            raw.get("context_window"),
            raw.get("contextWindow"),
            raw.get("max_context_length"),
            raw.get("max_context_tokens"),
            raw.get("max_model_len"),
            raw.get("inputTokenLimit"),
            limits_obj.get("context"),
            limit_obj.get("context"),
            top_obj.get("context_length"),
        ),
        "maxOutput": _first_number(
            raw.get("max_output_tokens"),
            raw.get("maxOutputTokens"),
            raw.get("max_completion_tokens"),
            raw.get("outputTokenLimit"),
            limits_obj.get("output"),
            limit_obj.get("output"),
            top_obj.get("max_completion_tokens"),
        ),
        "vision": vision,
        "reasoning": reasoning,
        "tools": tools,
        "reasoningEfforts": reasoning_efforts,
        "modalities": modalities_out,
        "rawType": _first_truthy(raw.get("type"), raw.get("object")),
        "protocol": protocol,
    }


def _extract_list(payload):
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("data"), list):
        return payload["data"]
    if isinstance(payload.get("models"), list):
        return payload["models"]
    if isinstance(payload.get("data"), dict):
        return list(js_values(payload["data"]))
    result = payload.get("result")
    if isinstance(result, dict) and isinstance(result.get("data"), list):
        return result["data"]
    return []


def _origin_of(url):
    parts = urllib.parse.urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _discover_openai(connection, api_key):
    primary = discovery_url(connection.get("protocol"), connection.get("baseUrl"), connection.get("discoverPath"))
    candidates = [primary]
    if not connection.get("discoverPath"):
        origin = _origin_of(connection.get("baseUrl") or "")
        if origin:
            alt_root = f"{origin}/models"
            if alt_root not in candidates:
                candidates.append(alt_root)
    last_error = None
    for endpoint in candidates:
        try:
            response = fetch_json(endpoint, connection=connection, api_key=api_key)
            items = _extract_list(response["json"])
            if not items:
                last_error = UserError(
                    "接口返回成功，但没有找到模型列表。请确认该服务实现了 GET /models。",
                    code="empty_models",
                    status=502,
                )
                continue
            return {"endpoint": endpoint, "raw": items, "warnings": []}
        except Exception as error:  # noqa: BLE001
            last_error = error
            http_status = error.details.get("httpStatus") if isinstance(error, UserError) and isinstance(error.details, dict) else None
            if http_status != 404 or len(candidates) == 1:
                break
    if isinstance(last_error, BaseException):
        raise last_error
    raise UserError("接口返回成功，但没有找到模型列表。请确认该服务实现了 GET /models。", code="empty_models", status=502)


def _discover_anthropic(connection, api_key):
    root = strip_version_suffix(connection.get("baseUrl"), ["v1"])
    base_endpoint = discovery_url("anthropic", connection.get("baseUrl"), connection.get("discoverPath"))
    collected = []
    after = None
    for _page in range(MAX_PAGES):
        parts = urllib.parse.urlsplit(base_endpoint)
        query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        query["limit"] = "1000"
        if after:
            query["after_id"] = after
        endpoint = urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), parts.fragment)
        )
        response = fetch_json(endpoint, connection=connection, api_key=api_key)
        payload = response["json"]
        raw_data = payload.get("data") if isinstance(payload, dict) else None
        data = raw_data if isinstance(raw_data, list) else []
        collected.extend(data)
        if not isinstance(payload, dict) or not payload.get("has_more") or not payload.get("last_id") or len(data) == 0:
            break
        after = payload["last_id"]
    if not collected:
        raise UserError("Anthropic 接口返回成功，但模型列表为空。", code="empty_models", status=502)
    return {"endpoint": f"{root}/v1/models", "raw": collected, "warnings": []}


def _locale_sort_key(value):
    text = js_str(value)
    key = []
    for ch in text:
        if ch == "_":
            key.append((0, 0))
        elif ch == "-":
            key.append((0, 1))
        elif ch == ".":
            key.append((0, 2))
        elif ch == "/":
            key.append((0, 3))
        elif "0" <= ch <= "9":
            key.append((1, ord(ch)))
        elif ch.isalpha():
            lower = ch.lower()
            key.append((2, ord(lower), 0 if ch == lower else 1))
        else:
            key.append((3, ord(ch)))
    return key


def _compare_models(a, b):
    if a["type"] != b["type"]:
        return -1 if a["type"] == "chat" else 1
    key_a = _locale_sort_key(a["id"])
    key_b = _locale_sort_key(b["id"])
    if key_a < key_b:
        return -1
    if key_a > key_b:
        return 1
    return 0


def discover_models(connection, api_key, logger=None):
    if connection.get("protocol") == "anthropic":
        result = _discover_anthropic(connection, api_key)
    else:
        result = _discover_openai(connection, api_key)
    if len(result["raw"]) > MAX_MODELS:
        raise UserError(
            f"提供商返回了 {len(result['raw'])} 个模型，超过 {MAX_MODELS} 个上限；请检查接口是否返回了异常数据。",
            code="too_many_models",
            status=502,
        )
    raw_models = []
    for raw in result["raw"]:
        normalized = normalize_raw_model(raw, connection.get("protocol"))
        if normalized:
            raw_models.append(normalized)
    if not raw_models:
        raise UserError("模型列表中没有可识别的模型 ID。", code="empty_models", status=502)
    uniform = detect_uniform(raw_models)
    models = [enrich_model(raw) for raw in raw_models]
    models.sort(key=functools.cmp_to_key(_compare_models))
    warnings = list(result["warnings"])
    if uniform["context"]["suspicious"]:
        ctx = uniform["context"]
        warnings.append(
            f"该提供商把 {ctx['matches']}/{ctx['count']} 个模型的上下文都报成 {js_str(ctx['value'])}；已按提供商返回的原值保存，如果与实际不符请手动修改。"
        )
    if logger:
        logger(f"discovered {len(models)} models from {result['endpoint']}")
    return {
        "endpoint": result["endpoint"],
        "fetchedAt": now_iso(),
        "count": len(models),
        "uniform": uniform,
        "warnings": warnings,
        "models": models,
    }


def _chain_get(value, *keys):
    current = value
    for key in keys:
        if isinstance(key, int):
            if isinstance(current, list) and 0 <= key < len(current):
                current = current[key]
            else:
                return None
        else:
            if isinstance(current, dict):
                current = current.get(key)
            else:
                return None
    return current


def _summarize(payload):
    try:
        text = (
            _chain_get(payload, "choices", 0, "message", "content")
            or _chain_get(payload, "content", 0, "text")
            or _chain_get(payload, "output", 0, "content", 0, "text")
            or _chain_get(payload, "candidates", 0, "content", "parts", 0, "text")
            or ""
        )
        return js_str(text)[:80] or "请求成功"
    except Exception:  # noqa: BLE001
        return "请求成功"


def probe_model(connection, api_key, model, kind="chat"):
    started = time.time()

    def elapsed():
        return round((time.time() - started) * 1000)

    try:
        if connection.get("protocol") == "anthropic":
            root = strip_version_suffix(connection.get("baseUrl"), ["v1"])
            content = (
                [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PROBE_PNG}},
                    {"type": "text", "text": "Describe this image in one word."},
                ]
                if kind == "vision"
                else "ping"
            )
            response = fetch_json(
                f"{root}/v1/messages",
                connection=connection,
                api_key=api_key,
                method="POST",
                body={"model": model["id"], "max_tokens": 8, "messages": [{"role": "user", "content": content}]},
                timeout_ms=60_000,
            )
            return {
                "ok": True,
                "supported": True,
                "latencyMs": elapsed(),
                "message": _summarize(response["json"]),
                "status": response["status"],
            }
        if connection.get("protocol") == "openai-responses":
            base = ensure_openai_base(connection.get("baseUrl"))
            input_value = (
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_image", "image_url": f"data:image/png;base64,{PROBE_PNG}"},
                            {"type": "input_text", "text": "Describe this image in one word."},
                        ],
                    }
                ]
                if kind == "vision"
                else "ping"
            )
            response = fetch_json(
                f"{base}/responses",
                connection=connection,
                api_key=api_key,
                method="POST",
                body={"model": model["id"], "input": input_value, "max_output_tokens": 16},
                timeout_ms=60_000,
            )
            return {
                "ok": True,
                "supported": True,
                "latencyMs": elapsed(),
                "message": _summarize(response["json"]),
                "status": response["status"],
            }
        base = ensure_openai_base(connection.get("baseUrl"))
        content = (
            [
                {"type": "text", "text": "Describe this image in one word."},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PROBE_PNG}"}},
            ]
            if kind == "vision"
            else "ping"
        )
        body = {"model": model["id"], "messages": [{"role": "user", "content": content}], "max_tokens": 16, "stream": False}
        try:
            response = fetch_json(
                f"{base}/chat/completions",
                connection=connection,
                api_key=api_key,
                method="POST",
                body=body,
                timeout_ms=60_000,
            )
            return {
                "ok": True,
                "supported": True,
                "latencyMs": elapsed(),
                "message": _summarize(response["json"]),
                "status": response["status"],
            }
        except Exception as error:  # noqa: BLE001
            if re.search(r"max_tokens", str(error), flags=re.IGNORECASE):
                retry_body = {
                    "model": model["id"],
                    "messages": [{"role": "user", "content": content}],
                    "stream": False,
                    "max_completion_tokens": 16,
                }
                response = fetch_json(
                    f"{base}/chat/completions",
                    connection=connection,
                    api_key=api_key,
                    method="POST",
                    body=retry_body,
                    timeout_ms=60_000,
                )
                return {
                    "ok": True,
                    "supported": True,
                    "latencyMs": elapsed(),
                    "message": _summarize(response["json"]),
                    "status": response["status"],
                }
            raise
    except Exception as error:  # noqa: BLE001
        message = mask_secret_text(str(error), [api_key])
        details = error.details if isinstance(error, UserError) and isinstance(error.details, dict) else {}
        http_status = details.get("httpStatus") or None
        if kind == "vision" and re.search(
            r"image|vision|multimodal|media|unsupported|invalid.*content",
            message,
            flags=re.IGNORECASE,
        ):
            return {
                "ok": True,
                "supported": False,
                "latencyMs": elapsed(),
                "message": f"模型似乎不接受图片输入：{message}",
                "status": http_status,
            }
        return {
            "ok": False,
            "supported": None,
            "latencyMs": elapsed(),
            "message": message,
            "status": http_status,
        }
