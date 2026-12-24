"""Target adapters registry."""
from __future__ import annotations

from typing import Any

from .dsh import dsh_adapter
from .mimo import mimo_adapter
from .omp import omp_adapter
from .opencode import opencode_adapter
from .pi import pi_adapter
from .vscode import vscode_adapter
from .zcode import zcode_adapter

adapters: list[dict[str, Any]] = [opencode_adapter, mimo_adapter, pi_adapter, omp_adapter, zcode_adapter, dsh_adapter, vscode_adapter]


def get_adapter(adapter_id):
    return next((adapter for adapter in adapters if adapter["id"] == adapter_id), None)
