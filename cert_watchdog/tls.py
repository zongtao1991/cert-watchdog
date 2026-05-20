"""TLS/HTTPS 证书到期检测。

通过 SSL socket 连接目标 host:port，解析证书的 notAfter 字段。
支持 SNI，处理自签名证书（不校验信任链，只读到期时间）。
"""

from __future__ import annotations

import datetime as _dt
import logging
import socket
import ssl
from typing import Any, Dict, List, Optional

from .models import CertCategory, CheckResult

logger = logging.getLogger(__name__)


def check_tls_cert(
    host: str,
    port: int = 443,
    name: Optional[str] = None,
    timeout: int = 10,
    thresholds: Optional[dict] = None,
) -> CheckResult:
    """检测单个 TLS 目标的证书到期时间。

    Args:
        host: 目标主机名或 IP
        port: 端口号（默认 443）
        name: 展示名称（默认使用 host:port）
        timeout: 连接超时秒数
        thresholds: 告警阈值

    Returns:
        CheckResult 包含证书到期信息
    """
    display_name = name or f"{host}:{port}"
    target = f"{host}:{port}"
    result = CheckResult(name=display_name, category=CertCategory.TLS, target=target)

    try:
        # 创建不校验信任链的 SSL 上下文（只为读到期时间）
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert_bin = ssock.getpeercert(binary_form=True)

        if cert_bin is None:
            result.error = "无法获取证书（服务端未返回证书）"
            result.compute_level(thresholds)
            return result

        # 使用 cryptography 解析证书以获取精确的到期时间
        from cryptography import x509

        cert = x509.load_der_x509_certificate(cert_bin)
        expire_at = cert.not_valid_after_utc if hasattr(cert, 'not_valid_after_utc') else cert.not_valid_after.replace(tzinfo=_dt.timezone.utc)
        not_before = cert.not_valid_before_utc if hasattr(cert, 'not_valid_before_utc') else cert.not_valid_before.replace(tzinfo=_dt.timezone.utc)

        result.expire_at = expire_at
        result.extra = {
            "issuer": cert.issuer.rfc4514_string(),
            "subject": cert.subject.rfc4514_string(),
            "serial": str(cert.serial_number),
            "not_before": not_before.isoformat(),
        }

        # 尝试获取 SAN
        try:
            san_ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            result.extra["san"] = san_ext.value.get_values_for_type(x509.DNSName)
        except x509.ExtensionNotFound:
            pass

    except socket.timeout:
        result.error = f"连接超时（{timeout}s）"
    except ConnectionRefusedError:
        result.error = "连接被拒绝"
    except ConnectionResetError:
        result.error = "连接被重置"
    except OSError as e:
        result.error = f"网络错误: {e}"
    except Exception as e:
        result.error = f"检测失败: {e}"

    result.compute_level(thresholds)
    return result


def check_tls_targets(
    targets: List[Dict[str, Any]],
    timeout: int = 10,
    thresholds: Optional[dict] = None,
) -> List[CheckResult]:
    """批量检测 TLS 目标。

    Args:
        targets: 目标列表，每项包含 host, port(可选), name(可选)
        timeout: 全局超时
        thresholds: 告警阈值

    Returns:
        CheckResult 列表
    """
    results = []
    for t in targets:
        host = t.get("host", "")
        port = t.get("port", 443)
        name = t.get("name")
        if not host:
            logger.warning("跳过空 host 的 TLS 目标")
            continue
        logger.info("检测 TLS: %s:%s (%s)", host, port, name or host)
        r = check_tls_cert(host, port, name, timeout, thresholds)
        results.append(r)
    return results
