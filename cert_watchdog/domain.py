"""域名到期检测 — WHOIS 查询。

使用 python-whois 库查询域名注册到期日期。
处理 WHOIS 限流（查询间隔 1-2s）。
"""

from __future__ import annotations

import datetime as _dt
import logging
import time
from typing import Any, Dict, List, Optional

from .models import CertCategory, CheckResult

logger = logging.getLogger(__name__)

# WHOIS 查询间隔（秒），防限流
WHOIS_DELAY = 1.5


def check_domain_expiry(
    domain: str,
    name: Optional[str] = None,
    thresholds: Optional[dict] = None,
) -> CheckResult:
    """检测单个域名的注册到期日期。

    Args:
        domain: 域名（如 example.com）
        name: 展示名称
        thresholds: 告警阈值

    Returns:
        CheckResult
    """
    display_name = name or domain
    result = CheckResult(name=display_name, category=CertCategory.DOMAIN, target=domain)

    try:
        import whois

        w = whois.whois(domain)

        if w is None or w.get("domain_name") is None:
            result.error = f"WHOIS 查询无结果（域名可能未注册）"
            result.compute_level(thresholds)
            return result

        expiration = w.get("expiration_date")

        if expiration is None:
            result.error = "WHOIS 未返回到期日期"
            result.compute_level(thresholds)
            return result

        # 有时返回列表（多条记录），取最早的
        if isinstance(expiration, list):
            expiration = min(expiration)

        if isinstance(expiration, _dt.datetime):
            if expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=_dt.timezone.utc)
        elif isinstance(expiration, str):
            # 尝试解析字符串日期
            for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    expiration = _dt.datetime.strptime(expiration, fmt).replace(tzinfo=_dt.timezone.utc)
                    break
                except ValueError:
                    continue
            else:
                result.error = f"无法解析到期日期: {expiration}"
                result.compute_level(thresholds)
                return result
        else:
            result.error = f"未知的日期类型: {type(expiration)}"
            result.compute_level(thresholds)
            return result

        result.expire_at = expiration

        # 提取额外信息
        registrar = w.get("registrar")
        creation = w.get("creation_date")
        if isinstance(creation, list):
            creation = creation[0]
        name_servers = w.get("name_servers")
        if isinstance(name_servers, list):
            name_servers = [ns.lower() for ns in name_servers[:4]]  # 最多显示 4 个

        result.extra = {
            k: v for k, v in {
                "registrar": registrar,
                "creation_date": creation.isoformat() if isinstance(creation, _dt.datetime) else str(creation) if creation else None,
                "name_servers": name_servers,
            }.items() if v is not None
        }

    except Exception as e:
        result.error = f"WHOIS 查询失败: {e}"

    result.compute_level(thresholds)
    return result


def check_domain_targets(
    targets: List[Dict[str, Any]],
    thresholds: Optional[dict] = None,
) -> List[CheckResult]:
    """批量检测域名到期，查询间自动加延时防限流。"""
    results: List[CheckResult] = []

    for i, t in enumerate(targets):
        domain = t.get("domain", "")
        name = t.get("name")
        if not domain:
            logger.warning("跳过空域名")
            continue

        logger.info("检测域名: %s (%s)", domain, name or domain)
        r = check_domain_expiry(domain, name, thresholds)
        results.append(r)

        # 限流延时（最后一个不用等）
        if i < len(targets) - 1:
            time.sleep(WHOIS_DELAY)

    return results
