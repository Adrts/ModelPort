"""Local data fixture used for visual checks during development.

Seeds a temporary ModelPort data directory with a mock provider and prints
the paths; the desktop UI can be pointed at the same AMC_HOME/AMC_DATA_DIR.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

try:
    from .mock_provider import start_mock_provider
except ImportError:  # run as a script
    from mock_provider import start_mock_provider

from server.app import create_core


def main():
    base = ROOT / ".tmp" / "ui-fixture"
    home = base / "home"
    data_dir = base / "data"
    if base.exists():
        shutil.rmtree(base)
    home.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    for key in list(os.environ):
        if key.startswith(("PI_", "OMP_", "DSH_", "ZCODE_", "MIMOCODE_", "XDG_", "AMC_")):
            os.environ.pop(key)
    os.environ["AMC_HOME"] = str(home)
    os.environ["AMC_DATA_DIR"] = str(data_dir)
    os.environ["DSH_PROFILE_DIR"] = str(home / ".dsh" / "profiles" / "desktop")
    # ZCode 桌面端会向子进程注入该变量；夹具必须指向临时 home，避免读到真实配置。
    os.environ["ZCODE_PERSONAL_PROVIDER_CONFIG_FILE"] = str(home / ".zcode" / "v2" / "provider_config.json")
    # OMP 沿用 Pi 的环境变量名；显式固定到临时 home，避免读到宿主机真实配置。
    os.environ["PI_CONFIG_DIR"] = ".omp"

    mock = start_mock_provider()
    try:
        core = create_core()
        created = core["dispatch"](
            "POST",
            "/api/connections",
            {
                "label": "Mock Provider",
                "protocol": "openai-chat",
                "baseUrl": f"{mock.url}/v1",
                "apiKey": "test-key",
            },
        )
        connection = created["payload"]["connection"]
        discovered = core["dispatch"]("POST", f"/api/connections/{connection['id']}/discover", {})
        print(
            json.dumps(
                {
                    "home": str(home),
                    "dataDir": str(data_dir),
                    "mockUrl": mock.url,
                    "models": discovered["payload"]["count"],
                },
                ensure_ascii=False,
            )
        )
    finally:
        mock.close()


if __name__ == "__main__":
    main()
