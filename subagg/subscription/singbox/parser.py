from __future__ import annotations

from typing import Any

from ..models import AdapterError


STRUCTURAL_OUTBOUND_TYPES = frozenset({"selector", "urltest", "direct", "block", "reject", "dns"})


def singbox_outbound_to_mihomo(outbound: dict[str, Any], default_name: str) -> dict[str, Any] | None:
    """Convert a sing-box outbound object into the canonical Mihomo proxy dict.

    Returns ``None`` for structural/non-proxy outbounds (selector, direct, etc.).
    """
    ob_type = str(outbound.get("type") or "").strip().lower()
    if ob_type in STRUCTURAL_OUTBOUND_TYPES:
        return None
    if not ob_type:
        raise AdapterError("singbox_json", "outbound 缺少 type")

    name = str(outbound.get("tag") or default_name).strip() or default_name
    server = outbound.get("server")
    port = outbound.get("server_port")
    if not server or not port:
        raise AdapterError(ob_type, "outbound 缺少 server/server_port")

    proxy: dict[str, Any] = {
        "name": name,
        "server": str(server),
        "port": int(port),
        "udp": str(outbound.get("network") or "").lower() != "tcp",
    }

    if ob_type == "vless":
        proxy["type"] = "vless"
        proxy["uuid"] = _require_str(outbound, "uuid", "vless")
        if outbound.get("flow"):
            proxy["flow"] = str(outbound["flow"])
        if outbound.get("packet_encoding"):
            proxy["packet-encoding"] = str(outbound["packet_encoding"])
        if outbound.get("encryption") and str(outbound["encryption"]).lower() != "none":
            proxy["encryption"] = str(outbound["encryption"])
        _apply_tls_from_singbox(proxy, outbound)
        _apply_transport_from_singbox(proxy, outbound)
        return proxy

    if ob_type == "vmess":
        proxy["type"] = "vmess"
        proxy["uuid"] = _require_str(outbound, "uuid", "vmess")
        proxy["cipher"] = str(outbound.get("security") or "auto")
        proxy["alterId"] = int(outbound.get("alter_id", 0))
        _apply_tls_from_singbox(proxy, outbound)
        _apply_transport_from_singbox(proxy, outbound)
        return proxy

    if ob_type == "shadowsocks":
        proxy["type"] = "ss"
        proxy["cipher"] = _require_str(outbound, "method", "shadowsocks")
        proxy["password"] = _require_str(outbound, "password", "shadowsocks")
        if outbound.get("plugin"):
            proxy["plugin"] = str(outbound["plugin"])
        if outbound.get("plugin_opts") is not None:
            proxy["plugin-opts"] = outbound["plugin_opts"]
        if "udp_over_tcp" in outbound:
            proxy["udp-over-tcp"] = outbound["udp_over_tcp"]
        return proxy

    if ob_type == "trojan":
        proxy["type"] = "trojan"
        proxy["password"] = _require_str(outbound, "password", "trojan")
        _apply_tls_from_singbox(proxy, outbound)
        _apply_transport_from_singbox(proxy, outbound)
        return proxy

    if ob_type == "hysteria2":
        proxy["type"] = "hysteria2"
        proxy["password"] = _require_str(outbound, "password", "hysteria2")
        if outbound.get("up_mbps") is not None:
            proxy["up"] = str(outbound["up_mbps"])
        if outbound.get("down_mbps") is not None:
            proxy["down"] = str(outbound["down_mbps"])
        if outbound.get("server_ports"):
            ports = outbound["server_ports"]
            if isinstance(ports, list):
                proxy["ports"] = ",".join(str(p).replace(":", "-") for p in ports)
            else:
                proxy["ports"] = str(ports).replace(":", "-")
        if outbound.get("hop_interval") is not None:
            proxy["hop-interval"] = outbound["hop_interval"]
        obfs = outbound.get("obfs")
        if isinstance(obfs, dict) and obfs.get("type"):
            proxy["obfs"] = str(obfs["type"])
            if obfs.get("password"):
                proxy["obfs-password"] = str(obfs["password"])
        _apply_tls_from_singbox(proxy, outbound, sni_key="sni")
        return proxy

    if ob_type == "hysteria":
        proxy["type"] = "hysteria"
        auth = outbound.get("auth_str") or outbound.get("auth")
        if not auth:
            raise AdapterError("hysteria", "缺少 auth")
        proxy["auth-str"] = str(auth)
        if outbound.get("up_mbps") is not None:
            proxy["up"] = str(outbound["up_mbps"])
        if outbound.get("down_mbps") is not None:
            proxy["down"] = str(outbound["down_mbps"])
        if outbound.get("obfs"):
            proxy["obfs"] = str(outbound["obfs"])
        _apply_tls_from_singbox(proxy, outbound, sni_key="sni")
        return proxy

    if ob_type == "anytls":
        proxy["type"] = "anytls"
        proxy["password"] = _require_str(outbound, "password", "anytls")
        for sb_key, mh_key in (
            ("idle_session_check_interval", "idle-session-check-interval"),
            ("idle_session_timeout", "idle-session-timeout"),
            ("min_idle_session", "min-idle-session"),
        ):
            if outbound.get(sb_key) is not None:
                proxy[mh_key] = outbound[sb_key]
        _apply_tls_from_singbox(proxy, outbound, sni_key="sni")
        return proxy

    if ob_type == "tuic":
        proxy["type"] = "tuic"
        if outbound.get("uuid"):
            proxy["uuid"] = str(outbound["uuid"])
        if outbound.get("password") is not None:
            proxy["password"] = str(outbound["password"])
        for sb_key, mh_key in (
            ("congestion_control", "congestion-controller"),
            ("udp_relay_mode", "udp-relay-mode"),
            ("heartbeat", "heartbeat-interval"),
        ):
            if outbound.get(sb_key) is not None:
                proxy[mh_key] = outbound[sb_key]
        _apply_tls_from_singbox(proxy, outbound, sni_key="sni")
        return proxy

    if ob_type == "wireguard":
        proxy["type"] = "wireguard"
        proxy["private-key"] = _require_str(outbound, "private_key", "wireguard")
        proxy["public-key"] = _require_str(outbound, "peer_public_key", "wireguard")
        if outbound.get("local_address"):
            proxy["ip"] = outbound["local_address"]
        if outbound.get("dns"):
            proxy["dns"] = outbound["dns"]
        return proxy

    if ob_type in {"http", "socks"}:
        proxy["type"] = "socks5" if ob_type == "socks" else "http"
        if outbound.get("username"):
            proxy["username"] = str(outbound["username"])
        if outbound.get("password"):
            proxy["password"] = str(outbound["password"])
        _apply_tls_from_singbox(proxy, outbound, sni_key="sni")
        return proxy

    raise AdapterError(ob_type, f"不支持的 sing-box outbound 类型: {ob_type}")


def _require_str(outbound: dict[str, Any], key: str, proto: str) -> str:
    value = outbound.get(key)
    if value is None or str(value) == "":
        raise AdapterError(proto, f"缺少必需字段: {key}")
    return str(value)


def _apply_tls_from_singbox(proxy: dict[str, Any], outbound: dict[str, Any], *, sni_key: str = "servername") -> None:
    tls = outbound.get("tls")
    if not isinstance(tls, dict) or not tls.get("enabled"):
        return
    proxy["tls"] = True
    if tls.get("server_name"):
        proxy[sni_key] = str(tls["server_name"])
    if tls.get("alpn"):
        alpn = tls["alpn"]
        proxy["alpn"] = list(alpn) if isinstance(alpn, list) else [str(alpn)]
    if "insecure" in tls:
        proxy["skip-cert-verify"] = bool(tls["insecure"])
    utls = tls.get("utls")
    if isinstance(utls, dict) and utls.get("enabled") and utls.get("fingerprint"):
        proxy["client-fingerprint"] = str(utls["fingerprint"])
    reality = tls.get("reality")
    if isinstance(reality, dict) and reality.get("enabled") and reality.get("public_key"):
        opts: dict[str, Any] = {"public-key": str(reality["public_key"])}
        if reality.get("short_id") not in (None, ""):
            opts["short-id"] = str(reality["short_id"])
        proxy["reality-opts"] = opts


def _apply_transport_from_singbox(proxy: dict[str, Any], outbound: dict[str, Any]) -> None:
    transport = outbound.get("transport")
    if not isinstance(transport, dict):
        return
    t_type = str(transport.get("type") or "").strip().lower()
    if not t_type or t_type == "tcp":
        return
    if t_type == "ws":
        proxy["network"] = "ws"
        opts: dict[str, Any] = {"path": str(transport.get("path") or "/")}
        if isinstance(transport.get("headers"), dict) and transport["headers"]:
            opts["headers"] = dict(transport["headers"])
        if transport.get("max_early_data") is not None:
            opts["max-early-data"] = int(transport["max_early_data"])
        if transport.get("early_data_header_name"):
            opts["early-data-header-name"] = str(transport["early_data_header_name"])
        proxy["ws-opts"] = opts
    elif t_type in {"http", "h2"}:
        proxy["network"] = "h2"
        opts = {"path": str(transport.get("path") or "/")}
        if transport.get("host"):
            host = transport["host"]
            opts["host"] = list(host) if isinstance(host, list) else [str(host)]
        proxy["h2-opts"] = opts
    elif t_type == "grpc":
        proxy["network"] = "grpc"
        proxy["grpc-opts"] = {"grpc-service-name": str(transport.get("service_name") or "")}
    elif t_type == "httpupgrade":
        proxy["network"] = "httpupgrade"
        opts = {"path": str(transport.get("path") or "/")}
        if transport.get("host"):
            opts["host"] = str(transport["host"])
        if isinstance(transport.get("headers"), dict) and transport["headers"]:
            opts["headers"] = dict(transport["headers"])
        proxy["httpupgrade-opts"] = opts
    else:
        raise AdapterError(str(outbound.get("type", "singbox")), f"不支持的 sing-box transport: {t_type}")
