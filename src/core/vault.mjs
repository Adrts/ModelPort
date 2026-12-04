import { readFile } from "node:fs/promises";
import path from "node:path";
import { chmod } from "node:fs/promises";
import { keyHint, writeFileAtomic } from "./util.mjs";

const FILE_VERSION = 1;

/**
 * API keys live outside state.json so that state can be copied, debugged or
 * shown in the UI without ever exposing credentials. The file is written with
 * user-only permissions. This is a local-first tool; the OS account is the
 * trust boundary.
 */
export class Vault {
  constructor(dataDir) {
    this.path = path.join(dataDir, "credentials.json");
    this.keys = new Map();
    this.loaded = false;
  }

  async load() {
    if (this.loaded) return this;
    try {
      const raw = await readFile(this.path, "utf8");
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed.keys === "object" && parsed.keys !== null) {
        for (const [id, value] of Object.entries(parsed.keys)) {
          if (typeof value === "string") this.keys.set(id, value);
        }
      }
    } catch (error) {
      if (error.code !== "ENOENT") throw new Error(`无法读取凭据库 ${this.path}: ${error.message}`);
    }
    this.loaded = true;
    return this;
  }

  async save() {
    const data = JSON.stringify(
      { version: FILE_VERSION, updatedAt: new Date().toISOString(), keys: Object.fromEntries(this.keys) },
      null,
      2,
    );
    await writeFileAtomic(this.path, `${data}\n`, { mode: 0o600 });
    try {
      await chmod(this.path, 0o600);
    } catch {
      /* Windows ignores POSIX modes */
    }
  }

  get(id) {
    return this.keys.get(id) || "";
  }

  has(id) {
    return Boolean(this.keys.get(id));
  }

  hint(id) {
    return keyHint(this.keys.get(id));
  }

  /** 连接可用的密钥：优先凭据库，其次连接指定的环境变量。 */
  resolve(connection, env = process.env) {
    return this.get(connection.id) || (connection.keyEnv ? env[connection.keyEnv] || "" : "");
  }

  async set(id, key) {
    if (key) this.keys.set(id, String(key).trim());
    else this.keys.delete(id);
    await this.save();
  }

  async delete(id) {
    if (this.keys.delete(id)) await this.save();
  }
}
