"""Config path resolution and path safety checks."""
from __future__ import annotations

import os
import re
import sys

_OMP_PROFILE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_OMP_RESERVED_PROFILE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\..*)?$", re.IGNORECASE)


def platform_name() -> str:
    if sys.platform.startswith("win"):
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def _trim_env(env, name):
    value = env.get(name)
    if isinstance(value, str):
        return value.strip()
    return ""


def resolve_home(env=None) -> str:
    env = os.environ if env is None else env
    override = _trim_env(env, "AMC_HOME")
    if override:
        return os.path.abspath(override)
    return os.path.expanduser("~")


def resolve_data_dir(home, env=None) -> str:
    env = os.environ if env is None else env
    override = _trim_env(env, "AMC_DATA_DIR")
    if override:
        return os.path.abspath(override)
    return os.path.join(home, ".modelport")


def _normalize_omp_profile(raw):
    if not isinstance(raw, str):
        return None
    name = raw.strip()
    if not name or name == "default":
        return None
    if name in (".", "..") or name.endswith("."):
        return None
    if not _OMP_PROFILE_NAME.match(name) or _OMP_RESERVED_PROFILE.match(name):
        return None
    return name


def config_paths(home, env=None) -> dict:
    env = os.environ if env is None else env
    xdg_config = _trim_env(env, "XDG_CONFIG_HOME") or os.path.join(home, ".config")
    opencode_dir = os.path.join(xdg_config, "opencode")
    mimmocode_home = _trim_env(env, "MIMOCODE_HOME")
    mimo_dir = (
        os.path.join(os.path.abspath(mimmocode_home), "config")
        if mimmocode_home
        else os.path.join(xdg_config, "mimocode")
    )
    pi_agent_dir = _trim_env(env, "PI_CODING_AGENT_DIR") or os.path.join(home, ".pi", "agent")
    omp_root = os.path.join(home, _trim_env(env, "PI_CONFIG_DIR") or ".omp")
    omp_profile_raw = env.get("OMP_PROFILE") if "OMP_PROFILE" in env else env.get("PI_PROFILE")
    omp_profile = _normalize_omp_profile(omp_profile_raw)
    if omp_profile:
        omp_agent_dir = os.path.join(omp_root, "profiles", omp_profile, "agent")
    elif _trim_env(env, "PI_CODING_AGENT_DIR"):
        omp_agent_dir = os.path.abspath(_trim_env(env, "PI_CODING_AGENT_DIR"))
    else:
        omp_agent_dir = os.path.join(omp_root, "agent")
    dsh_home = _trim_env(env, "DSH_HOME") or os.path.join(home, ".dsh")
    dsh_profiles = os.path.join(dsh_home, "profiles")
    dsh_profile = _trim_env(env, "DSH_PROFILE") or "desktop"
    dsh_profile_dir = _trim_env(env, "DSH_PROFILE_DIR") or os.path.join(dsh_profiles, dsh_profile)
    zcode_override = _trim_env(env, "ZCODE_PERSONAL_PROVIDER_CONFIG_FILE")
    zcode_config = (
        os.path.abspath(zcode_override)
        if zcode_override
        else os.path.join(home, ".zcode", "v2", "provider_config.json")
    )
    win_app_data = _trim_env(env, "APPDATA")
    platform = platform_name()
    if platform == "win32":
        appdata_base = win_app_data if (win_app_data and is_path_inside(win_app_data, home)) else os.path.join(home, "AppData", "Roaming")
        vscode_user_dir = os.path.join(appdata_base, "Code", "User")
    elif platform == "darwin":
        vscode_user_dir = os.path.join(home, "Library", "Application Support", "Code", "User")
    else:
        vscode_user_dir = os.path.join(xdg_config, "Code", "User")
    return {
        "opencode": {
            "dir": opencode_dir,
            "json": os.path.join(opencode_dir, "opencode.json"),
            "jsonc": os.path.join(opencode_dir, "opencode.jsonc"),
        },
        "mimo": {
            "dir": mimo_dir,
            "config": os.path.join(mimo_dir, "config.json"),
            "json": os.path.join(mimo_dir, "mimocode.json"),
            "jsonc": os.path.join(mimo_dir, "mimocode.jsonc"),
        },
        "pi": {
            "dir": pi_agent_dir,
            "models": os.path.join(pi_agent_dir, "models.json"),
            "settings": os.path.join(pi_agent_dir, "settings.json"),
            "auth": os.path.join(pi_agent_dir, "auth.json"),
        },
        "omp": {
            "dir": omp_agent_dir,
            "models": os.path.join(omp_agent_dir, "models.yml"),
            "modelsYaml": os.path.join(omp_agent_dir, "models.yaml"),
        },
        "zcode": {
            "config": zcode_config,
            "credentials": os.path.join(os.path.dirname(zcode_config), "credentials.json"),
        },
        "dsh": {
            "dir": dsh_profile_dir,
            "patch": os.path.join(dsh_profile_dir, "cordis.patch.yml"),
            "profiles": dsh_profiles,
        },
        "vscode": {
            "dir": vscode_user_dir,
            "config": os.path.join(vscode_user_dir, "chatLanguageModels.json"),
        },
    }


def is_path_inside(child, parent) -> bool:
    if not child or not parent:
        return False
    a = os.path.realpath(child)
    b = os.path.realpath(parent)
    try:
        rel = os.path.relpath(a, b)
    except ValueError:
        return False
    if rel == ".":
        return True
    if rel.startswith("..") or os.path.isabs(rel):
        return False
    if platform_name() == "win32":
        return not rel.lower().startswith("..")
    return True


def validate_config_path(candidate, home, allowed_basenames_list):
    if not candidate:
        return None
    resolved = os.path.abspath(candidate)
    basename = os.path.basename(resolved).lower()
    if basename not in allowed_basenames_list:
        raise ValueError(f"配置文件名必须是 {' / '.join(allowed_basenames_list)}")
    if not is_path_inside(resolved, home):
        raise ValueError(f"配置路径必须位于 {home} 内")
    probe = os.path.dirname(resolved)
    drive, _ = os.path.splitdrive(probe)
    root = drive + os.sep
    if probe == root:
        return resolved
    while probe != root:
        try:
            real = os.path.realpath(probe, strict=True)
            home_real = os.path.realpath(home, strict=True)
            if not is_path_inside(real, home_real):
                raise ValueError(f"配置路径解析后必须位于 {home} 内")
            return resolved
        except FileNotFoundError:
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
    return resolved
