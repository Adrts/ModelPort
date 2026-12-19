/**
 * Transport for the native desktop frontend.
 *
 * Desktop <-> backend communication uses the child process standard streams
 * (stdin/stdout) with newline-delimited JSON messages. No TCP port, HTTP
 * server, token or network stack is involved.
 *
 * Request:  { "id": 1, "method": "GET", "path": "/api/state", "body": {} }
 * Response: { "id": 1, "ok": true, "status": 200, "body": { ... } }
 * Error:    { "id": 1, "ok": false, "status": 400, "error": { "message", "code" } }
 */
import readline from "node:readline";
import { createCore } from "./app.mjs";
import { UserError } from "../core/util.mjs";

export async function startStdioServer({ input = process.stdin, output = process.stdout, core: existingCore } = {}) {
  const isMainChannel = input === process.stdin;
  if (isMainChannel) {
    // stdout is reserved for protocol frames; redirect stray logs to stderr.
    console.log = (...args) => console.error(...args);
  }

  const core = existingCore || (await createCore());

  const write = (message) => {
    const line = `${JSON.stringify(message)}\n`;
    try {
      output.write(line);
    } catch {
      /* parent closed the pipe */
    }
  };

  const errorResult = (error) => {
    const status = error instanceof UserError ? error.status : 500;
    if (status >= 500) console.error(`[error] ${error?.stack || error?.message || error}`);
    const payload = {
      message: error?.message || "服务器内部错误",
      code: error?.code || "internal_error",
    };
    if (error?.details !== undefined) payload.details = error.details;
    return { status, error: payload };
  };

  const handleLine = async (rawLine) => {
    const line = rawLine.trim();
    if (!line) return;
    let message;
    try {
      message = JSON.parse(line);
    } catch {
      write({ id: null, ok: false, ...errorResult(new UserError("请求不是合法 JSON。", { code: "invalid_json" })) });
      return;
    }
    if (!message || typeof message !== "object" || Array.isArray(message)) {
      write({
        id: null,
        ok: false,
        ...errorResult(new UserError("请求格式无效。", { code: "invalid_request" })),
      });
      return;
    }
    if (message.type === "shutdown") {
      shutdown();
      return;
    }
    const id = message.id ?? null;
    const method = String(message.method || "GET").toUpperCase();
    const pathname = String(message.path || "/");
    const body = message.body === undefined || message.body === null ? {} : message.body;
    const started = Date.now();
    try {
      const { status, payload } = await core.dispatch(method, pathname, body);
      const ms = Date.now() - started;
      if (ms > 1500) console.error(`[slow] ${method} ${pathname} ${ms}ms`);
      write({ id, ok: true, status, body: payload === undefined ? null : payload });
    } catch (error) {
      write({ id, ok: false, ...errorResult(error) });
    }
  };

  let closing = false;
  let rl = null;
  const shutdown = () => {
    if (closing) return;
    closing = true;
    try {
      rl?.close();
    } catch {
      /* already closed */
    }
    if (isMainChannel) process.exit(0);
  };

  rl = readline.createInterface({ input, crlfDelay: Infinity });
  rl.on("line", (line) => {
    void handleLine(line);
  });
  rl.on("close", shutdown);

  if (isMainChannel) {
    process.on("SIGINT", shutdown);
    process.on("SIGTERM", shutdown);
    output.on("error", shutdown);
  }

  write({ type: "ready", protocol: 1, transport: "stdio", pid: process.pid });
  return { core, close: () => rl.close() };
}
