"""核心调度 — 加载配置，协调各检测模块，汇总结果。"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .domain import check_domain_targets
from .feishu import send_feishu_alert
from .k8s import check_k8s_targets
from .models import AlertLevel, CertCategory, CheckResult
from .tls import check_tls_targets

logger = logging.getLogger(__name__)

EXAMPLE_CONFIG_NAME = "config.example.yaml"


def load_config(config_path: str) -> dict:
    """加载 YAML 配置文件。不存在时自动生成示例配置。"""
    resolved = os.path.expanduser(config_path)

    if not os.path.isfile(resolved):
        # 自动创建示例配置
        example_src = Path(__file__).parent.parent / EXAMPLE_CONFIG_NAME
        if example_src.is_file():
            shutil.copy(example_src, resolved)
            logger.info("配置文件不存在，已复制示例: %s", resolved)
        else:
            logger.error("配置文件不存在: %s", resolved)
            raise FileNotFoundError(f"配置文件不存在: {resolved}")

    with open(resolved, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    return config


def run_checks(
    config: dict,
    check_types: Optional[List[str]] = None,
) -> List[CheckResult]:
    """执行检测。

    Args:
        config: 解析后的配置字典
        check_types: 限定检测类型列表 (tls/k8s/domain)，None 表示全部

    Returns:
        所有检测结果
    """
    thresholds = config.get("thresholds", {})
    results: List[CheckResult] = []
    types = set(check_types) if check_types else {"tls", "k8s", "domain"}

    # TLS 检测
    if "tls" in types:
        tls_cfg = config.get("tls", {})
        targets = tls_cfg.get("targets", [])
        timeout = tls_cfg.get("timeout", 10)
        if targets:
            logger.info("=== TLS 证书检测 (%d 项) ===", len(targets))
            results.extend(check_tls_targets(targets, timeout, thresholds))
        else:
            logger.info("TLS: 无配置目标，跳过")

    # K8s 检测
    if "k8s" in types:
        k8s_cfg = config.get("kubernetes", {})
        clusters = k8s_cfg.get("clusters", [])
        if clusters:
            logger.info("=== K8s 证书检测 (%d 集群) ===", len(clusters))
            results.extend(check_k8s_targets(clusters, thresholds))
        else:
            logger.info("K8s: 无配置集群，跳过")

    # 域名检测
    if "domain" in types:
        domain_cfg = config.get("domains", {})
        targets = domain_cfg.get("targets", [])
        if targets:
            logger.info("=== 域名到期检测 (%d 项) ===", len(targets))
            results.extend(check_domain_targets(targets, thresholds))
        else:
            logger.info("域名: 无配置目标，跳过")

    return results


def format_results_table(results: List[CheckResult]) -> str:
    """生成 Rich 终端表格字符串（fallback 为纯文本表格）。"""
    try:
        from rich.console import Console
        from rich.table import Table
        from io import StringIO

        table = Table(title="🔐 证书到期预警报告", show_lines=True)
        table.add_column("级别", style="bold", width=6, justify="center")
        table.add_column("分类", width=8)
        table.add_column("名称", width=24)
        table.add_column("目标", width=30)
        table.add_column("到期日期", width=12)
        table.add_column("剩余天数", width=10, justify="right")
        table.add_column("状态", width=8)

        # 按严重程度排序
        sorted_results = sorted(results, key=lambda x: x.level.severity, reverse=True)

        level_styles = {
            AlertLevel.CRITICAL: "bold red",
            AlertLevel.URGENT: "bold yellow",
            AlertLevel.WARNING: "yellow",
            AlertLevel.NOTICE: "blue",
            AlertLevel.OK: "green",
        }

        cat_labels = {
            CertCategory.TLS: "🌐 TLS",
            CertCategory.K8S: "☸️ K8s",
            CertCategory.DOMAIN: "🏷️ 域名",
        }

        for r in sorted_results:
            style = level_styles.get(r.level, "")
            expire_str = r.expire_at.strftime("%Y-%m-%d") if r.expire_at else "N/A"
            days_str = str(r.days_remaining) if r.days_remaining is not None else ("ERR" if r.error else "N/A")
            status = r.error[:20] if r.error else r.level.label

            table.add_row(
                r.level.emoji,
                cat_labels.get(r.category, r.category.value),
                r.name,
                r.target[:30],
                expire_str,
                days_str,
                status,
                style=style,
            )

        buf = StringIO()
        console = Console(file=buf, force_terminal=True, width=120)
        console.print(table)
        return buf.getvalue()

    except ImportError:
        # fallback 纯文本
        lines = ["=" * 80, "  🔐 证书到期预警报告", "=" * 80]
        sorted_results = sorted(results, key=lambda x: x.level.severity, reverse=True)
        for r in sorted_results:
            expire_str = r.expire_at.strftime("%Y-%m-%d") if r.expire_at else "N/A"
            days_str = str(r.days_remaining) if r.days_remaining is not None else "ERR"
            lines.append(
                f"  {r.level.emoji} [{r.level.label:4s}] {r.category.value:6s} | "
                f"{r.name:20s} | {r.target:28s} | "
                f"到期: {expire_str} | 剩余: {days_str:>5s} 天"
            )
        lines.append("=" * 80)
        return "\n".join(lines)
