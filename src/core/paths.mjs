import os from "node:os";
import path from "node:path";
import { realpath } from "node:fs/promises";

export function resolveHome(env = process.env) {
  if (env.AMC_HOME && env.AMC_HOME.trim()) return path.resolve(env.AMC_HOME.trim());
  return os.homedir();
}

export function resolveDataDir(home, env = process.env) {
  if (env.AMC_DATA_DIR && env.AMC_DATA_DIR.trim()) return path.resolve(env.AMC_DATA_DIR.trim());
  return path.join(home, ".modelport");
}

const OMP_PROFILE_NAME = /^[a-z0-9][a-z0-9._-]{0,63}$/;
const OMP_RESERVED_PROFILE = /^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\..*)?$/i;

/** 与 OMP 一致地宽松解析命名 profile；空值、default 或非法值回退到默认 profile。 */
function normalizeOmpProfile(raw) {
  if (typeof raw !== "string") return null;
  const name = raw.trim();
  if (!name || name === "default") return null;
  if (name === "." || name === ".." || name.endsWith(".")) return null;
  if (!OMP_PROFILE_NAME.test(name) || OMP_RESERVED_PROFILE.test(name)) return null;
  return name;
}

export function configPaths(home, env = process.env) {
  const xdgConfig = env.XDG_CONFIG_HOME?.trim() || path.join(home, ".config");
  const opencodeDir = path.join(xdgConfig, "opencode");
  const mimoDir = env.MIMOCODE_HOME?.trim()
    ? path.join(path.resolve(env.MIMOCODE_HOME.trim()), "config")
    : path.join(xdgConfig, "mimocode");
  const piAgentDir = env.PI_CODING_AGENT_DIR?.trim() || path.join(home, ".pi", "agent");
  // Oh My Pi（OMP）沿用 Pi 的目录环境变量：PI_CONFIG_DIR 改配置根名（默认 .omp），
  // OMP_PROFILE / PI_PROFILE 选择命名 profile，PI_CODING_AGENT_DIR 覆盖默认 profile 的 agent 目录。
  const ompRoot = path.join(home, env.PI_CONFIG_DIR?.trim() || ".omp");
  const ompProfileRaw = env.OMP_PROFILE !== undefined ? env.OMP_PROFILE : env.PI_PROFILE;
  const ompProfile = normalizeOmpProfile(ompProfileRaw);
  const ompAgentDir = ompProfile
    ? path.join(ompRoot, "profiles", ompProfile, "agent")
    : env.PI_CODING_AGENT_DIR?.trim()
      ? path.resolve(env.PI_CODING_AGENT_DIR.trim())
      : path.join(ompRoot, "agent");
  const dshProfiles = path.join(env.DSH_HOME?.trim() || path.join(home, ".dsh"), "profiles");
  const dshProfile = env.DSH_PROFILE?.trim() || "desktop";
  const dshProfileDir = env.DSH_PROFILE_DIR?.trim() || path.join(dshProfiles, dshProfile);
  // ZCode 的自定义提供商写在“个人配置”里：与凭据库同目录的 provider_config.json，
  // 默认 ~/.zcode/v2/。ZCode 自身也认 ZCODE_PERSONAL_PROVIDER_CONFIG_FILE 覆盖。
  const zcodeConfig = env.ZCODE_PERSONAL_PROVIDER_CONFIG_FILE?.trim()
    ? path.resolve(env.ZCODE_PERSONAL_PROVIDER_CONFIG_FILE.trim())
    : path.join(home, ".zcode", "v2", "provider_config.json");
  return {
    opencode: {
      dir: opencodeDir,
      json: path.join(opencodeDir, "opencode.json"),
      jsonc: path.join(opencodeDir, "opencode.jsonc"),
    },
    mimo: {
      dir: mimoDir,
      // 全局目录按 config.json → mimocode.json → mimocode.jsonc 合并，后者覆盖前者。
      config: path.join(mimoDir, "config.json"),
      json: path.join(mimoDir, "mimocode.json"),
      jsonc: path.join(mimoDir, "mimocode.jsonc"),
    },
    pi: {
      dir: piAgentDir,
      models: path.join(piAgentDir, "models.json"),
      settings: path.join(piAgentDir, "settings.json"),
      auth: path.join(piAgentDir, "auth.json"),
    },
    omp: {
      dir: ompAgentDir,
      models: path.join(ompAgentDir, "models.yml"),
      modelsYaml: path.join(ompAgentDir, "models.yaml"),
    },
    zcode: {
      config: zcodeConfig,
      // ZCode 初始化时创建的凭据库；桌面版不把 zcode 放进 PATH，靠它判断是否装过。
      credentials: path.join(path.dirname(zcodeConfig), "credentials.json"),
    },
    dsh: {
      dir: dshProfileDir,
      patch: path.join(dshProfileDir, "cordis.patch.yml"),
      profiles: dshProfiles,
    },
  };
}

export function isPathInside(child, parent) {
  const a = path.resolve(child);
  const b = path.resolve(parent);
  const rel = path.relative(b, a);
  if (rel === "") return true;
  if (rel.startsWith("..") || path.isAbsolute(rel)) return false;
  if (process.platform === "win32") {
    const lower = rel.toLowerCase();
    return !lower.startsWith("..");
  }
  return true;
}

/**
 * Validate a user supplied config path. The path must stay inside `home` and
 * keep one of the allowed basenames (so the app can never be used as an
 * arbitrary file writer by a stray request).
 */
export async function validateConfigPath(candidate, home, allowedBasenames) {
  if (!candidate) return null;
  const resolved = path.resolve(candidate);
  const basename = path.basename(resolved).toLowerCase();
  if (!allowedBasenames.includes(basename)) {
    throw new Error(`配置文件名必须是 ${allowedBasenames.join(" / ")}`);
  }
  if (!isPathInside(resolved, home)) {
    throw new Error(`配置路径必须位于 ${home} 内`);
  }
  let probe = path.dirname(resolved);
  const root = path.parse(probe).root;
  while (probe !== root) {
    try {
      const real = await realpath(probe);
      if (!isPathInside(real, await realpath(home))) {
        throw new Error(`配置路径解析后必须位于 ${home} 内`);
      }
      return resolved;
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
      probe = path.dirname(probe);
    }
  }
  return resolved;
}
