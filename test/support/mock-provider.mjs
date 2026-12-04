import { createServer } from "node:http";

const OPENAI_MODELS = [
  {
    id: "mock-vision-1",
    display_name: "Mock Vision One",
    context_length: 200000,
    max_output_tokens: 32000,
    architecture: { input_modalities: ["text", "image"], output_modalities: ["text"] },
    supported_parameters: ["tools", "reasoning", "reasoning_effort"],
  },
  {
    id: "mock-text-1",
    context_length: 128000,
    max_output_tokens: 16384,
    supported_parameters: ["tools"],
  },
  ...Array.from({ length: 7 }, (_, index) => ({
    id: `flat-${String.fromCharCode(97 + index)}`,
    context_length: 999999,
    max_output_tokens: 32768,
  })),
  { id: "text-embedding-3-large", context_length: 8192 },
];

export async function startMockProvider() {
  const hits = [];
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host}`);
    const path = url.pathname;
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const bodyText = Buffer.concat(chunks).toString("utf8");
    let body = null;
    try {
      body = bodyText ? JSON.parse(bodyText) : null;
    } catch {
      body = null;
    }
    hits.push({ method: req.method, path, body });
    const json = (status, payload) => {
      const text = JSON.stringify(payload);
      res.writeHead(status, { "content-type": "application/json", "content-length": Buffer.byteLength(text) });
      res.end(text);
    };

    if (path === "/v1/models") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      return json(200, { data: OPENAI_MODELS });
    }

    if (path === "/many/v1/models") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      return json(200, { data: Array.from({ length: 5001 }, (_, index) => ({ id: `many-${index}` })) });
    }

    if (path === "/weird/v1/models") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      // Handcrafted body on purpose: 1e400 parses to Infinity, 1e300 is finite
      // but beyond the Date range — both used to crash .toISOString().
      const text =
        '{"data":[' +
        '{"id":"weird-inf","created":1e400},' +
        '{"id":"weird-huge","created":1e300},' +
        '{"id":"weird-ok","created":1735689600}' +
        "]}";
      res.writeHead(200, { "content-type": "application/json", "content-length": Buffer.byteLength(text) });
      res.end(text);
      return;
    }

    if (path === "/caps/v1/models") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      return json(200, {
        data: [
          {
            id: "caps-all",
            name: "Caps All",
            context_length: 128000,
            max_output_tokens: 16000,
            architecture: { input_modalities: ["text", "image", "video", "file"], output_modalities: ["text"] },
            supported_parameters: ["tools", "reasoning", "reasoning_effort", "structured_outputs", "web_search_options"],
            reasoning_efforts: ["low", "high"],
          },
          {
            id: "caps-text",
            name: "Caps Text",
            context_length: 64000,
            architecture: { input_modalities: ["text"], output_modalities: ["text"] },
            supported_parameters: [],
          },
        ],
      });
    }

    if (path === "/deepseek/v1/models") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      return json(200, {
        object: "list",
        data: [
          {
            id: "ds-flash",
            object: "model",
            owned_by: "deepseek",
            name: "DeepSeek Flash",
            context_window: 1048576,
            max_output_tokens: 393216,
            input_modalities: ["text", "image"],
            output_modalities: ["text"],
            effort: { supported_levels: ["low", "high", "max"], default_level: "high" },
            api_capabilities: {
              anthropic_messages: { system_prompt_update: "in-history", tool_update: "addition-only" },
            },
          },
          {
            id: "ds-pro",
            object: "model",
            owned_by: "deepseek",
            name: "DeepSeek Pro",
            context_window: 1048576,
            max_output_tokens: 393216,
            input_modalities: ["text"],
            output_modalities: ["text"],
            effort: { supported_levels: ["low", "high", "max"], default_level: "high" },
            api_capabilities: {
              anthropic_messages: { system_prompt_update: "leading-only", tool_update: "leading-only" },
            },
          },
        ],
      });
    }

    if (path === "/v1/chat/completions") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      const model = body?.model || "";
      const hasImage = Array.isArray(body?.messages?.[0]?.content)
        ? body.messages[0].content.some((part) => part.type === "image_url")
        : false;
      if (hasImage && model === "mock-text-1") {
        return json(400, { error: { message: "image input is not supported by this model" } });
      }
      return json(200, { choices: [{ message: { role: "assistant", content: "pong" } }] });
    }

    if (path === "/v1/responses") {
      if (req.headers.authorization !== "Bearer test-key") return json(401, { error: { message: "bad key" } });
      return json(200, { output: [{ content: [{ type: "output_text", text: "pong" }] }] });
    }

    if (path === "/anthropic/v1/models") {
      if (req.headers["x-api-key"] !== "anthropic-key") return json(401, { error: { message: "bad key" } });
      return json(200, {
        data: [{ id: "mock-claude-3-5-sonnet", display_name: "Mock Claude One", created_at: "2026-01-01T00:00:00Z" }],
        has_more: false,
        last_id: null,
      });
    }

    if (path === "/anthropic/v1/messages") {
      if (req.headers["x-api-key"] !== "anthropic-key") return json(401, { error: { message: "bad key" } });
      return json(200, { content: [{ type: "text", text: "pong" }] });
    }

    return json(404, { error: { message: "not found" } });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  return {
    url: `http://127.0.0.1:${port}`,
    hits,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}
