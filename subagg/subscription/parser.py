from __future__ import annotations

import base64
import binascii
import re
from urllib.parse import unquote

import yaml

from .adapters.registry import convert_share_link
from .detect import DetectedPayload, decode_text, extract_share_links
from .models import AdapterError, ConversionIssue, ParsedNode, PayloadKind, SkippedNode, SourceResult
from .singbox.parser import singbox_outbound_to_mihomo


KNOWN_CLASH_PROTOCOLS = {
    "ss", "ssr", "trojan", "vmess", "vless", "hysteria", "hysteria2",
    "tuic", "anytls", "http", "socks", "socks5", "wireguard", "snell",
}


def parse_source(
    raw: bytes | str,
    source: str,
    *,
    strict_mode: bool = False,
    filter_invalid_nodes: bool | None = None,
) -> SourceResult:
    # ``filter_invalid_nodes`` remains a source-level compatibility alias for
    # callers from the pre-2.1 API; configuration no longer exposes it.
    if filter_invalid_nodes is not None:
        strict_mode = not filter_invalid_nodes
    detected = decode_text(raw)
    if detected.kind is PayloadKind.CLASH_YAML:
        return _parse_yaml(detected, source, strict_mode=strict_mode)
    if detected.kind is PayloadKind.SINGBOX_JSON:
        return _parse_singbox_json(detected, source, strict_mode=strict_mode)
    if detected.kind is PayloadKind.SHARE_LINKS:
        return _parse_links(detected, source, strict_mode=strict_mode)
    if detected.kind is PayloadKind.MIXED:
        return _parse_mixed(detected, source, strict_mode=strict_mode)
    issue = ConversionIssue(source, detected.kind.value, _content_reason(detected.kind))
    return SourceResult(source=source, kind=detected.kind, issues=[issue])


def _parse_singbox_json(
    detected: DetectedPayload,
    source: str,
    *,
    strict_mode: bool,
) -> SourceResult:
    assert detected.data is not None
    nodes: list[ParsedNode] = []
    issues: list[ConversionIssue] = []
    skipped: list[SkippedNode] = []
    for index, outbound in enumerate(detected.data.get("outbounds", []), start=1):
        if not isinstance(outbound, dict):
            skipped.append(SkippedNode(source, "singbox_json", "outbound 不是对象", line=index))
            if strict_mode:
                issues.append(ConversionIssue(source, "singbox_json", "outbound 不是对象", index))
            continue
        default_name = f"{source}#{index}"
        try:
            proxy = singbox_outbound_to_mihomo(outbound, default_name)
        except (AdapterError, ValueError, TypeError) as exc:
            proto = exc.protocol if isinstance(exc, AdapterError) else str(outbound.get("type") or "singbox_json")
            reason = exc.reason if isinstance(exc, AdapterError) else str(exc)
            tag = str(outbound.get("tag") or default_name)
            skipped.append(SkippedNode(source, proto, reason, tag, index))
            if strict_mode:
                issues.append(ConversionIssue(source, proto, reason, index))
            continue
        if proxy is None:
            continue
        if not _has_valid_reality_short_id(proxy):
            skipped.append(SkippedNode(source, "singbox_json", "Reality short-id 非法", proxy["name"], index))
            if strict_mode:
                issues.append(ConversionIssue(source, "singbox_json", "Reality short-id 非法", index))
            continue
        nodes.append(ParsedNode(source=source, name=str(proxy["name"]), proxy=proxy))
    return SourceResult(source=source, kind=PayloadKind.SINGBOX_JSON, nodes=nodes, issues=issues, skipped_nodes=skipped)


def _parse_yaml(
    detected: DetectedPayload,
    source: str,
    *,
    strict_mode: bool,
) -> SourceResult:
    assert detected.data is not None
    nodes: list[ParsedNode] = []
    issues: list[ConversionIssue] = []
    skipped: list[SkippedNode] = []
    for index, proxy in enumerate(detected.data.get("proxies", []), start=1):
        if not isinstance(proxy, dict):
            skipped.append(SkippedNode(source, "clash_yaml", "proxy 不是对象", line=index))
            if strict_mode:
                issues.append(ConversionIssue(source, "clash_yaml", "proxy 不是对象", index))
            continue
        name = str(proxy.get("name") or f"{source}#{index}")
        if not proxy.get("type") or not proxy.get("server") or not proxy.get("port"):
            skipped.append(SkippedNode(source, "clash_yaml", "proxy 缺少 type/server/port", name, index))
            if strict_mode:
                issues.append(ConversionIssue(source, "clash_yaml", "proxy 缺少 type/server/port", index))
            continue
        protocol = str(proxy.get("type")).lower()
        if protocol not in KNOWN_CLASH_PROTOCOLS:
            # Keep unknown protocols in the canonical Node List. Each target
            # renderer decides independently whether it can convert them.
            nodes.append(ParsedNode(source=source, name=name, proxy=dict(proxy)))
            continue
        if not _has_valid_reality_short_id(proxy):
            skipped.append(SkippedNode(source, "clash_yaml", "Reality short-id 非法", name, index))
            if strict_mode:
                issues.append(ConversionIssue(source, "clash_yaml", "Reality short-id 非法", index))
            continue
        nodes.append(ParsedNode(source=source, name=name, proxy=dict(proxy)))
    return SourceResult(source=source, kind=PayloadKind.CLASH_YAML, nodes=nodes, issues=issues, skipped_nodes=skipped)


def _has_valid_reality_short_id(proxy: dict) -> bool:
    reality = proxy.get("reality-opts")
    if not isinstance(reality, dict):
        return True
    short_id = reality.get("short-id", reality.get("short_id"))
    if short_id in (None, ""):
        return True
    text = str(short_id).strip()
    return bool(re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,8}", text)) and int(text, 16) != 0


def _parse_links(
    detected: DetectedPayload,
    source: str,
    *,
    strict_mode: bool,
) -> SourceResult:
    nodes: list[ParsedNode] = []
    issues: list[ConversionIssue] = []
    skipped: list[SkippedNode] = []
    for line_number, raw in extract_share_links(detected.text):
        scheme = raw.split("://", 1)[0].lower()
        name = _name_from_link(raw, source, len(nodes) + 1)
        try:
            proxy = convert_share_link(raw, name)
        except AdapterError as exc:
            skipped.append(SkippedNode(source, exc.protocol or scheme, exc.reason, name, line_number))
            if strict_mode:
                issues.append(ConversionIssue(source, exc.protocol or scheme, exc.reason, line_number))
            continue
        nodes.append(ParsedNode(source=source, name=name, proxy=proxy, raw_link=raw))
    return SourceResult(source=source, kind=detected.kind, nodes=nodes, issues=issues, skipped_nodes=skipped)


def _parse_mixed(detected: DetectedPayload, source: str, *, strict_mode: bool) -> SourceResult:
    links = _parse_links(detected, source, strict_mode=strict_mode)
    nodes = list(links.nodes)
    issues = list(links.issues)
    skipped = list(links.skipped_nodes)
    non_link_lines = [line for line in detected.text.splitlines() if not _looks_like_link(line)]
    fragment = "\n".join(non_link_lines).strip()
    if not fragment:
        return SourceResult(source, PayloadKind.MIXED, nodes, issues, skipped)

    try:
        parsed = yaml.safe_load(fragment)
    except yaml.YAMLError:
        parsed = None
    if isinstance(parsed, dict) and isinstance(parsed.get("proxies"), list):
        yaml_result = _parse_yaml(
            DetectedPayload(PayloadKind.CLASH_YAML, fragment, parsed),
            source,
            strict_mode=strict_mode,
        )
        return SourceResult(
            source,
            PayloadKind.MIXED,
            nodes + yaml_result.nodes,
            issues + yaml_result.issues,
            skipped + yaml_result.skipped_nodes,
        )

    compact = re.sub(r"\s+", "", fragment)
    if compact and len(compact) <= 4_000_000:
        try:
            decoded = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True)
            decoded_text = decoded.decode("utf-8", errors="strict")
        except (UnicodeDecodeError, ValueError, binascii.Error):
            decoded_text = ""
        if decoded_text:
            nested = decode_text(decoded_text)
            if nested.kind is PayloadKind.CLASH_YAML and nested.data is not None:
                yaml_result = _parse_yaml(nested, source, strict_mode=strict_mode)
                nodes.extend(yaml_result.nodes)
                issues.extend(yaml_result.issues)
                skipped.extend(yaml_result.skipped_nodes)
            elif nested.kind is PayloadKind.SINGBOX_JSON and nested.data is not None:
                sb_result = _parse_singbox_json(nested, source, strict_mode=strict_mode)
                nodes.extend(sb_result.nodes)
                issues.extend(sb_result.issues)
                skipped.extend(sb_result.skipped_nodes)
            elif nested.kind in {PayloadKind.SHARE_LINKS, PayloadKind.MIXED}:
                link_result = _parse_links(nested, source, strict_mode=strict_mode)
                nodes.extend(link_result.nodes)
                issues.extend(link_result.issues)
                skipped.extend(link_result.skipped_nodes)
    return SourceResult(source, PayloadKind.MIXED, nodes, issues, skipped)


def _looks_like_link(line: str) -> bool:
    return bool(
        re.match(
            r"(?i)^\s*(?:ss|ssr|vmess|vless|trojan|hysteria|hysteria2|hy2|tuic|anytls|http|https|socks|socks5|wireguard)://",
            line,
        )
    )


def _name_from_link(raw: str, source: str, index: int) -> str:
    if "#" in raw:
        value = raw.rsplit("#", 1)[1].strip()
        if value:
            return unquote(value)
    return f"{source}#{index}"


def _content_reason(kind: PayloadKind) -> str:
    return {
        PayloadKind.HTML: "响应是 HTML 或登录/风控页面",
        PayloadKind.UNKNOWN: "内容不是已识别的 Clash YAML、sing-box JSON、Base64 或分享链接",
    }.get(kind, "内容无法解析")
