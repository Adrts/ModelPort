import { readFile } from "node:fs/promises";
import path from "node:path";
import { nowIso, writeFileAtomic } from "./util.mjs";

const STATE_VERSION = 1;

export function emptyState() {
  return {
    version: STATE_VERSION,
    createdAt: nowIso(),
    connections: [],
    backups: [],
    preferences: {
      selection: {},
      defaultModel: null,
      agents: {},
      limits: { maxOutput: 0, contextMode: "input", contextIncludesOutput: true },
    },
    settings: {
      backupBeforeWrite: true,
      includeCosts: false,
    },
  };
}

export class Store {
  constructor(dataDir) {
    this.dataDir = dataDir;
    this.path = path.join(dataDir, "state.json");
    this.state = null;
    this.queue = Promise.resolve();
  }

  async load() {
    try {
      const raw = await readFile(this.path, "utf8");
      const parsed = JSON.parse(raw);
      this.state = {
        ...emptyState(),
        ...parsed,
        connections: Array.isArray(parsed.connections) ? parsed.connections : [],
        backups: Array.isArray(parsed.backups) ? parsed.backups : [],
        preferences: {
          selection: {},
          defaultModel: null,
          agents: {},
          limits: { maxOutput: 0, contextMode: "input", contextIncludesOutput: true },
          ...(parsed.preferences || {}),
        },
        settings: { ...emptyState().settings, ...(parsed.settings || {}) },
      };
    } catch (error) {
      if (error.code !== "ENOENT") {
        throw new Error(`无法读取状态文件 ${this.path}: ${error.message}`);
      }
      this.state = emptyState();
    }
    return this;
  }

  get() {
    if (!this.state) throw new Error("State not loaded");
    return this.state;
  }

  connection(id) {
    return this.get().connections.find((c) => c.id === id) || null;
  }

  /** Serialize mutations so concurrent HTTP requests cannot interleave writes. */
  mutate(fn) {
    const run = async () => {
      const result = await fn(this.get());
      await this.save();
      return result;
    };
    const next = this.queue.then(run, run);
    this.queue = next.catch(() => {});
    return next;
  }

  async save() {
    const data = JSON.stringify(this.get(), null, 2);
    await writeFileAtomic(this.path, `${data}\n`, { mode: 0o600 });
  }
}
