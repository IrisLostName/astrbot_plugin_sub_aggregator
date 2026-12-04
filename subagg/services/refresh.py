from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from ..sources.remote import RemoteFetchError, RemoteSourceFetcher
from ..state import StateStore
from ..subscription.merge import merge_nodes
from ..subscription.models import ConversionIssue, ParsedNode, SkippedNode, SourceResult
from ..subscription.node_list import dump_node_list, dump_share_links
from ..subscription.clash.clash import render_clash_subscription
from ..subscription.parser import parse_source
from ..subscription.singbox.singbox import render_singbox_subscription


@dataclass(frozen=True)
class RefreshReport:
    output: str
    singbox_output: str
    node_list_output: str
    nodes: list[ParsedNode]
    added: list[ParsedNode]
    updated: list[ParsedNode]
    removed: list[ParsedNode]
    issues: list[ConversionIssue]
    output_file: str
    singbox_output_file: str
    node_list_output_file: str
    published: bool
    canonical_node_list_output_file: str | None = None
    share_links_output_file: str | None = None
    skipped_nodes: list[SkippedNode] = field(default_factory=list)


class RefreshService:
    def __init__(
        self,
        state: StateStore,
        *,
        user_agent: str = "clash-verge",
        timeout_seconds: int = 20,
        source_base_dir: str | os.PathLike[str] | None = None,
        strict_mode: bool = False,
    ):
        self.state = state
        self.source_base_dir = Path(source_base_dir) if source_base_dir else Path.cwd()
        self.strict_mode = bool(strict_mode)
        self.fetcher = RemoteSourceFetcher(timeout_seconds=timeout_seconds, user_agent=user_agent)
        self.lock = asyncio.Lock()

    async def close(self) -> None:
        await self.fetcher.close()

    async def refresh(self, sources: Iterable[dict[str, Any]]) -> RefreshReport:
        async with self.lock:
            results: list[SourceResult] = []
            for raw in sources:
                if not isinstance(raw, dict) or not raw.get("enabled", True):
                    continue
                name = str(raw.get("name") or "source").strip() or "source"
                try:
                    if self._is_local(raw):
                        file_path = self._local_file_path(raw)
                        if file_path is not None:
                            result = parse_source(
                                file_path.read_bytes(),
                                name,
                                strict_mode=self.strict_mode,
                            )
                        else:
                            result = parse_source(
                                str(raw.get("content") or raw.get("yaml") or ""),
                                name,
                                strict_mode=self.strict_mode,
                            )
                    else:
                        response = await self.fetcher.fetch(
                            str(raw.get("url") or ""),
                            user_agent=str(raw.get("user_agent") or ""),
                        )
                        result = parse_source(
                            response.text,
                            name,
                            strict_mode=self.strict_mode,
                        )
                except RemoteFetchError as exc:
                    self._append_log("error", "source fetch failed", source=name, status=exc.status, url=exc.url)
                    result = SourceResult(
                        name,
                        kind=parse_source("", name).kind,
                        issues=[ConversionIssue(name, "fetch", str(exc))],
                    )
                except Exception as exc:
                    self._append_log("error", "source fetch or parse failed", source=name, error=type(exc).__name__)
                    result = SourceResult(
                        name,
                        kind=parse_source("", name).kind,
                        issues=[ConversionIssue(name, "fetch", type(exc).__name__)],
                    )

                result = self._apply_name_filters(result, raw)
                results.append(result)

            if not results:
                raise RuntimeError("没有启用的订阅源")
            issues = [issue for result in results for issue in result.issues]
            skipped_nodes = [item for result in results for item in result.skipped_nodes]
            source_nodes = [
                (result.source, result.nodes)
                for result in results
                if result.nodes
            ]
            current, added, updated, removed = merge_nodes(source_nodes, self.state.load_nodes())
            if not current:
                self._append_log("error", "refresh produced no usable nodes", issue_count=len(issues))
                raise RuntimeError("没有解析到可用节点")

            clash_result = render_clash_subscription(
                [node.proxy for node in current],
            )
            singbox_result = render_singbox_subscription(
                [node.proxy for node in current],
            )
            mihomo_output = clash_result.output
            singbox_output = singbox_result.output
            skipped_nodes.extend(clash_result.skipped_nodes)
            skipped_nodes.extend(singbox_result.skipped_nodes)
            node_list_output = dump_share_links(current)
            canonical_node_list_output = dump_node_list(current)

            # Invalid nodes are report-only in the default mode. Source and
            # configuration failures can be skipped when another source still
            # produced usable nodes; strict mode makes every issue blocking.
            blocking_issues = [
                issue
                for issue in issues
                if self.strict_mode or issue.protocol == "filter"
            ]
            published = not blocking_issues
            if published:
                self.state.save_success(
                    mihomo_output,
                    singbox_output,
                    current,
                    source_count=len(results),
                    issue_count=len(issues),
                    node_list_output=node_list_output,
                    canonical_node_list_output=canonical_node_list_output,
                )
                self._append_log(
                    "info",
                    "refresh published",
                    node_count=len(current),
                    source_count=len(results),
                    node_list_count=len([line for line in node_list_output.splitlines() if line.strip()]),
                )
            else:
                self._append_log("warning", "refresh kept last success", node_count=len(current), issue_count=len(issues))
                mihomo_output = self.state.load_output()
                singbox_output = self.state.load_singbox_output()
                node_list_output = self._load_node_list_output()

            return RefreshReport(
                output=mihomo_output,
                singbox_output=singbox_output,
                node_list_output=node_list_output,
                nodes=current,
                added=added,
                updated=updated,
                removed=removed,
                issues=issues,
                output_file=str(self.state.output_path),
                singbox_output_file=str(self.state.singbox_output_path),
                node_list_output_file=str(self._node_list_output_path()),
                published=published,
                canonical_node_list_output_file=str(getattr(self.state, "node_list_output_path", self.state.root / "merged-sub-node-list.jsonl")),
                share_links_output_file=str(self._node_list_output_path()),
                skipped_nodes=skipped_nodes,
            )

    @staticmethod
    def _apply_name_filters(result: SourceResult, source: dict[str, Any]) -> SourceResult:
        include_text = str(source.get("include_regex") or "").strip()
        exclude_text = str(source.get("exclude_regex") or "").strip()
        include_pattern = None
        exclude_pattern = None
        if include_text:
            try:
                include_pattern = re.compile(include_text)
            except re.error as exc:
                result.issues.append(
                    ConversionIssue(result.source, "filter", f"包含节点正则表达式非法: {exc}")
                )
        if exclude_text:
            try:
                exclude_pattern = re.compile(exclude_text)
            except re.error as exc:
                result.issues.append(
                    ConversionIssue(result.source, "filter", f"排除节点正则表达式非法: {exc}")
                )
        if include_pattern is None and exclude_pattern is None:
            return result
        result.nodes = [
            node
            for node in result.nodes
            if not (exclude_pattern and exclude_pattern.search(node.name))
            and not (include_pattern and not include_pattern.search(node.name))
        ]
        return result

    def _node_list_output_path(self) -> Path:
        return Path(
                getattr(
                    self.state,
                    "share_links_output_path",
                    self.state.root / "merged-subscription.node-list.txt",
                )
        )

    def _load_node_list_output(self) -> str:
        loader = getattr(self.state, "load_node_list_output", None)
        if callable(loader):
            return loader()
        try:
            return self._node_list_output_path().read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def _append_log(self, level: str, message: str, **details: object) -> None:
        writer = getattr(self.state, "append_log", None)
        if callable(writer):
            writer(level, message, **details)
            return
        path = self.state.root / "subagg.log"
        detail_text = " ".join(f"{key}={value}" for key, value in details.items())
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{level}] {message} {detail_text}\n")

    def _local_file_path(self, source: dict[str, Any]) -> Path | None:
        value = str(source.get("file_path") or "").strip()
        if not value:
            return None
        path = Path(value).expanduser()
        return path if path.is_absolute() else self.source_base_dir / path

    @staticmethod
    def _is_local(source: dict[str, Any]) -> bool:
        return str(source.get("source_type") or "remote").lower() in {"local", "yaml", "upload", "local_file"}

    @staticmethod
    def _is_local_file(source: dict[str, Any]) -> bool:
        return str(source.get("source_type") or "").lower() == "local_file"
