from __future__ import annotations

import hashlib
from copy import deepcopy
from typing import Any


def tag_source_name(name: str, source: str) -> str:
    name = (name or "").strip()
    source = source.strip()
    if not source or f"[{source}]" in name:
        return name
    return f"[{source}]{name}"


def normalize_proxy(proxy: dict[str, Any], source: str, index: int) -> dict[str, Any]:
    result = deepcopy(proxy)
    result["name"] = tag_source_name(str(result.get("name") or f"{source}#{index}"), source)

    reality = result.get("reality-opts")
    if isinstance(reality, dict):
        if "short_id" in reality and "short-id" not in reality:
            reality["short-id"] = reality.pop("short_id")
        if "short-id" in reality and reality["short-id"] is not None:
            reality["short-id"] = str(reality["short-id"]).strip()

    if "packet_encoding" in result and "packet-encoding" not in result:
        result["packet-encoding"] = result.pop("packet_encoding")
    if "udp_over_tcp" in result and "udp-over-tcp" not in result:
        result["udp-over-tcp"] = result.pop("udp_over_tcp")

    proxy_type = str(result.get("type") or "").strip().lower()
    if proxy_type == "vless":
        # Some upstream Clash YAML generators inject VMess-only fields into VLESS proxies.
        result.pop("alterId", None)
        result.pop("cipher", None)
        if result.get("udp", True) is not False:
            result.setdefault("udp", True)
            if not result.get("packet-encoding"):
                result["packet-encoding"] = "xudp"

    return result


def fingerprint_proxy(proxy: dict[str, Any]) -> str:
    stable = {key: value for key, value in proxy.items() if key != "name"}
    encoded = repr(_sorted(stable)).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sorted(value: Any) -> Any:
    if isinstance(value, dict):
        return tuple((key, _sorted(item)) for key, item in sorted(value.items()))
    if isinstance(value, list):
        return tuple(_sorted(item) for item in value)
    return value
