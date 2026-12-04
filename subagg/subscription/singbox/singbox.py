from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import AdapterError, build_singbox_config, is_ipv6_proxy, mihomo_to_singbox_outbound
from ..models import RenderResult, SkippedNode

TEMPLATE_PATH = Path(__file__).with_name("singbox.json")


def build_singbox_subscription(proxies: list[dict[str, Any]], *, template_path: Path | None = None) -> str:
    return render_singbox_subscription(proxies, template_path=template_path).output


def render_singbox_subscription(
    proxies: list[dict[str, Any]],
    *,
    template_path: Path | None = None,
) -> RenderResult:
    source_path = template_path or TEMPLATE_PATH
    template = json.loads(source_path.read_text(encoding="utf-8"))
    if not isinstance(template, dict):
        raise ValueError("sing-box 模板必须是 JSON 对象")

    seen_tags: dict[str, int] = {}
    node_outbounds: list[dict[str, Any]] = []
    node_tags: list[str] = []
    skipped: list[SkippedNode] = []

    for proxy in proxies:
        name = str(proxy.get("name", "Unnamed"))
        proxy_type = str(proxy.get("type", "unknown"))
        if is_ipv6_proxy(proxy):
            skipped.append(SkippedNode("sing-box", proxy_type, "IPv4-only 模板跳过 IPv6 节点", name))
            continue
        tag = _make_unique_tag(name, seen_tags)
        try:
            outbound = mihomo_to_singbox_outbound(proxy, tag)
        except (AdapterError, KeyError, TypeError, ValueError) as exc:
            skipped.append(SkippedNode("sing-box", proxy_type, _conversion_reason(exc), name))
            continue
        node_outbounds.append(outbound)
        node_tags.append(tag)

    selector_members = node_tags or ["direct"]
    outbounds = template.get("outbounds")
    if not isinstance(outbounds, list):
        raise ValueError("sing-box 模板 outbounds 必须是列表")
    selector = next(
        (
            item
            for item in outbounds
            if isinstance(item, dict) and item.get("type") == "selector" and item.get("tag") == "proxy"
        ),
        None,
    )
    if selector is None:
        raise ValueError("sing-box 模板缺少 proxy selector")

    selector["outbounds"] = selector_members
    selector["default"] = selector_members[0]
    insert_at = outbounds.index(selector) + 1
    template["outbounds"] = [*outbounds[:insert_at], *node_outbounds, *outbounds[insert_at:]]
    return RenderResult(json.dumps(template, indent=2, ensure_ascii=False), skipped)


def _conversion_reason(exc: Exception) -> str:
    if isinstance(exc, AdapterError):
        return str(exc)
    if isinstance(exc, KeyError):
        return f"缺少必需字段: {exc.args[0]}"
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


def _make_unique_tag(name: str, seen_tags: dict[str, int]) -> str:
    if name not in seen_tags:
        seen_tags[name] = 0
        return name
    seen_tags[name] += 1
    return f"{name}_{seen_tags[name]}"


__all__ = [
    "build_singbox_subscription",
    "render_singbox_subscription",
    "build_singbox_config",
    "mihomo_to_singbox_outbound",
    "AdapterError",
    "TEMPLATE_PATH",
]
