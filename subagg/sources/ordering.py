from __future__ import annotations

from typing import Any, Iterable


def _priority(source: dict[str, Any]) -> int:
    value = source.get("priority", 100)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        name = str(source.get("name") or "source")
        raise ValueError(f"来源 {name} 的 priority 必须是整数") from exc


def sort_sources(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(sources, key=_priority)
