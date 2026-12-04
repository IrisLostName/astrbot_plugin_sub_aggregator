from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Iterable

from .models import ParsedNode


def dump_node_list(nodes: Iterable[ParsedNode]) -> str:
    """Serialize the canonical, lossless node list as JSON Lines."""
    return "".join(json.dumps(asdict(node), ensure_ascii=False, sort_keys=True) + "\n" for node in nodes)


def load_node_list_text(text: str) -> list[ParsedNode]:
    nodes: list[ParsedNode] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            nodes.append(ParsedNode(
                source=str(raw["source"]),
                name=str(raw["name"]),
                proxy=dict(raw["proxy"]),
                fingerprint=str(raw.get("fingerprint", "")),
                raw_link=str(raw["raw_link"]) if raw.get("raw_link") else None,
            ))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Node List 第 {line_number} 行无效: {exc}") from exc
    return nodes


def load_node_list(path: str | Path) -> list[ParsedNode]:
    return load_node_list_text(Path(path).read_text(encoding="utf-8"))


def write_node_list(path: str | Path, nodes: Iterable[ParsedNode]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dump_node_list(nodes), encoding="utf-8")


def dump_share_links(nodes: Iterable[ParsedNode]) -> str:
    seen: set[str] = set()
    links: list[str] = []
    for node in nodes:
        if node.raw_link and node.raw_link not in seen:
            seen.add(node.raw_link)
            links.append(node.raw_link)
    return "\n".join(links) + ("\n" if links else "")
