"""Kubernetes 证书到期检测。

支持三种方式：
  A. 解析 kubeconfig 文件中内嵌的 base64 证书
  B. 直接读取 PEM 文件路径
  C. 通过 kubectl 命令获取证书信息
"""

from __future__ import annotations

import base64
import datetime as _dt
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import CertCategory, CheckResult

logger = logging.getLogger(__name__)


def _parse_pem_bytes(pem_data: bytes, name: str, target: str) -> CheckResult:
    """解析 PEM 格式证书数据，返回最早到期的证书信息。"""
    result = CheckResult(name=name, category=CertCategory.K8S, target=target)
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding

        # PEM 文件可能包含证书链，取最早到期的
        certs = []
        # 分割多张证书
        pem_str = pem_data.decode("utf-8", errors="replace")
        cert_blocks = []
        current_block = []
        in_cert = False
        for line in pem_str.splitlines():
            if "BEGIN CERTIFICATE" in line:
                in_cert = True
                current_block = [line]
            elif "END CERTIFICATE" in line:
                current_block.append(line)
                cert_blocks.append("\n".join(current_block))
                in_cert = False
                current_block = []
            elif in_cert:
                current_block.append(line)

        if not cert_blocks:
            result.error = "未找到有效的 PEM 证书"
            result.compute_level()
            return result

        earliest_expire = None
        cert_info = {}
        for i, block in enumerate(cert_blocks):
            cert = x509.load_pem_x509_certificate(block.encode())
            expire = cert.not_valid_after_utc if hasattr(cert, 'not_valid_after_utc') else cert.not_valid_after.replace(tzinfo=_dt.timezone.utc)
            if earliest_expire is None or expire < earliest_expire:
                earliest_expire = expire
                cert_info = {
                    "issuer": cert.issuer.rfc4514_string(),
                    "subject": cert.subject.rfc4514_string(),
                    "serial": str(cert.serial_number),
                    "cert_index": i,
                    "total_certs": len(cert_blocks),
                }

        result.expire_at = earliest_expire
        result.extra = cert_info

    except Exception as e:
        result.error = f"证书解析失败: {e}"

    result.compute_level()
    return result


def check_pem_file(
    path: str,
    name: Optional[str] = None,
    thresholds: Optional[dict] = None,
) -> CheckResult:
    """检测单个 PEM 文件。"""
    resolved = os.path.expanduser(path)
    display_name = name or Path(resolved).name

    if not os.path.isfile(resolved):
        result = CheckResult(
            name=display_name,
            category=CertCategory.K8S,
            target=path,
            error=f"文件不存在: {resolved}",
        )
        result.compute_level(thresholds)
        return result

    try:
        with open(resolved, "rb") as f:
            pem_data = f.read()
    except PermissionError:
        result = CheckResult(
            name=display_name,
            category=CertCategory.K8S,
            target=path,
            error=f"权限不足: {resolved}",
        )
        result.compute_level(thresholds)
        return result

    r = _parse_pem_bytes(pem_data, display_name, path)
    r.compute_level(thresholds)
    return r


def check_kubeconfig(
    kubeconfig_path: str,
    cluster_name: str = "default",
    thresholds: Optional[dict] = None,
) -> List[CheckResult]:
    """解析 kubeconfig 中内嵌的证书。

    提取 clusters[].cluster.certificate-authority-data
    和 users[].user.client-certificate-data 中的 base64 证书。
    """
    import yaml

    resolved = os.path.expanduser(kubeconfig_path)
    results: List[CheckResult] = []

    if not os.path.isfile(resolved):
        results.append(CheckResult(
            name=f"{cluster_name}/kubeconfig",
            category=CertCategory.K8S,
            target=kubeconfig_path,
            error=f"kubeconfig 不存在: {resolved}",
        ))
        results[-1].compute_level(thresholds)
        return results

    try:
        with open(resolved, "r") as f:
            config = yaml.safe_load(f)
    except Exception as e:
        results.append(CheckResult(
            name=f"{cluster_name}/kubeconfig",
            category=CertCategory.K8S,
            target=kubeconfig_path,
            error=f"kubeconfig 解析失败: {e}",
        ))
        results[-1].compute_level(thresholds)
        return results

    if not isinstance(config, dict):
        results.append(CheckResult(
            name=f"{cluster_name}/kubeconfig",
            category=CertCategory.K8S,
            target=kubeconfig_path,
            error="kubeconfig 格式无效",
        ))
        results[-1].compute_level(thresholds)
        return results

    # 检测 cluster CA 证书
    for cluster_item in config.get("clusters", []):
        c = cluster_item.get("cluster", {})
        ca_data = c.get("certificate-authority-data")
        cname = cluster_item.get("name", "unknown")
        if ca_data:
            try:
                pem = base64.b64decode(ca_data)
                r = _parse_pem_bytes(pem, f"{cluster_name}/{cname}/CA", kubeconfig_path)
                r.compute_level(thresholds)
                results.append(r)
            except Exception as e:
                results.append(CheckResult(
                    name=f"{cluster_name}/{cname}/CA",
                    category=CertCategory.K8S,
                    target=kubeconfig_path,
                    error=f"CA 证书解码失败: {e}",
                ))
                results[-1].compute_level(thresholds)

        # 外部文件引用
        ca_file = c.get("certificate-authority")
        if ca_file:
            r = check_pem_file(ca_file, f"{cluster_name}/{cname}/CA-file", thresholds)
            results.append(r)

    # 检测 user 客户端证书
    for user_item in config.get("users", []):
        u = user_item.get("user", {})
        cert_data = u.get("client-certificate-data")
        uname = user_item.get("name", "unknown")
        if cert_data:
            try:
                pem = base64.b64decode(cert_data)
                r = _parse_pem_bytes(pem, f"{cluster_name}/{uname}/client-cert", kubeconfig_path)
                r.compute_level(thresholds)
                results.append(r)
            except Exception as e:
                results.append(CheckResult(
                    name=f"{cluster_name}/{uname}/client-cert",
                    category=CertCategory.K8S,
                    target=kubeconfig_path,
                    error=f"客户端证书解码失败: {e}",
                ))
                results[-1].compute_level(thresholds)

        cert_file = u.get("client-certificate")
        if cert_file:
            r = check_pem_file(cert_file, f"{cluster_name}/{uname}/client-cert-file", thresholds)
            results.append(r)

    if not results:
        results.append(CheckResult(
            name=f"{cluster_name}/kubeconfig",
            category=CertCategory.K8S,
            target=kubeconfig_path,
            error="kubeconfig 中未找到内嵌或引用的证书",
        ))
        results[-1].compute_level(thresholds)

    return results


def check_k8s_targets(
    clusters: List[Dict[str, Any]],
    thresholds: Optional[dict] = None,
) -> List[CheckResult]:
    """批量检测 K8s 集群证书。"""
    results: List[CheckResult] = []

    for cluster in clusters:
        cluster_name = cluster.get("name", "default")
        logger.info("检测 K8s 集群: %s", cluster_name)

        # kubeconfig 方式
        kubeconfig = cluster.get("kubeconfig")
        if kubeconfig:
            logger.info("  解析 kubeconfig: %s", kubeconfig)
            results.extend(check_kubeconfig(kubeconfig, cluster_name, thresholds))

        # PEM 文件列表
        pem_files = cluster.get("pem_files", [])
        for pf in pem_files:
            path = pf.get("path", "")
            name = pf.get("name")
            if not path:
                continue
            display = f"{cluster_name}/{name}" if name else f"{cluster_name}/{Path(path).name}"
            logger.info("  检测 PEM: %s", display)
            r = check_pem_file(path, display, thresholds)
            results.append(r)

    return results
