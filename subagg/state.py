from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .subscription.models import ParsedNode


class StateStore:
    def __init__(self, runtime_dir: str | os.PathLike[str]):
        self.root = Path(runtime_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "state.json"
        self.output_path = self.root / "merged-subscription.yaml"
        self.singbox_output_path = self.root / "merged-subscription.singbox.json"
        # The canonical JSONL list is the local conversion input.  The stable
        # share-link file is kept separate because the HTTP endpoint exposes
        # links, not the lossless internal representation.
        self.node_list_output_path = self.root / f"merged-sub-{datetime.now().strftime('%H-%M')}-node-list.txt"
        self.share_links_output_path = self.root / "merged-subscription.node-list.txt"
        self.metadata_path = self.root / "merged-subscription.metadata.json"
        self.log_path = self.root / "subagg.log"

    def load(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def load_nodes(self) -> list[ParsedNode]:
        nodes: list[ParsedNode] = []
        for raw in self.load().get("nodes", []):
            if not isinstance(raw, dict):
                continue
            try:
                nodes.append(
                    ParsedNode(
                        source=str(raw["source"]),
                        name=str(raw["name"]),
                        proxy=dict(raw["proxy"]),
                        fingerprint=str(raw.get("fingerprint", "")),
                        raw_link=str(raw["raw_link"]) if raw.get("raw_link") else None,
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return nodes

    def load_output(self) -> str:
        try:
            return self.output_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def load_singbox_output(self) -> str:
        try:
            return self.singbox_output_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def load_node_list_output(self) -> str:
        try:
            return self.share_links_output_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def load_canonical_node_list(self) -> str:
        try:
            return self.node_list_output_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def append_log(self, level: str, message: str, **details: Any) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "message": message,
            **details,
        }
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def save_success(
        self,
        mihomo_output: str,
        singbox_output: str,
        nodes: list[ParsedNode],
        *,
        source_count: int,
        issue_count: int,
        node_list_output: str = "",
        canonical_node_list_output: str = "",
    ) -> None:
        metadata = {
            "source_count": source_count,
            "node_count": len(nodes),
            "issue_count": issue_count,
            "mihomo_output_file": str(self.output_path),
            "singbox_output_file": str(self.singbox_output_path),
            "node_list_output_file": str(self.node_list_output_path),
            "share_links_output_file": str(self.share_links_output_path),
            "node_list_count": len([line for line in node_list_output.splitlines() if line.strip()]),
        }
        state = {"nodes": [asdict(node) for node in nodes], "metadata": metadata}
        writes = {
            self.output_path: mihomo_output,
            self.singbox_output_path: singbox_output,
            self.node_list_output_path: canonical_node_list_output,
            self.share_links_output_path: node_list_output,
            self.metadata_path: json.dumps(metadata, ensure_ascii=False, indent=2),
            self.state_path: json.dumps(state, ensure_ascii=False, indent=2),
        }
        temp_paths: list[tuple[Path, Path]] = []
        try:
            for target, content in writes.items():
                target.parent.mkdir(parents=True, exist_ok=True)
                fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
                temp_paths.append((Path(temp_name), target))
            for temp_path, target in temp_paths:
                os.replace(temp_path, target)
        finally:
            for temp_path, _target in temp_paths:
                try:
                    temp_path.unlink()
                except FileNotFoundError:
                    pass

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
