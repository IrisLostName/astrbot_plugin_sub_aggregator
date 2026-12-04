from __future__ import annotations

import ipaddress
import re
from typing import Any


class AdapterError(Exception):
    pass


_BANDWIDTH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*$")
_NUMERIC_DURATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")


def _format_duration(value: Any, *, default_unit: str = "s") -> str:
    text = str(value).strip()
    if _NUMERIC_DURATION_RE.match(text):
        return f"{text}{default_unit}"
    return text


def _parse_mbps(value: Any) -> int:
    if isinstance(value, (int, float)):
        mbps = int(round(value))
        if mbps <= 0:
            raise ValueError("bandwidth must be positive")
        return mbps
    text = str(value).strip()
    match = _BANDWIDTH_RE.match(text)
    if not match:
        raise ValueError(f"invalid bandwidth: {value!r}")
    amount = float(match.group(1))
    unit = match.group(2).lower()
    if unit in {"", "m", "mbps", "mb"}:
        mbps = int(round(amount))
    elif unit in {"g", "gbps", "gb"}:
        mbps = int(round(amount * 1000))
    elif unit in {"k", "kbps", "kb"}:
        mbps = max(1, int(round(amount / 1000)))
    else:
        raise ValueError(f"unsupported bandwidth unit: {unit!r}")
    if mbps <= 0:
        raise ValueError("bandwidth must be positive")
    return mbps


def _convert_server_ports(ports_value: Any) -> list[str]:
    if isinstance(ports_value, list):
        items = [str(item).strip() for item in ports_value if str(item).strip()]
    else:
        items = [part.strip() for part in str(ports_value).split(",") if part.strip()]
    converted: list[str] = []
    for item in items:
        if ":" in item:
            converted.append(item)
        elif "-" in item:
            start, end = item.split("-", 1)
            converted.append(f"{start.strip()}:{end.strip()}")
        else:
            converted.append(f"{item}:{item}")
    return converted


def _format_plugin_opts(opts: Any) -> str:
    if isinstance(opts, str):
        return opts
    if not isinstance(opts, dict):
        return str(opts)
    parts: list[str] = []
    for key, value in opts.items():
        if value is None or value is False:
            continue
        if value is True:
            parts.append(str(key))
        else:
            parts.append(f"{key}={value}")
    return ";".join(parts)


def _convert_tls(proxy: dict[str, Any], *, required: bool = False) -> dict[str, Any] | None:
    if not (required or proxy.get("tls") or proxy.get("servername") or proxy.get("sni") or proxy.get("reality-opts")):
        return None

    tls: dict[str, Any] = {"enabled": True}
    server_name = proxy.get("servername") or proxy.get("sni")
    if server_name:
        tls["server_name"] = str(server_name)

    alpn = proxy.get("alpn")
    if isinstance(alpn, list):
        cleaned_alpn = [str(item) for item in alpn if str(item).strip()]
        if cleaned_alpn:
            tls["alpn"] = cleaned_alpn
    elif isinstance(alpn, str) and alpn.strip():
        tls["alpn"] = [alpn.strip()]

    if "skip-cert-verify" in proxy:
        tls["insecure"] = bool(proxy["skip-cert-verify"])

    fingerprint = proxy.get("client-fingerprint")
    if fingerprint:
        tls["utls"] = {"enabled": True, "fingerprint": str(fingerprint)}

    if "reality-opts" in proxy and isinstance(proxy["reality-opts"], dict):
        reality = proxy["reality-opts"]
        short_id = reality.get("short-id", reality.get("short_id", ""))
        tls["reality"] = {
            "enabled": True,
            "public_key": str(reality["public-key"]),
            "short_id": "" if short_id is None else str(short_id).strip(),
        }
        # sing-box requires uTLS to be enabled whenever Reality is configured.
        if "utls" not in tls:
            tls["utls"] = {"enabled": True, "fingerprint": "chrome"}

    return tls


def _convert_transport(proxy: dict[str, Any]) -> dict[str, Any] | None:
    network = proxy.get("network")
    if network in (None, "", "tcp"):
        return None

    if network == "ws":
        options = proxy.get("ws-opts") or {}
        transport: dict[str, Any] = {
            "type": "ws",
            "path": options.get("path", "/"),
            "headers": options.get("headers", {}),
        }
        if options.get("max-early-data") is not None:
            transport["max_early_data"] = int(options["max-early-data"])
        if options.get("early-data-header-name"):
            transport["early_data_header_name"] = str(options["early-data-header-name"])
        return transport

    if network in ("h2", "http"):
        options = proxy.get("h2-opts") or proxy.get("http-opts") or {}
        host = options.get("host", [])
        return {
            "type": "http",
            "host": [host] if isinstance(host, str) else list(host),
            "path": options.get("path", "/"),
        }

    if network == "grpc":
        return {"type": "grpc", "service_name": (proxy.get("grpc-opts") or {}).get("grpc-service-name", "")}

    if network == "httpupgrade":
        options = proxy.get("httpupgrade-opts") or proxy.get("ws-opts") or {}
        transport = {"type": "httpupgrade", "path": options.get("path", "/")}
        if options.get("host"):
            transport["host"] = str(options["host"])
        if isinstance(options.get("headers"), dict) and options["headers"]:
            transport["headers"] = dict(options["headers"])
        return transport

    raise AdapterError(f"Unsupported transport: {network}")


def _with_tls_and_transport(
    outbound: dict[str, Any],
    proxy: dict[str, Any],
    *,
    required_tls: bool = False,
) -> dict[str, Any]:
    tls = _convert_tls(proxy, required=required_tls)
    if tls:
        outbound["tls"] = tls

    transport = _convert_transport(proxy)
    if transport:
        outbound["transport"] = transport
    return outbound


def _convert_vless(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "vless",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "uuid": proxy["uuid"],
    }
    if proxy.get("flow"):
        outbound["flow"] = str(proxy["flow"])
    if proxy.get("encryption") and str(proxy["encryption"]).lower() != "none":
        outbound["encryption"] = str(proxy["encryption"])

    packet_encoding = proxy.get("packet-encoding", proxy.get("packet_encoding"))
    if proxy.get("udp") is False:
        outbound["network"] = "tcp"
    elif packet_encoding:
        outbound["packet_encoding"] = str(packet_encoding)
    else:
        # Default to xudp so UDP/P2P traffic preserves cone-friendly multiplexing
        # even when upstream Clash YAML omits packet-encoding.
        outbound["packet_encoding"] = "xudp"

    return _with_tls_and_transport(outbound, proxy)


def _convert_vmess(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "vmess",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "uuid": proxy["uuid"],
        "security": proxy.get("cipher", "auto"),
    }
    if "alterId" in proxy:
        outbound["alter_id"] = int(proxy["alterId"])
    if proxy.get("udp") is False:
        outbound["network"] = "tcp"
    return _with_tls_and_transport(outbound, proxy)


def _convert_shadowsocks(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "shadowsocks",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "method": proxy["cipher"],
        "password": proxy["password"],
    }
    if proxy.get("plugin"):
        outbound["plugin"] = str(proxy["plugin"])
    if proxy.get("plugin-opts") is not None:
        formatted_opts = _format_plugin_opts(proxy["plugin-opts"])
        if formatted_opts:
            outbound["plugin_opts"] = formatted_opts
    uot = proxy.get("udp-over-tcp", proxy.get("udp_over_tcp"))
    if uot is not None:
        outbound["udp_over_tcp"] = uot
    if proxy.get("udp") is False:
        outbound["network"] = "tcp"
    return outbound


def _convert_trojan(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "trojan",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "password": proxy["password"],
    }
    if proxy.get("udp") is False:
        outbound["network"] = "tcp"
    return _with_tls_and_transport(outbound, proxy, required_tls=True)


def _convert_hysteria2(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "hysteria2",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "password": proxy["password"],
    }
    if proxy.get("ports"):
        server_ports = _convert_server_ports(proxy["ports"])
        if server_ports:
            outbound["server_ports"] = server_ports
    if proxy.get("hop-interval") is not None:
        outbound["hop_interval"] = _format_duration(proxy["hop-interval"], default_unit="s")
    if proxy.get("up"):
        outbound["up_mbps"] = _parse_mbps(proxy["up"])
    if proxy.get("down"):
        outbound["down_mbps"] = _parse_mbps(proxy["down"])
    if proxy.get("obfs"):
        outbound["obfs"] = {"type": str(proxy["obfs"])}
        if proxy.get("obfs-password"):
            outbound["obfs"]["password"] = str(proxy["obfs-password"])
    outbound["tls"] = _convert_tls(proxy, required=True)
    return outbound


def _convert_hysteria(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "hysteria",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "auth": proxy["auth-str"],
    }
    if proxy.get("up"):
        outbound["up_mbps"] = _parse_mbps(proxy["up"])
    if proxy.get("down"):
        outbound["down_mbps"] = _parse_mbps(proxy["down"])
    if proxy.get("obfs"):
        outbound["obfs"] = str(proxy["obfs"])
    outbound["tls"] = _convert_tls(proxy, required=True)
    return outbound


def _convert_anytls(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "anytls",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "password": proxy["password"],
    }
    for mh_key, sb_key in (
        ("idle-session-check-interval", "idle_session_check_interval"),
        ("idle-session-timeout", "idle_session_timeout"),
    ):
        if proxy.get(mh_key) is not None:
            outbound[sb_key] = _format_duration(proxy[mh_key], default_unit="s")
    if proxy.get("min-idle-session") is not None:
        outbound["min_idle_session"] = int(proxy["min-idle-session"])
    outbound["tls"] = _convert_tls(proxy, required=True)
    return outbound


def _convert_tuic(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "tuic",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "uuid": proxy.get("uuid", "00000000-0000-0000-0000-000000000000"),
        "password": proxy.get("password", proxy.get("token", "")),
    }
    for source, target in (
        ("congestion-controller", "congestion_control"),
        ("udp-relay-mode", "udp_relay_mode"),
    ):
        if proxy.get(source) is not None:
            outbound[target] = proxy[source]
    if proxy.get("heartbeat-interval") is not None:
        outbound["heartbeat"] = _format_duration(proxy["heartbeat-interval"], default_unit="ms")
    outbound["tls"] = _convert_tls(proxy, required=True)
    return outbound


def _convert_wireguard(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "wireguard",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
        "private_key": proxy["private-key"],
        "peer_public_key": proxy["public-key"],
    }
    address = proxy.get("ip") or proxy.get("address")
    if address:
        outbound["local_address"] = address if isinstance(address, list) else [address]
    if proxy.get("dns"):
        outbound["dns"] = proxy["dns"] if isinstance(proxy["dns"], list) else [proxy["dns"]]
    return outbound


def _convert_http(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "http",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
    }
    if "username" in proxy:
        outbound["username"] = proxy["username"]
    if "password" in proxy:
        outbound["password"] = proxy["password"]
    tls = _convert_tls(proxy)
    if tls:
        outbound["tls"] = tls
    return outbound


def _convert_socks(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    outbound: dict[str, Any] = {
        "type": "socks",
        "tag": tag,
        "server": proxy["server"],
        "server_port": int(proxy["port"]),
    }
    if "username" in proxy:
        outbound["username"] = proxy["username"]
    if "password" in proxy:
        outbound["password"] = proxy["password"]
    return outbound


def mihomo_to_singbox_outbound(proxy: dict[str, Any], tag: str) -> dict[str, Any]:
    proxy_type = str(proxy.get("type", "")).lower()
    if proxy_type == "vless":
        return _convert_vless(proxy, tag)
    if proxy_type == "vmess":
        return _convert_vmess(proxy, tag)
    if proxy_type == "ss":
        return _convert_shadowsocks(proxy, tag)
    if proxy_type == "trojan":
        return _convert_trojan(proxy, tag)
    if proxy_type == "hysteria2":
        return _convert_hysteria2(proxy, tag)
    if proxy_type == "hysteria":
        return _convert_hysteria(proxy, tag)
    if proxy_type == "anytls":
        return _convert_anytls(proxy, tag)
    if proxy_type == "tuic":
        return _convert_tuic(proxy, tag)
    if proxy_type == "wireguard":
        return _convert_wireguard(proxy, tag)
    if proxy_type == "http":
        return _convert_http(proxy, tag)
    if proxy_type in {"socks", "socks5"}:
        return _convert_socks(proxy, tag)
    raise AdapterError(f"Unsupported proxy type: {proxy_type}")


def is_ipv6_proxy(proxy: dict[str, Any]) -> bool:
    if "ipv6" in str(proxy.get("name", "")).lower():
        return True
    server = str(proxy.get("server", "")).strip()
    if not server:
        return False
    try:
        return ipaddress.ip_address(server).version == 6
    except ValueError:
        return False


def build_singbox_config(proxies: list[dict[str, Any]]) -> str:
    from .singbox import render_singbox_subscription

    return render_singbox_subscription(proxies).output
