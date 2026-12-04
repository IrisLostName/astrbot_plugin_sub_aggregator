"""Reproducing tests for subscription parsing, normalization, and rendering bugs."""

from __future__ import annotations

import ipaddress
import json

import pytest
import yaml

from subagg.subscription.clash.clash import render_clash_subscription
from subagg.subscription.detect import PayloadKind, decode_text
from subagg.subscription.merge import merge_nodes
from subagg.subscription.normalize import normalize_proxy
from subagg.subscription.parser import parse_source
from subagg.subscription.singbox.core import mihomo_to_singbox_outbound
from subagg.subscription.singbox.singbox import TEMPLATE_PATH as SINGBOX_TEMPLATE_PATH
from subagg.subscription.singbox.singbox import render_singbox_subscription


def test_singbox_json_subscription_is_detected_and_parsed_by_content():
    payload = json.dumps(
        {
            "outbounds": [
                {"type": "selector", "tag": "proxy", "outbounds": ["jp-vless", "hk-ss", "jp-anytls"]},
                {"type": "direct", "tag": "direct"},
                {
                    "type": "vless",
                    "tag": "jp-vless",
                    "server": "jp.example.com",
                    "server_port": 443,
                    "uuid": "00000000-0000-0000-0000-000000000000",
                    "flow": "xtls-rprx-vision",
                    "packet_encoding": "xudp",
                    "tls": {
                        "enabled": True,
                        "server_name": "cdn.example.com",
                        "utls": {"enabled": True, "fingerprint": "chrome"},
                        "reality": {"enabled": True, "public_key": "pub-key", "short_id": "0a1b"},
                    },
                },
                {
                    "type": "shadowsocks",
                    "tag": "hk-ss",
                    "server": "hk.example.com",
                    "server_port": 8443,
                    "method": "2022-blake3-aes-128-gcm",
                    "password": "test-password",
                    "udp_over_tcp": True,
                },
                {
                    "type": "anytls",
                    "tag": "jp-anytls",
                    "server": "anytls.example.com",
                    "server_port": 443,
                    "password": "test-password",
                    "tls": {"enabled": True, "server_name": "anytls.example.com"},
                },
            ]
        }
    )

    detected = decode_text(payload)
    assert detected.kind is PayloadKind.SINGBOX_JSON

    result = parse_source(payload, "sd")
    assert result.issues == []
    assert [node.name for node in result.nodes] == ["jp-vless", "hk-ss", "jp-anytls"]
    assert result.nodes[0].proxy["packet-encoding"] == "xudp"
    assert result.nodes[0].proxy["reality-opts"]["short-id"] == "0a1b"
    assert result.nodes[1].proxy["type"] == "ss"
    assert result.nodes[1].proxy["cipher"] == "2022-blake3-aes-128-gcm"
    assert result.nodes[1].proxy["udp-over-tcp"] is True
    assert result.nodes[2].proxy["type"] == "anytls"


def test_vless_from_clash_yaml_defaults_to_xudp_and_strips_vmess_garbage_fields():
    # Matches real upstream Clash YAML where VLESS omits packet-encoding and includes alterId/cipher.
    raw_proxy = {
        "name": "HK Pro",
        "type": "vless",
        "server": "hk.example.com",
        "port": 443,
        "uuid": "00000000-0000-0000-0000-000000000000",
        "alterId": 0,
        "cipher": "auto",
        "udp": True,
        "flow": "xtls-rprx-vision",
        "tls": True,
        "servername": "hk.example.com",
    }

    normalized = normalize_proxy(raw_proxy, "sd", 1)
    assert normalized["packet-encoding"] == "xudp"
    assert "alterId" not in normalized
    assert "cipher" not in normalized

    outbound = mihomo_to_singbox_outbound(raw_proxy, "[sd]HK Pro")
    assert outbound["packet_encoding"] == "xudp"


def test_hysteria2_bandwidth_with_units_and_port_hopping_convert_cleanly():
    proxy = {
        "name": "TW Hy2",
        "type": "hysteria2",
        "server": "tw.example.com",
        "port": 443,
        "ports": "20000-30000,40000",
        "hop-interval": 30,
        "password": "test-password",
        "up": "100 Mbps",
        "down": "1 Gbps",
        "sni": "tw.example.com",
    }

    outbound = mihomo_to_singbox_outbound(proxy, "tw-hy2")
    assert outbound["up_mbps"] == 100
    assert outbound["down_mbps"] == 1000
    assert outbound["server_ports"] == ["20000:30000", "40000:40000"]
    assert outbound["hop_interval"] == "30s"

    anytls_outbound = mihomo_to_singbox_outbound(
        {
            "name": "JP AnyTLS",
            "type": "anytls",
            "server": "jp.example.com",
            "port": 443,
            "password": "test-password",
            "sni": "jp.example.com",
            "idle-session-check-interval": 30,
            "idle-session-timeout": "45s",
            "min-idle-session": 2,
        },
        "jp-anytls",
    )
    assert anytls_outbound["idle_session_check_interval"] == "30s"
    assert anytls_outbound["idle_session_timeout"] == "45s"
    assert anytls_outbound["min_idle_session"] == 2


def test_shadowsocks_plugin_opts_dict_and_udp_over_tcp_convert_for_singbox():
    proxy = {
        "name": "SS Obfs",
        "type": "ss",
        "server": "ss.example.com",
        "port": 8388,
        "cipher": "aes-256-gcm",
        "password": "test-password",
        "plugin": "obfs",
        "plugin-opts": {"mode": "http", "host": "cdn.example.com"},
        "udp-over-tcp": True,
    }

    outbound = mihomo_to_singbox_outbound(proxy, "ss-obfs")
    assert isinstance(outbound["plugin_opts"], str)
    assert "mode=http" in outbound["plugin_opts"]
    assert "host=cdn.example.com" in outbound["plugin_opts"]
    assert outbound["udp_over_tcp"] is True


def test_vless_reality_numeric_short_id_and_missing_fingerprint_are_safe_in_both_outputs():
    proxy = {
        "name": "Reality Node",
        "type": "vless",
        "server": "reality.example.com",
        "port": 443,
        "uuid": "00000000-0000-0000-0000-000000000000",
        "tls": True,
        "servername": "apple.com",
        "reality-opts": {"public-key": "pub-key", "short-id": 12345678},
    }
    current, *_ = merge_nodes([("src", [proxy])])

    clash_result = render_clash_subscription([node.proxy for node in current])
    assert 'short-id: "12345678"' in clash_result.output

    sb_outbound = mihomo_to_singbox_outbound(current[0].proxy, current[0].name)
    assert sb_outbound["tls"]["reality"]["short_id"] == "12345678"
    assert sb_outbound["tls"]["utls"]["enabled"] is True


def test_singbox_renderer_skips_ipv6_only_proxies_in_ipv4_only_template():
    ipv4_proxy = {
        "name": "IPv4 Node",
        "type": "anytls",
        "server": "198.51.100.10",
        "port": 443,
        "password": "test-password",
        "sni": "v4.example.com",
    }
    ipv6_proxy = {
        "name": "IPv6 Node",
        "type": "anytls",
        "server": "2001:db8::1",
        "port": 443,
        "password": "test-password",
        "sni": "v6.example.com",
    }

    rendered = render_singbox_subscription([ipv4_proxy, ipv6_proxy])
    config = json.loads(rendered.output)
    selector = next(o for o in config["outbounds"] if o.get("tag") == "proxy")
    assert selector["outbounds"] == ["IPv4 Node"]
    assert len(rendered.skipped_nodes) == 1
    assert rendered.skipped_nodes[0].name == "IPv6 Node"


def test_singbox_template_route_exclude_cidrs_are_strict_and_non_overlapping():
    template = json.loads(SINGBOX_TEMPLATE_PATH.read_text(encoding="utf-8"))
    tun = next(i for i in template["inbounds"] if i.get("type") == "tun")
    networks = []
    for cidr in tun["route_exclude_address"]:
        # strict=True fails on host bits like 172.17.0.0/15
        net = ipaddress.ip_network(cidr, strict=True)
        for existing in networks:
            if existing.version == net.version:
                assert not existing.overlaps(net), f"Overlapping CIDRs: {existing} and {net}"
        networks.append(net)
