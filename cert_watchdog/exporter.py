"""Prometheus exporter — 暴露证书到期指标供 Grafana/Prometheus 监控。

两种运行模式:
  1. HTTP Server — 长驻进程，Prometheus 周期性抓取 /metrics
  2. Textfile — 一次性写入 .prom 文件，配合 node_exporter textfile collector

无需额外依赖，使用标准库 http.server 实现。
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import List, Optional

from .checker import run_checks
from .models import AlertLevel, CertCategory, CheckResult

logger = logging.getLogger(__name__)

METRIC_PREFIX = "certwatch"


def _sanitize_label(value: str) -> str:
    """清理 Prometheus label 值中的特殊字符。"""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "")


def _format_labels(r: CheckResult) -> str:
    """格式化单条检测结果的 label 集合。"""
    name = _sanitize_label(r.name)
    category = r.category.value
    target = _sanitize_label(r.target)
    level = r.level.value
    return f'name="{name}",category="{category}",target="{target}",level="{level}"'


def results_to_metrics(
    results: List[CheckResult],
    duration: float,
    timestamp: float,
) -> str:
    """将检测结果转换为 Prometheus exposition 格式文本。

    指标说明:
      certwatch_expiry_days          — 距到期的天数（-1 表示检测失败）
      certwatch_expired              — 是否已过期（1=已过期/错误, 0=正常）
      certwatch_alert_level          — 告警级别数值（1=OK ~ 5=CRITICAL）
      certwatch_check_error          — 检测是否出错（1=出错, 0=正常）
      certwatch_total                — 按告警级别统计的证书总数
      certwatch_check_duration_seconds — 本轮检测耗时
      certwatch_last_check_timestamp_seconds — 最近检测的 UNIX 时间戳
      certwatch_monitored_total      — 监控目标总数
    """
    lines: List[str] = []

    # --- 每目标指标 ---

    lines.append(f"# HELP {METRIC_PREFIX}_expiry_days Days until certificate or domain expires (-1 if error)")
    lines.append(f"# TYPE {METRIC_PREFIX}_expiry_days gauge")
    for r in results:
        labels = _format_labels(r)
        value = r.days_remaining if r.days_remaining is not None else -1
        lines.append(f"{METRIC_PREFIX}_expiry_days{{{labels}}} {value}")

    lines.append(f"# HELP {METRIC_PREFIX}_expired Whether the certificate or domain is expired (1=yes)")
    lines.append(f"# TYPE {METRIC_PREFIX}_expired gauge")
    for r in results:
        labels = _format_labels(r)
        expired = 1 if (r.days_remaining is not None and r.days_remaining <= 0) or r.error else 0
        lines.append(f"{METRIC_PREFIX}_expired{{{labels}}} {expired}")

    lines.append(f"# HELP {METRIC_PREFIX}_alert_level Alert severity level (1=OK, 2=NOTICE, 3=WARNING, 4=URGENT, 5=CRITICAL)")
    lines.append(f"# TYPE {METRIC_PREFIX}_alert_level gauge")
    for r in results:
        labels = _format_labels(r)
        lines.append(f"{METRIC_PREFIX}_alert_level{{{labels}}} {r.level.severity}")

    lines.append(f"# HELP {METRIC_PREFIX}_check_error Whether the check encountered an error (1=error)")
    lines.append(f"# TYPE {METRIC_PREFIX}_check_error gauge")
    for r in results:
        labels = _format_labels(r)
        lines.append(f"{METRIC_PREFIX}_check_error{{{labels}}} {1 if r.error else 0}")

    # --- 汇总指标 ---

    lines.append(f"# HELP {METRIC_PREFIX}_total Total certificates grouped by alert level")
    lines.append(f"# TYPE {METRIC_PREFIX}_total gauge")
    level_counts: dict[AlertLevel, int] = {}
    for r in results:
        level_counts[r.level] = level_counts.get(r.level, 0) + 1
    for level in AlertLevel:
        count = level_counts.get(level, 0)
        lines.append(f'{METRIC_PREFIX}_total{{level="{level.value}"}} {count}')

    lines.append(f"# HELP {METRIC_PREFIX}_check_duration_seconds Duration of the last check run in seconds")
    lines.append(f"# TYPE {METRIC_PREFIX}_check_duration_seconds gauge")
    lines.append(f"{METRIC_PREFIX}_check_duration_seconds {duration:.3f}")

    lines.append(f"# HELP {METRIC_PREFIX}_last_check_timestamp_seconds Unix timestamp of the last check run")
    lines.append(f"# TYPE {METRIC_PREFIX}_last_check_timestamp_seconds gauge")
    lines.append(f"{METRIC_PREFIX}_last_check_timestamp_seconds {timestamp:.0f}")

    lines.append(f"# HELP {METRIC_PREFIX}_monitored_total Total number of monitored targets")
    lines.append(f"# TYPE {METRIC_PREFIX}_monitored_total gauge")
    lines.append(f"{METRIC_PREFIX}_monitored_total {len(results)}")

    return "\n".join(lines) + "\n"


class CertWatchdogExporter:
    """Prometheus exporter 核心类。

    后台线程周期性执行证书检测，HTTP server 在 /metrics 端点暴露缓存结果。
    Prometheus 抓取时直接读缓存，不会触发重复检测。
    """

    def __init__(
        self,
        config: dict,
        check_types: Optional[List[str]] = None,
        interval: int = 3600,
    ):
        """初始化 exporter。

        Args:
            config: 解析后的配置字典
            check_types: 限定检测类型 (tls/k8s/domain)
            interval: 检测间隔秒数（默认 3600 = 1 小时）
        """
        self.config = config
        self.check_types = check_types
        self.interval = interval
        self._metrics_text: str = ""
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._server: Optional[HTTPServer] = None

    def _run_checks(self) -> None:
        """执行一轮检测并更新缓存的 metrics 文本。"""
        logger.info("Exporter: 开始检测...")
        start = time.time()
        try:
            results = run_checks(self.config, self.check_types)
            duration = time.time() - start
            timestamp = time.time()
            text = results_to_metrics(results, duration, timestamp)
            with self._lock:
                self._metrics_text = text
            logger.info(
                "Exporter: 检测完成 — %d 项，耗时 %.1fs",
                len(results),
                duration,
            )
        except Exception:
            logger.exception("Exporter: 检测失败")

    def _background_loop(self) -> None:
        """后台周期性检测循环。"""
        while not self._stop_event.is_set():
            self._run_checks()
            self._stop_event.wait(self.interval)

    def get_metrics(self) -> str:
        """获取当前缓存的 metrics 文本（线程安全）。"""
        with self._lock:
            return self._metrics_text

    def start(self, port: int = 9115) -> None:
        """启动 exporter（阻塞）。

        1. 立即执行一次检测
        2. 启动后台检测线程
        3. 启动 HTTP server（阻塞在此）

        Args:
            port: HTTP 监听端口
        """
        # 首次检测
        self._run_checks()

        # 后台线程
        bg = threading.Thread(target=self._background_loop, daemon=True, name="certwatch-bg")
        bg.start()

        # HTTP server
        self._serve_http(port)

    def _serve_http(self, port: int) -> None:
        """启动 HTTP server 提供 /metrics、/health 端点。"""
        exporter = self

        class MetricsHandler(BaseHTTPRequestHandler):
            """处理 Prometheus 抓取请求。"""

            def do_GET(self) -> None:  # noqa: N802
                if self.path in ("/metrics", "/"):
                    body = exporter.get_metrics().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/health":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"ok\n")
                else:
                    self.send_error(404)

            def log_message(self, format: str, *args: object) -> None:
                logger.debug("HTTP %s", format % args)

        self._server = HTTPServer(("0.0.0.0", port), MetricsHandler)
        logger.info(
            "Exporter 已启动: http://0.0.0.0:%d/metrics  (检测间隔 %ds)",
            port,
            self.interval,
        )
        print(f"🔭 Prometheus exporter 运行中: http://0.0.0.0:{port}/metrics")
        print(f"   检测间隔: {self.interval}s | Ctrl+C 停止")

        try:
            self._server.serve_forever()
        except KeyboardInterrupt:
            logger.info("Exporter 收到中断信号，正在停止...")
        finally:
            self.stop()

    def stop(self) -> None:
        """停止 exporter。"""
        self._stop_event.set()
        if self._server:
            self._server.server_close()


def write_textfile(
    config: dict,
    output_path: str,
    check_types: Optional[List[str]] = None,
) -> None:
    """一次性检测并写入 .prom 文件。

    配合 node_exporter --collector.textfile.directory 使用。
    采用原子写入（先写临时文件再 rename），避免 Prometheus 读到半写文件。

    Args:
        config: 配置字典
        output_path: 输出文件路径（推荐 .prom 后缀）
        check_types: 限定检测类型
    """
    logger.info("Textfile 模式: 开始检测...")
    start = time.time()
    results = run_checks(config, check_types)
    duration = time.time() - start
    timestamp = time.time()

    text = results_to_metrics(results, duration, timestamp)

    # 原子写入
    dir_name = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(dir_name, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=dir_name, suffix=".prom.tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.rename(tmp_path, output_path)
        logger.info("Textfile 写入完成: %s (%d 项, %.1fs)", output_path, len(results), duration)
        print(f"✅ Metrics 已写入: {output_path} ({len(results)} 项)")
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
