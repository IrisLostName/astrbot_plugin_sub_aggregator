from __future__ import annotations

from typing import Any

from .clash.clash import build_clash_subscription, validate_config_references


def build_mihomo_yaml(proxies: list[dict[str, Any]]) -> str:
    """Keep the legacy entry point on the same template-only rendering path."""
    return build_clash_subscription(proxies)


__all__ = ["build_mihomo_yaml", "validate_config_references"]
