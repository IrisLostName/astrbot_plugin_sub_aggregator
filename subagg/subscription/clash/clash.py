from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from ..models import AdapterError, RenderResult, SkippedNode


TEMPLATE_PATH = Path(__file__).with_name("clash.yaml")
_SHORT_ID_RE = re.compile(r"""(?m)^(\s*short-id:\s*)['"]?([0-9a-fA-F]+)['"]?\s*$""")


def build_clash_subscription(proxies: list[dict[str, Any]], *, template_path: Path | None = None) -> str:
    return render_clash_subscription(proxies, template_path=template_path).output


def render_clash_subscription(
    proxies: list[dict[str, Any]],
    *,
    template_path: Path | None = None,
) -> RenderResult:
    """Read the local YAML template and inject the cleaned proxy list."""
    source_path = template_path or TEMPLATE_PATH
    template = yaml.safe_load(source_path.read_text(encoding="utf-8")) or {}
    if not isinstance(template, dict):
        raise ValueError("Clash 模板必须是 YAML 对象")

    supported: list[dict[str, Any]] = []
    skipped: list[SkippedNode] = []
    for proxy in proxies:
        try:
            _validate_clash_proxy(proxy)
        except AdapterError as exc:
            skipped.append(SkippedNode("clash", exc.protocol, exc.reason, str(proxy.get("name", ""))))
            continue
        supported.append(deepcopy(proxy))

    names = [str(proxy.get("name")) for proxy in supported if proxy.get("name")]
    template["proxies"] = supported
    groups = template.setdefault("proxy-groups", [{"name": "PROXY", "type": "select", "proxies": []}])
    if not isinstance(groups, list) or not groups:
        groups = [{"name": "PROXY", "type": "select", "proxies": []}]
        template["proxy-groups"] = groups
    for group in groups:
        if isinstance(group, dict) and group.get("name") == "PROXY":
            group["proxies"] = names or ["DIRECT"]

    validate_config_references(template)
    dumped = yaml.safe_dump(template, allow_unicode=True, sort_keys=False)
    quoted = _SHORT_ID_RE.sub(r'\1"\2"', dumped)
    return RenderResult(quoted, skipped)


def validate_config_references(config: dict[str, Any]) -> None:
    proxy_names = {str(proxy.get("name")) for proxy in config.get("proxies", []) if proxy.get("name")}
    group_names = {str(group.get("name")) for group in config.get("proxy-groups", []) if group.get("name")}
    known = proxy_names | group_names | {"DIRECT", "REJECT", "PASS"}
    for group in config.get("proxy-groups", []):
        for member in group.get("proxies", []):
            if member not in known:
                raise ValueError(f"代理组引用不存在: {member}")
    providers = set(config.get("rule-providers", {}))
    for rule in config.get("rules", []):
        if isinstance(rule, str) and rule.startswith("RULE-SET,"):
            provider = rule.split(",", 2)[1]
            if provider not in providers:
                raise ValueError(f"规则引用不存在的 provider: {provider}")


def _validate_clash_proxy(proxy: dict[str, Any]) -> None:
    proxy_type = str(proxy.get("type", "")).lower()
    if proxy_type not in {
        "ss", "ssr", "trojan", "vmess", "vless", "hysteria", "hysteria2",
        "tuic", "anytls", "http", "socks", "socks5", "wireguard", "snell",
    }:
        raise AdapterError(proxy_type or "unknown", "Clash/Mihomo 不支持此协议")


__all__ = [
    "build_clash_subscription",
    "render_clash_subscription",
    "validate_config_references",
    "TEMPLATE_PATH",
]
