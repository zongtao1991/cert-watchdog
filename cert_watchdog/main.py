"""CLI 入口 — cert-watchdog 命令行接口。

子命令:
  check     — 检测证书到期（默认行为，兼容 v1.0 无子命令调用）
  exporter  — 启动 Prometheus exporter HTTP server
  textfile  — 一次性写入 .prom 文件（配合 node_exporter）
  schedule  — 生成/安装 crontab 或 systemd timer 配置
  server    — 启动带 Web UI 的 API 服务器
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import List

from .checker import format_results_table, load_config, run_checks
from .feishu import send_feishu_alert
from .models import AlertLevel, CheckResult


def setup_logging(verbose: bool = False) -> None:
    """配置日志（输出到 stderr，避免污染 JSON stdout）。"""
    level = logging.DEBUG if verbose else logging.INFO
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    logging.root.addHandler(handler)
    logging.root.setLevel(level)


# ── 共用参数 ──────────────────────────────────────────

def _add_common_args(parser: argparse.ArgumentParser) -> None:
    """添加所有子命令共用的参数。"""
    parser.add_argument(
        "--config", "-c",
        default="config.yaml",
        help="配置文件路径 (默认: config.yaml)",
    )
    parser.add_argument(
        "--type", "-t",
        choices=["tls", "k8s", "domain"],
        action="append",
        dest="types",
        help="限定检测类型（可多次指定），不指定则全部检测",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="详细日志输出",
    )


# ── check 子命令 ──────────────────────────────────────

def _build_check_parser(subparsers: argparse._SubParsersAction) -> None:
    """构建 check 子命令解析器。"""
    parser = subparsers.add_parser(
        "check",
        help="检测证书到期（默认行为）",
        description="🔐 检测 K8s/TLS/域名证书到期并推送飞书告警",
    )
    _add_common_args(parser)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅本地检测，不推送飞书",
    )
    parser.add_argument(
        "--output", "-o",
        choices=["table", "json"],
        default="table",
        help="输出格式 (默认: table)",
    )
    parser.set_defaults(func=_cmd_check)


def _cmd_check(args: argparse.Namespace) -> int:
    """执行证书检测。"""
    logger = logging.getLogger("cert_watchdog")

    config = load_config(args.config)

    logger.info("开始证书检测...")
    results = run_checks(config, args.types)

    if not results:
        logger.warning("未找到任何检测目标，请检查配置文件")
        return 0

    is_json = args.output == "json"

    if is_json:
        output = {
            "results": [r.to_dict() for r in results],
            "summary": {
                "total": len(results),
                "abnormal": sum(1 for r in results if r.level.severity >= AlertLevel.WARNING.severity),
            },
        }
        print(json.dumps(output, indent=2, ensure_ascii=False, default=str))
    else:
        print(format_results_table(results))
        _print_summary(results)

    if not args.dry_run:
        feishu_cfg = config.get("feishu", {})
        webhook_url = feishu_cfg.get("webhook_url", "")
        secret = feishu_cfg.get("secret", "")
        min_level = feishu_cfg.get("min_level", "warning")

        if webhook_url:
            logger.info("推送飞书告警...")
            ok = send_feishu_alert(results, webhook_url, secret, min_level)
            if not is_json:
                if ok:
                    print("\n✅ 飞书推送完成")
                else:
                    print("\n❌ 飞书推送失败（详见日志）")
            if not ok:
                return 2
        else:
            logger.info("飞书 Webhook 未配置，跳过推送")
    else:
        if not is_json:
            print("\n🏷️  --dry-run 模式，已跳过飞书推送")

    if any(r.level == AlertLevel.CRITICAL for r in results):
        return 3

    return 0


# ── exporter 子命令 ───────────────────────────────────

def _build_exporter_parser(subparsers: argparse._SubParsersAction) -> None:
    """构建 exporter 子命令解析器。"""
    parser = subparsers.add_parser(
        "exporter",
        help="启动 Prometheus exporter（长驻 HTTP server）",
        description="🔭 启动 Prometheus exporter，在 /metrics 端点暴露证书到期指标",
    )
    _add_common_args(parser)
    parser.add_argument(
        "--port", "-p",
        type=int,
        default=9115,
        help="HTTP 监听端口 (默认: 9115)",
    )
    parser.add_argument(
        "--interval", "-i",
        type=int,
        default=3600,
        help="检测间隔秒数 (默认: 3600)",
    )
    parser.set_defaults(func=_cmd_exporter)


def _cmd_exporter(args: argparse.Namespace) -> int:
    """启动 Prometheus exporter。"""
    from .exporter import CertWatchdogExporter

    config = load_config(args.config)
    exporter = CertWatchdogExporter(
        config=config,
        check_types=args.types,
        interval=args.interval,
    )
    exporter.start(port=args.port)
    return 0


# ── textfile 子命令 ───────────────────────────────────

def _build_textfile_parser(subparsers: argparse._SubParsersAction) -> None:
    """构建 textfile 子命令解析器。"""
    parser = subparsers.add_parser(
        "textfile",
        help="写入 .prom 文件（配合 node_exporter textfile collector）",
        description="📄 一次性检测并写入 Prometheus textfile 格式",
    )
    _add_common_args(parser)
    parser.add_argument(
        "--output-file", "-o",
        default="/var/lib/node_exporter/textfile/cert_watchdog.prom",
        help="输出 .prom 文件路径 (默认: /var/lib/node_exporter/textfile/cert_watchdog.prom)",
    )
    parser.set_defaults(func=_cmd_textfile)


def _cmd_textfile(args: argparse.Namespace) -> int:
    """写入 textfile。"""
    from .exporter import write_textfile

    config = load_config(args.config)
    try:
        write_textfile(config, args.output_file, args.types)
        return 0
    except Exception as e:
        logging.getLogger("cert_watchdog").error("Textfile 写入失败: %s", e)
        return 1


# ── schedule 子命令 ───────────────────────────────────

def _build_schedule_parser(subparsers: argparse._SubParsersAction) -> None:
    """构建 schedule 子命令解析器。"""
    parser = subparsers.add_parser(
        "schedule",
        help="生成/安装 crontab 或 systemd timer 配置",
        description="⏰ 生成定时任务配置，支持 crontab 和 systemd",
    )
    _add_common_args(parser)

    sub = parser.add_subparsers(dest="scheduler_action", help="调度器子命令")

    # schedule crontab
    cron_parser = sub.add_parser("crontab", help="生成 crontab 条目")
    cron_parser.add_argument(
        "--schedule", "-s",
        default="0 8 * * *",
        help="cron 表达式 (默认: 0 8 * * * = 每天 08:00)",
    )
    cron_parser.add_argument(
        "--log-file",
        help="日志输出文件路径（不指定则丢弃输出）",
    )
    cron_parser.add_argument(
        "--install",
        action="store_true",
        help="直接安装到当前用户 crontab",
    )
    cron_parser.add_argument(
        "--uninstall",
        action="store_true",
        help="从 crontab 移除 cert-watchdog 条目",
    )

    # schedule systemd
    systemd_parser = sub.add_parser("systemd", help="生成 systemd 单元文件")
    systemd_parser.add_argument(
        "--schedule", "-s",
        default="08:00",
        help="OnCalendar 表达式 (默认: 08:00 = 每天 08:00)",
    )
    systemd_parser.add_argument(
        "--mode", "-m",
        choices=["oneshot", "exporter"],
        default="oneshot",
        help="模式: oneshot(定时检测) 或 exporter(长驻进程) (默认: oneshot)",
    )
    systemd_parser.add_argument(
        "--port",
        type=int,
        default=9115,
        help="exporter 端口 (仅 exporter 模式, 默认: 9115)",
    )
    systemd_parser.add_argument(
        "--interval",
        type=int,
        default=3600,
        help="exporter 检测间隔秒数 (仅 exporter 模式, 默认: 3600)",
    )
    systemd_parser.add_argument(
        "--output-dir",
        help="输出目录（不指定则打印到终端）",
    )
    systemd_parser.add_argument(
        "--install-script",
        action="store_true",
        help="生成一键安装脚本 install.sh",
    )

    parser.set_defaults(func=_cmd_schedule)


def _cmd_schedule(args: argparse.Namespace) -> int:
    """处理 schedule 子命令。"""
    from .scheduler import (
        generate_crontab_entry,
        generate_install_script,
        generate_systemd_units,
        install_crontab,
        uninstall_crontab,
    )

    if args.scheduler_action == "crontab":
        if args.uninstall:
            return 0 if uninstall_crontab() else 1

        entry = generate_crontab_entry(
            config_path=args.config,
            schedule=args.schedule,
            log_file=getattr(args, "log_file", None),
        )

        if args.install:
            return 0 if install_crontab(entry) else 1

        # 仅打印
        print(entry)
        print("\n# 手动安装: 复制上方内容到 `crontab -e`")
        print("# 或使用 --install 自动安装")
        return 0

    elif args.scheduler_action == "systemd":
        mode = getattr(args, "mode", "oneshot")
        units = generate_systemd_units(
            config_path=args.config,
            schedule=getattr(args, "schedule", "08:00"),
            mode=mode,
            exporter_port=getattr(args, "port", 9115),
            exporter_interval=getattr(args, "interval", 3600),
        )

        output_dir = getattr(args, "output_dir", None)

        if output_dir:
            import os
            os.makedirs(output_dir, exist_ok=True)
            for filename, content in units.items():
                path = os.path.join(output_dir, filename)
                with open(path, "w") as f:
                    f.write(content)
                print(f"✅ 已写入: {path}")
        else:
            for filename, content in units.items():
                print(f"# ── {filename} ──")
                print(content)

        if getattr(args, "install_script", False):
            script = generate_install_script(
                config_path=args.config,
                schedule=getattr(args, "schedule", "08:00"),
                mode=mode,
                exporter_port=getattr(args, "port", 9115),
                exporter_interval=getattr(args, "interval", 3600),
            )
            script_path = os.path.join(output_dir, "install.sh") if output_dir else "install.sh"
            import os
            os.makedirs(os.path.dirname(os.path.abspath(script_path)), exist_ok=True)
            with open(script_path, "w") as f:
                f.write(script)
            os.chmod(script_path, 0o755)
            print(f"\n✅ 安装脚本: {script_path}")
            print(f"   sudo bash {script_path} install    # 安装")
            print(f"   sudo bash {script_path} uninstall  # 卸载")
            print(f"   sudo bash {script_path} status     # 查看状态")

        return 0

    else:
        print("用法: cert-watchdog schedule {crontab|systemd} [选项]")
        print("  crontab  — 生成 crontab 条目")
        print("  systemd  — 生成 systemd 单元文件")
        return 1


# ── server 子命令 ──────────────────────────────────────

def _build_server_parser(subparsers: argparse._SubParsersAction) -> None:
    """构建 server 子命令解析器。"""
    parser = subparsers.add_parser(
        "server",
        help="启动带 Web UI 的 API 服务器",
        description="🌐 启动带 Web 前端的 API 服务器，提供证书状态展示、历史记录、配置管理等功能",
    )
    _add_common_args(parser)
    parser.add_argument(
        "--port", "-p",
        type=int,
        default=9115,
        help="HTTP 监听端口 (默认: 9115)",
    )
    parser.add_argument(
        "--interval", "-i",
        type=int,
        default=3600,
        help="自动检测间隔秒数 (默认: 3600 = 1 小时，0 表示禁用自动检测)",
    )
    parser.set_defaults(func=_cmd_server)


def _cmd_server(args: argparse.Namespace) -> int:
    """启动 API 服务器。"""
    from .api_server import CertWatchdogAPIServer

    config = load_config(args.config)
    server = CertWatchdogAPIServer(
        config=config,
        config_path=args.config,
        check_types=args.types,
        interval=args.interval,
    )
    server.start(port=args.port)
    return 0


# ── 工具函数 ──────────────────────────────────────────

def _print_summary(results: List[CheckResult]) -> None:
    """打印摘要统计。"""
    total = len(results)
    by_level: dict[AlertLevel, int] = {}
    for r in results:
        by_level[r.level] = by_level.get(r.level, 0) + 1

    print("\n📊 摘要:")
    print(f"  总检测: {total} 项")
    for level in [AlertLevel.CRITICAL, AlertLevel.URGENT, AlertLevel.WARNING, AlertLevel.NOTICE, AlertLevel.OK]:
        count = by_level.get(level, 0)
        if count > 0:
            print(f"  {level.emoji} {level.label}: {count} 项")

    valid = [r for r in results if r.expire_at is not None]
    if valid:
        earliest = min(valid, key=lambda x: x.expire_at)
        print(f"  ⏰ 最近到期: {earliest.name} ({earliest.expire_at.strftime('%Y-%m-%d')}, 剩余 {earliest.days_remaining} 天)")


# ── 顶层解析器 ────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    """构建顶层 CLI 解析器。"""
    parser = argparse.ArgumentParser(
        prog="cert-watchdog",
        description="🔐 证书过期预警系统 — 检测 K8s/TLS/域名证书到期并推送告警",
    )

    subparsers = parser.add_subparsers(dest="command", help="子命令")

    _build_check_parser(subparsers)
    _build_exporter_parser(subparsers)
    _build_textfile_parser(subparsers)
    _build_schedule_parser(subparsers)
    _build_server_parser(subparsers)

    # 兼容 v1.0: 无子命令时的参数（直接 python -m cert_watchdog --dry-run）
    _add_common_args(parser)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅本地检测，不推送飞书",
    )
    parser.add_argument(
        "--output", "-o",
        choices=["table", "json"],
        default="table",
        help="输出格式 (默认: table)",
    )

    return parser


def main() -> int:
    """主函数。"""
    parser = build_parser()
    args = parser.parse_args()

    setup_logging(getattr(args, "verbose", False))

    # 有子命令 → 执行对应函数
    if hasattr(args, "func"):
        try:
            return args.func(args)
        except FileNotFoundError as e:
            logging.getLogger("cert_watchdog").error(str(e))
            return 1
        except Exception as e:
            logging.getLogger("cert_watchdog").error("执行失败: %s", e)
            return 1

    # 无子命令 → 兼容 v1.0 行为，等同于 check
    args.func = _cmd_check
    try:
        return _cmd_check(args)
    except FileNotFoundError as e:
        logging.getLogger("cert_watchdog").error(str(e))
        return 1
    except Exception as e:
        logging.getLogger("cert_watchdog").error("执行失败: %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
