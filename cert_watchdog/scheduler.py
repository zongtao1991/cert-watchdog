"""Cron & Systemd 集成 — 生成定时任务配置。

支持生成:
  - crontab 条目
  - systemd service + timer 单元文件
  - 一键安装/卸载脚本
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from typing import Optional

logger = logging.getLogger(__name__)

UNIT_NAME = "cert-watchdog"


def _find_python() -> str:
    """定位当前 Python 解释器的绝对路径。"""
    return os.path.abspath(sys.executable)


def _find_config(config_path: str) -> str:
    """配置文件的绝对路径。"""
    return os.path.abspath(os.path.expanduser(config_path))


def _find_project_dir() -> str:
    """项目根目录。"""
    return str(Path(__file__).parent.parent.resolve())


def generate_crontab_entry(
    config_path: str = "config.yaml",
    schedule: str = "0 8 * * *",
    output: str = "table",
    log_file: Optional[str] = None,
    extra_args: str = "",
) -> str:
    """生成 crontab 条目。

    Args:
        config_path: 配置文件路径
        schedule: cron 表达式（默认每天 08:00）
        output: 输出格式 (table/json)
        log_file: 日志输出文件，None 则丢弃
        extra_args: 额外 CLI 参数

    Returns:
        可直接追加到 crontab 的文本行
    """
    python = _find_python()
    config = _find_config(config_path)
    project_dir = _find_project_dir()
    cmd = f"cd {project_dir} && {python} -m cert_watchdog --config {config} --output {output}"
    if extra_args:
        cmd += f" {extra_args}"

    if log_file:
        redirect = f" >> {os.path.abspath(log_file)} 2>&1"
    else:
        redirect = " > /dev/null 2>&1"

    return f"# Cert Watchdog — 证书到期预警\n{schedule} {cmd}{redirect}"


def generate_systemd_units(
    config_path: str = "config.yaml",
    schedule: str = "08:00",
    user: Optional[str] = None,
    install_dir: str = "/etc/systemd/system",
    extra_args: str = "",
    mode: str = "oneshot",
    exporter_port: int = 9115,
    exporter_interval: int = 3600,
) -> dict[str, str]:
    """生成 systemd 单元文件内容。

    Args:
        config_path: 配置文件路径
        schedule: systemd timer OnCalendar 表达式（默认 08:00）
        user: 运行用户（默认当前用户）
        install_dir: 单元文件安装目录
        extra_args: 额外 CLI 参数
        mode: oneshot（定时检测+推送）或 exporter（长驻进程）
        exporter_port: exporter 监听端口
        exporter_interval: exporter 检测间隔秒数

    Returns:
        dict: 文件名 -> 内容
    """
    python = _find_python()
    config = _find_config(config_path)
    project_dir = _find_project_dir()
    run_user = user or os.getenv("USER", "root")

    units: dict[str, str] = {}

    if mode == "oneshot":
        # --- oneshot service: 定时检测并推送飞书 ---
        service = dedent(f"""\
            [Unit]
            Description=Cert Watchdog — 证书到期预警检测
            After=network-online.target
            Wants=network-online.target

            [Service]
            Type=oneshot
            User={run_user}
            WorkingDirectory={project_dir}
            ExecStart={python} -m cert_watchdog --config {config} {extra_args}
            StandardOutput=journal
            StandardError=journal
            TimeoutStartSec=300

            [Install]
            WantedBy=multi-user.target
        """)
        units[f"{UNIT_NAME}.service"] = service

        # --- timer ---
        timer = dedent(f"""\
            [Unit]
            Description=Cert Watchdog 定时触发器

            [Timer]
            OnCalendar={schedule}
            Persistent=true
            RandomizedDelaySec=60

            [Install]
            WantedBy=timers.target
        """)
        units[f"{UNIT_NAME}.timer"] = timer

    elif mode == "exporter":
        # --- long-running exporter service ---
        service = dedent(f"""\
            [Unit]
            Description=Cert Watchdog Prometheus Exporter
            After=network-online.target
            Wants=network-online.target

            [Service]
            Type=simple
            User={run_user}
            WorkingDirectory={project_dir}
            ExecStart={python} -m cert_watchdog exporter --config {config} --port {exporter_port} --interval {exporter_interval}
            Restart=on-failure
            RestartSec=30
            StandardOutput=journal
            StandardError=journal

            [Install]
            WantedBy=multi-user.target
        """)
        units[f"{UNIT_NAME}-exporter.service"] = service

    return units


def generate_install_script(
    config_path: str = "config.yaml",
    schedule: str = "08:00",
    extra_args: str = "",
    mode: str = "oneshot",
    exporter_port: int = 9115,
    exporter_interval: int = 3600,
) -> str:
    """生成安装脚本（bash）。

    Args:
        config_path: 配置文件路径
        schedule: systemd timer 时间
        extra_args: 额外 CLI 参数
        mode: oneshot 或 exporter
        exporter_port: exporter 端口
        exporter_interval: exporter 间隔

    Returns:
        bash 脚本内容
    """
    units = generate_systemd_units(
        config_path=config_path,
        schedule=schedule,
        extra_args=extra_args,
        mode=mode,
        exporter_port=exporter_port,
        exporter_interval=exporter_interval,
    )

    install_cmds = []
    enable_cmds = []
    for filename, content in units.items():
        escaped = content.replace("'", "'\\''")
        install_cmds.append(f"cat > /etc/systemd/system/{filename} << 'UNIT_EOF'\n{content}UNIT_EOF")
        if filename.endswith(".timer"):
            enable_cmds.append(f"systemctl enable --now {filename}")
        elif mode == "exporter" and filename.endswith(".service"):
            enable_cmds.append(f"systemctl enable --now {filename}")

    install_block = "\n\n".join(install_cmds)
    enable_block = "\n".join(enable_cmds)

    if mode == "oneshot":
        uninstall_targets = f"systemctl disable --now {UNIT_NAME}.timer 2>/dev/null || true\n"
        uninstall_targets += f"rm -f /etc/systemd/system/{UNIT_NAME}.service /etc/systemd/system/{UNIT_NAME}.timer"
        status_cmd = f"systemctl list-timers {UNIT_NAME}.timer --no-pager"
    else:
        uninstall_targets = f"systemctl disable --now {UNIT_NAME}-exporter.service 2>/dev/null || true\n"
        uninstall_targets += f"rm -f /etc/systemd/system/{UNIT_NAME}-exporter.service"
        status_cmd = f"systemctl status {UNIT_NAME}-exporter.service --no-pager"

    script = dedent(f"""\
        #!/usr/bin/env bash
        # Cert Watchdog — 自动安装/卸载脚本
        # 生成时间: $(date -u +%Y-%m-%dT%H:%M:%SZ)
        set -euo pipefail

        ACTION="${{1:-install}}"
        BOLD='\\033[1m'
        GREEN='\\033[32m'
        RED='\\033[31m'
        RESET='\\033[0m'

        case "$ACTION" in
            install)
                echo -e "${{BOLD}}📦 安装 Cert Watchdog...{mode}${{RESET}}"

                {install_block}

                systemctl daemon-reload
                {enable_block}

                echo -e "${{GREEN}}✅ 安装完成${{RESET}}"
                echo ""
                {status_cmd}
                ;;

            uninstall)
                echo -e "${{BOLD}}🗑️  卸载 Cert Watchdog...${{RESET}}"

                {uninstall_targets}
                systemctl daemon-reload

                echo -e "${{GREEN}}✅ 已卸载${{RESET}}"
                ;;

            status)
                {status_cmd}
                ;;

            *)
                echo "用法: $0 {{install|uninstall|status}}"
                exit 1
                ;;
        esac
    """)

    return script


def install_crontab(entry: str) -> bool:
    """将 crontab 条目追加到当前用户的 crontab。

    检查是否已存在 cert-watchdog 条目，避免重复添加。

    Returns:
        是否成功
    """
    try:
        existing = subprocess.run(
            ["crontab", "-l"],
            capture_output=True,
            text=True,
        )
        current = existing.stdout if existing.returncode == 0 else ""
    except FileNotFoundError:
        logger.error("crontab 命令不可用")
        return False

    if "cert_watchdog" in current or "cert-watchdog" in current:
        logger.warning("crontab 中已存在 cert-watchdog 条目，跳过安装")
        print("⚠️  crontab 中已存在 cert-watchdog，使用 `crontab -e` 手动编辑")
        return False

    new_crontab = current.rstrip("\n") + "\n\n" + entry + "\n" if current.strip() else entry + "\n"

    proc = subprocess.run(
        ["crontab", "-"],
        input=new_crontab,
        capture_output=True,
        text=True,
    )

    if proc.returncode == 0:
        logger.info("crontab 安装成功")
        print("✅ crontab 条目已添加")
        return True
    else:
        logger.error("crontab 安装失败: %s", proc.stderr)
        return False


def uninstall_crontab() -> bool:
    """从当前用户的 crontab 中移除 cert-watchdog 条目。"""
    try:
        existing = subprocess.run(
            ["crontab", "-l"],
            capture_output=True,
            text=True,
        )
        if existing.returncode != 0:
            print("⚠️  当前无 crontab")
            return True
        current = existing.stdout
    except FileNotFoundError:
        logger.error("crontab 命令不可用")
        return False

    lines = current.splitlines()
    filtered = []
    skip_next = False
    for line in lines:
        if "Cert Watchdog" in line or "cert_watchdog" in line or "cert-watchdog" in line:
            skip_next = True
            continue
        if skip_next and line.strip() == "":
            skip_next = False
            continue
        skip_next = False
        filtered.append(line)

    new_crontab = "\n".join(filtered).strip() + "\n" if filtered else ""
    proc = subprocess.run(
        ["crontab", "-"],
        input=new_crontab,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        print("✅ crontab 条目已移除")
        return True
    else:
        logger.error("crontab 更新失败: %s", proc.stderr)
        return False
