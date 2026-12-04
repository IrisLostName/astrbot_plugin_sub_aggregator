from __future__ import annotations

from .changes import format_change_message


def format_refresh_report(
    reason: str,
    report: object,
    *,
    base_url: str,
    detailed_sources: set[str],
) -> str:
    """Build the user-facing refresh message without exposing local paths."""
    issues = getattr(report, "issues", [])
    failed_sources = len({issue.source for issue in issues})
    sections = [
        f"{reason}完成：总计 {len(getattr(report, 'nodes', []))} 个节点，{failed_sources} 个机场失败。"
    ]

    skipped_nodes = getattr(report, "skipped_nodes", [])
    if skipped_nodes:
        skipped_lines = []
        for item in skipped_nodes[:20]:
            label = f"{item.source}/{item.name}" if item.name else item.source
            line = f"{label} [{item.protocol}]: {item.reason}"
            if item.line is not None:
                line += f" (第 {item.line} 行)"
            skipped_lines.append(line)
        hidden = len(skipped_nodes) - len(skipped_lines)
        if hidden:
            skipped_lines.append(f"另有 {hidden} 个节点未展开。")
        sections.append("已跳过节点：\n" + "\n".join(skipped_lines))

    links = [
        f"Clash 订阅：{base_url}/clash",
        f"sing-box 订阅：{base_url}/singbox",
        f"Node List：{base_url}/node-list",
    ]
    if not getattr(report, "published", True):
        links.append("已保留上次成功输出。")
    sections.append("\n".join(links))

    change_message = format_change_message(
        getattr(report, "added", []),
        getattr(report, "updated", []),
        getattr(report, "removed", []),
        detailed_sources,
    )
    if change_message:
        sections.append(change_message)
    return "\n\n".join(sections)
