import { discoveryUrl, ensureOpenAiBase, stripVersionSuffix, UserError, maskSecretText } from "./util.mjs";
import { detectUniform, enrichModel } from "./enrich.mjs";

const PROBE_PNG =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nK0AAAAASUVORK5CYII=";

const MAX_PAGES = 10;
const MAX_MODELS = 5000;

export function makeHeaders(connection, apiKey) {
  const headers = {
    accept: "application/json",
    "user-agent": "modelport/0.1",
    ...(connection.headers || {}),
  };
  if (connection.protocol === "anthropic") {
    if (apiKey) headers["x-api-key"] = apiKey;
    headers["anthropic-version"] = headers["anthropic-version"] || "2023-06-01";
  } else if (apiKey) {
    headers.authorization = headers.authorization || `Bearer ${apiKey}`;
  }
  return headers;
}

const MAX_RESPONSE_BYTES = 32 * 1024 * 1024;

function timeoutError(url, timeoutMs) {
  return new UserError(`请求超时（${Math.round(timeoutMs / 1000)} 秒）：${url}`, { code: "timeout", status: 504 });
}

/** 读取响应体，限制总字节数，避免异常提供商返回超大内容耗尽内存。 */
async function readResponseText(res) {
  if (!res.body) return res.text();
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let received = 0;
  let text = "";
  let chunk = await reader.read();
  while (!chunk.done) {
    received += chunk.value.byteLength;
    if (received > MAX_RESPONSE_BYTES) {
      await reader.cancel().catch(() => {});
      throw new UserError(
        `提供商响应超过 ${Math.round(MAX_RESPONSE_BYTES / 1024 / 1024)} MB，已中止读取。`,
        { code: "response_too_large", status: 502, details: { url: res.url } },
      );
    }
    text += decoder.decode(chunk.value, { stream: true });
    chunk = await reader.read();
  }
  return text + decoder.decode();
}

async function fetchJson(url, { connection, apiKey, method = "GET", body, timeoutMs = 45_000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let res;
    try {
      res = await fetch(url, {
        method,
        headers: { ...makeHeaders(connection, apiKey), ...(body ? { "content-type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
        redirect: "follow",
      });
    } catch (error) {
      if (error.name === "AbortError") throw timeoutError(url, timeoutMs);
      const cause = error.cause?.code || error.cause?.message || error.message;
      throw new UserError(`无法连接提供商：${cause}`, { code: "network", status: 502, details: { url } });
    }
    let text;
    try {
      text = await readResponseText(res);
    } catch (error) {
      if (error.name === "AbortError") throw timeoutError(url, timeoutMs);
      throw error;
    }
    let json = null;
    if (text) {
      try {
        json = JSON.parse(text);
      } catch {
        /* handled below */
      }
    }
    if (!res.ok) {
      const snippet = maskSecretText(text.slice(0, 300).replace(/\s+/g, " ").trim(), [apiKey]);
      const message = res.status === 401 || res.status === 403
        ? `认证失败（HTTP ${res.status}），请检查 API Key 是否有权限。${snippet ? ` 提供商返回：${snippet}` : ""}`
        : res.status === 404
          ? `接口不存在（HTTP 404）：${url}。请确认 Base URL 是否需要包含 /v1，或查看服务商文档。`
          : res.status === 429
            ? "请求被限流（HTTP 429），请稍后再试。"
            : `提供商返回 HTTP ${res.status}${snippet ? `：${snippet}` : ""}`;
      throw new UserError(message, {
        code: "provider_http",
        status: 502,
        details: { httpStatus: res.status, url },
      });
    }
    if (json === null) {
      const snippet = maskSecretText(text.slice(0, 200).replace(/\s+/g, " ").trim(), [apiKey]);
      throw new UserError(`提供商返回的不是 JSON，可能地址不是 API 根路径。${snippet ? ` 响应开头：${snippet}` : ""}`, {
        code: "invalid_response",
        status: 502,
        details: { url },
      });
    }
    return { json, status: res.status, headers: res.headers };
  } finally {
    clearTimeout(timer);
  }
}

function firstNumber(...values) {
  for (const value of values) {
    const n = Number(value);
    if (Number.isFinite(n) && n > 0) return n;
  }
  return null;
}

function boolFrom(...values) {
  for (const value of values) {
    if (typeof value === "boolean") return value;
  }
  return undefined;
}

function normalizeRawModel(raw, protocol) {
  if (typeof raw === "string") raw = { id: raw };
  if (!raw || typeof raw !== "object") return null;
  let id = raw.id || raw.model || raw.name || raw.model_id || raw.modelId;
  if (!id || typeof id !== "string") return null;
  id = id.replace(/^models\//, "").trim();
  if (!id) return null;
  const display =
    raw.display_name || raw.displayName || raw.friendly_name || raw.friendlyName || raw.title ||
    (raw.name && raw.name !== id ? raw.name : null);
  const modalities = raw.modalities || raw.architecture || raw.capabilities || {};
  const inputModalities = raw.input_modalities || raw.inputModalities || modalities.input_modalities || modalities.input;
  const outputModalities = raw.output_modalities || raw.outputModalities || modalities.output_modalities || modalities.output;
  const supported = new Set(
    (raw.supported_parameters || raw.supportedParameters || raw.capabilities?.supported_parameters || []).map((x) =>
      String(x).toLowerCase(),
    ),
  );
  const vision = boolFrom(
    raw.supports_vision,
    raw.supportsVision,
    raw.vision,
    raw.capabilities?.vision,
    raw.capabilities?.image_input,
    Array.isArray(inputModalities) ? inputModalities.includes("image") : undefined,
    raw.modality?.includes?.("image") ? true : undefined,
  );
  const reasoning = boolFrom(
    raw.supports_reasoning,
    raw.supportsReasoning,
    raw.capabilities?.reasoning,
    Array.isArray(raw.reasoning_options) && raw.reasoning_options.length ? true : undefined,
    Array.isArray(raw.effort?.supported_levels) && raw.effort.supported_levels.length ? true : undefined,
    supported.has("reasoning") || supported.has("reasoning_effort") || supported.has("include_reasoning") ? true : undefined,
  );
  const tools = boolFrom(
    raw.supports_tools,
    raw.supportsTools,
    raw.capabilities?.tools,
    raw.capabilities?.tool_calls,
    raw.tool_call,
    supported.has("tools") || supported.has("tool_choice") ? true : undefined,
  );
  const video = boolFrom(
    raw.supports_video,
    raw.supportsVideo,
    raw.video,
    raw.capabilities?.video,
    Array.isArray(inputModalities) ? inputModalities.includes("video") : undefined,
  );
  const pdf = boolFrom(
    raw.supports_pdf,
    raw.supportsPdf,
    raw.pdf,
    raw.file_input,
    raw.capabilities?.pdf,
    Array.isArray(inputModalities) ? inputModalities.includes("pdf") || inputModalities.includes("file") : undefined,
  );
  const structuredOutput = boolFrom(
    raw.supports_structured_output,
    raw.supportsStructuredOutput,
    raw.structured_output,
    raw.structuredOutput,
    raw.capabilities?.structured_output,
    raw.capabilities?.structuredOutput,
    raw.capabilities?.json_schema,
    supported.has("structured_outputs") || supported.has("json_schema") ? true : undefined,
  );
  const webSearch = boolFrom(
    raw.supports_web_search,
    raw.supportsWebSearch,
    raw.web_search,
    raw.webSearch,
    raw.capabilities?.web_search,
    raw.capabilities?.webSearch,
    supported.has("web_search_options") || supported.has("web_search") ? true : undefined,
  );
  // DeepSeek 风格：api_capabilities.anthropic_messages.system_prompt_update
  // 为 in-history 时，表示系统消息可以在对话中途插入。
  const systemPromptUpdate = raw.api_capabilities?.anthropic_messages?.system_prompt_update;
  const midConversationSystem = typeof systemPromptUpdate === "string"
    ? systemPromptUpdate === "in-history"
    : boolFrom(
        raw.supports_mid_conversation_system,
        raw.supportsMidConversationSystem,
        raw.mid_conversation_system,
        raw.midConversationSystem,
        raw.capabilities?.mid_conversation_system,
        raw.capabilities?.midConversationSystem,
      );
  const createdRaw = raw.created ?? raw.created_at ?? raw.createdAt;
  let created = null;
  if (typeof createdRaw === "number" && Number.isFinite(createdRaw)) {
    const date = new Date(createdRaw > 1e12 ? createdRaw : createdRaw * 1000);
    if (!Number.isNaN(date.getTime())) created = date.toISOString();
  } else if (typeof createdRaw === "string" && !Number.isNaN(Date.parse(createdRaw))) {
    created = new Date(createdRaw).toISOString();
  }
  return {
    id,
    displayName: typeof display === "string" ? display.trim() : null,
    created,
    ownedBy: raw.owned_by || raw.ownedBy || raw.provider || null,
    contextWindow: firstNumber(
      raw.context_length,
      raw.contextLength,
      raw.context_window,
      raw.contextWindow,
      raw.max_context_length,
      raw.max_context_tokens,
      raw.max_model_len,
      raw.inputTokenLimit,
      raw.limits?.context,
      raw.limit?.context,
      raw.top_provider?.context_length,
    ),
    maxOutput: firstNumber(
      raw.max_output_tokens,
      raw.maxOutputTokens,
      raw.max_completion_tokens,
      raw.outputTokenLimit,
      raw.limits?.output,
      raw.limit?.output,
      raw.top_provider?.max_completion_tokens,
    ),
    vision,
    reasoning,
    tools,
    video,
    pdf,
    structuredOutput,
    webSearch,
    midConversationSystem,
    reasoningEfforts: Array.isArray(raw.reasoning_efforts)
      ? raw.reasoning_efforts
      : Array.isArray(raw.reasoning_options)
        ? raw.reasoning_options.flatMap((x) => x?.values || []).filter((x) => typeof x === "string")
        : Array.isArray(raw.effort?.supported_levels)
          ? raw.effort.supported_levels.filter((x) => typeof x === "string")
          : [],
    modalities:
      Array.isArray(inputModalities) || Array.isArray(outputModalities)
        ? {
            input: Array.isArray(inputModalities) ? inputModalities.map(String) : ["text"],
            output: Array.isArray(outputModalities) ? outputModalities.map(String) : ["text"],
          }
        : null,
    rawType: raw.type || raw.object || null,
    protocol,
  };
}

function extractList(json, protocol) {
  if (Array.isArray(json)) return json;
  if (Array.isArray(json.data)) return json.data;
  if (Array.isArray(json.models)) return json.models;
  if (json.data && typeof json.data === "object") return Object.values(json.data);
  if (json.result && Array.isArray(json.result.data)) return json.result.data;
  return [];
}

async function discoverOpenAi(connection, apiKey) {
  const primary = discoveryUrl(connection.protocol, connection.baseUrl, connection.discoverPath);
  const candidates = [primary];
  if (!connection.discoverPath) {
    try {
      const url = new URL(connection.baseUrl);
      const root = url.origin;
      const altRoot = `${root}/models`;
      if (!candidates.includes(altRoot)) candidates.push(altRoot);
      if (url.pathname.endsWith("/v1")) {
        const alt = `${root}/models`;
        if (!candidates.includes(alt)) candidates.push(alt);
      }
    } catch {
      /* ignore */
    }
  }
  let lastError = null;
  for (const endpoint of candidates) {
    try {
      const { json } = await fetchJson(endpoint, { connection, apiKey });
      const list = extractList(json, connection.protocol);
      if (!list.length) {
        lastError = new UserError("接口返回成功，但没有找到模型列表。请确认该服务实现了 GET /models。", {
          code: "empty_models",
          status: 502,
        });
        continue;
      }
      return { endpoint, raw: list, warnings: [] };
    } catch (error) {
      lastError = error;
      if (error.details?.httpStatus !== 404 || candidates.length === 1) break;
    }
  }
  throw lastError;
}

async function discoverAnthropic(connection, apiKey) {
  const root = stripVersionSuffix(connection.baseUrl, ["v1"]);
  const baseEndpoint = discoveryUrl("anthropic", connection.baseUrl, connection.discoverPath);
  const collected = [];
  let after = null;
  let endpoint = baseEndpoint;
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const url = new URL(baseEndpoint);
    url.searchParams.set("limit", "1000");
    if (after) url.searchParams.set("after_id", after);
    endpoint = url.toString();
    const { json } = await fetchJson(endpoint, { connection, apiKey });
    const data = Array.isArray(json.data) ? json.data : [];
    collected.push(...data);
    if (!json.has_more || !json.last_id || data.length === 0) break;
    after = json.last_id;
  }
  if (!collected.length) {
    throw new UserError("Anthropic 接口返回成功，但模型列表为空。", { code: "empty_models", status: 502 });
  }
  return { endpoint: `${root}/v1/models`, raw: collected, warnings: [] };
}

export async function discoverModels({ connection, apiKey, logger = () => {} }) {
  let result;
  if (connection.protocol === "anthropic") result = await discoverAnthropic(connection, apiKey);
  else result = await discoverOpenAi(connection, apiKey);

  // 先做通用上限检查，再进入各协议共用的归一化与能力补全。
  if (result.raw.length > MAX_MODELS) {
    throw new UserError(
      `提供商返回了 ${result.raw.length} 个模型，超过 ${MAX_MODELS} 个上限；请检查接口是否返回了异常数据。`,
      { code: "too_many_models", status: 502 },
    );
  }
  const rawModels = result.raw.map((raw) => normalizeRawModel(raw, connection.protocol)).filter(Boolean);
  if (!rawModels.length) {
    throw new UserError("模型列表中没有可识别的模型 ID。", { code: "empty_models", status: 502 });
  }
  const uniform = detectUniform(rawModels);
  const models = rawModels.map((raw) => enrichModel(raw));
  models.sort((a, b) => {
    if (a.type !== b.type) return a.type === "chat" ? -1 : 1;
    return a.id.localeCompare(b.id);
  });
  const warnings = [...result.warnings];
  if (uniform.context.suspicious) {
    warnings.push(
      `该提供商把 ${uniform.context.matches}/${uniform.context.count} 个模型的上下文都报成 ${uniform.context.value}；已按提供商返回的原值保存，如果与实际不符请手动修改。`,
    );
  }
  logger(`discovered ${models.length} models from ${result.endpoint}`);
  return {
    endpoint: result.endpoint,
    fetchedAt: new Date().toISOString(),
    count: models.length,
    uniform,
    warnings,
    models,
  };
}

export async function probeModel({ connection, apiKey, model, kind = "chat" }) {
  const started = Date.now();
  try {
    if (connection.protocol === "anthropic") {
      const root = stripVersionSuffix(connection.baseUrl, ["v1"]);
      const content =
        kind === "vision"
          ? [
              { type: "image", source: { type: "base64", media_type: "image/png", data: PROBE_PNG } },
              { type: "text", text: "Describe this image in one word." },
            ]
          : "ping";
      const { json, status } = await fetchJson(`${root}/v1/messages`, {
        connection,
        apiKey,
        method: "POST",
        body: { model: model.id, max_tokens: 8, messages: [{ role: "user", content }] },
        timeoutMs: 60_000,
      });
      return { ok: true, supported: true, latencyMs: Date.now() - started, message: summarize(json), status };
    }
    if (connection.protocol === "openai-responses") {
      const base = ensureOpenAiBase(connection.baseUrl);
      const input =
        kind === "vision"
          ? [
              {
                role: "user",
                content: [
                  { type: "input_image", image_url: `data:image/png;base64,${PROBE_PNG}` },
                  { type: "input_text", text: "Describe this image in one word." },
                ],
              },
            ]
          : "ping";
      const { json, status } = await fetchJson(`${base}/responses`, {
        connection,
        apiKey,
        method: "POST",
        body: { model: model.id, input, max_output_tokens: 16 },
        timeoutMs: 60_000,
      });
      return { ok: true, supported: true, latencyMs: Date.now() - started, message: summarize(json), status };
    }
    const base = ensureOpenAiBase(connection.baseUrl);
    const content =
      kind === "vision"
        ? [
            { type: "text", text: "Describe this image in one word." },
            { type: "image_url", image_url: { url: `data:image/png;base64,${PROBE_PNG}` } },
          ]
        : "ping";
    const body = { model: model.id, messages: [{ role: "user", content }], max_tokens: 16, stream: false };
    try {
      const { json, status } = await fetchJson(`${base}/chat/completions`, {
        connection,
        apiKey,
        method: "POST",
        body,
        timeoutMs: 60_000,
      });
      return { ok: true, supported: true, latencyMs: Date.now() - started, message: summarize(json), status };
    } catch (error) {
      // Some reasoning endpoints require max_completion_tokens rather than max_tokens.
      if (/max_tokens/i.test(error.message)) {
        const { json, status } = await fetchJson(`${base}/chat/completions`, {
          connection,
          apiKey,
          method: "POST",
          body: { ...body, max_tokens: undefined, max_completion_tokens: 16 },
          timeoutMs: 60_000,
        });
        return { ok: true, supported: true, latencyMs: Date.now() - started, message: summarize(json), status };
      }
      throw error;
    }
  } catch (error) {
    const message = maskSecretText(error.message, [apiKey]);
    if (kind === "vision" && /image|vision|multimodal|media|unsupported|invalid.*content/i.test(message)) {
      return {
        ok: true,
        supported: false,
        latencyMs: Date.now() - started,
        message: `模型似乎不接受图片输入：${message}`,
        status: error.details?.httpStatus || null,
      };
    }
    return {
      ok: false,
      supported: null,
      latencyMs: Date.now() - started,
      message,
      status: error.details?.httpStatus || null,
    };
  }
}

function summarize(json) {
  try {
    const text =
      json?.choices?.[0]?.message?.content ||
      json?.content?.[0]?.text ||
      json?.output?.[0]?.content?.[0]?.text ||
      json?.candidates?.[0]?.content?.parts?.[0]?.text ||
      "";
    return String(text).slice(0, 80) || "请求成功";
  } catch {
    return "请求成功";
  }
}
