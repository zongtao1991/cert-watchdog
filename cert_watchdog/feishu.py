"""飞书 Webhook 推送 — 互动卡片消息。

支持签名校验、分类展示、分级颜色标签。
超长消息自动分批发送。
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import logging
import time
from typing import Dict, List, Optional

import requests

from .models import AlertLevel, CertCategory, CheckResult

logger = logging.getLogger(__name__)

# 飞书单条消息内容上限（近似，留余量）
MAX_CARD_ELEMENTS = 50


def _gen_sign(timestamp: str, secret: str) -> str:
    """生成飞书签名。"""
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    import base64
    return base64.b64encode(hmac_code).decode("utf-8")


def _build_card(
    results: List[CheckResult],
    title: str = "🔐 证书到期预警报告",
    batch_info: str = "",
) -> dict:
    """构建飞书互动卡片消息体。"""
    now = _dt.datetime.now(_dt.timezone.utc)
    date_str = now.strftime("%Y-%m-%d %H:%M UTC")

    # 按分类分组
    grouped: Dict[CertCategory, List[CheckResult]] = {}
    for r in results:
        grouped.setdefault(r.category, []).append(r)

    category_labels = {
        CertCategory.TLS: "🌐 HTTPS/TLS 证书",
        CertCategory.K8S: "☸️ Kubernetes 证书",
        CertCategory.DOMAIN: "🏷️ 域名到期",
    }

    elements = []

    # 标题下方时间行
    elements.append({
        "tag": "markdown",
        "content": f"**检测时间:** {date_str}{batch_info}",
    })
    elements.append({"tag": "hr"})

    for cat in [CertCategory.K8S, CertCategory.TLS, CertCategory.DOMAIN]:
        items = grouped.get(cat)
        if not items:
            continue

        # 分类标题
        elements.append({
            "tag": "markdown",
            "content": f"**{category_labels[cat]}**",
        })

        # 按严重程度排序（严重在前）
        items.sort(key=lambda x: x.level.severity, reverse=True)

        for item in items:
            if item.error:
                line = f"{item.level.emoji} **{item.name}** `{item.target}`\n❌ 错误: {item.error}"
            else:
                expire_str = item.expire_at.strftime("%Y-%m-%d") if item.expire_at else "未知"
                days_str = f"{item.days_remaining}天" if item.days_remaining is not None else "N/A"
                line = f"{item.level.emoji} **{item.name}** `{item.target}`\n📅 到期: {expire_str} | ⏳ 剩余: {days_str} | 状态: {item.level.label}"
            elements.append({
                "tag": "markdown",
                "content": line,
            })

        elements.append({"tag": "hr"})

    # 底部统计
    total = len(results)
    abnormal = sum(1 for r in results if r.level.severity >= AlertLevel.WARNING.severity)
    earliest = min(
        (r for r in results if r.expire_at is not None),
        key=lambda x: x.expire_at,
        default=None,
    )
    earliest_str = (
        f"{earliest.name} ({earliest.expire_at.strftime('%Y-%m-%d')})"
        if earliest and earliest.expire_at
        else "N/A"
    )

    elements.append({
        "tag": "markdown",
        "content": f"📊 **总计:** {total} 项 | **异常:** {abnormal} 项 | **最近到期:** {earliest_str}",
    })

    header_color = "red"
    if abnormal == 0:
        header_color = "green"
    elif any(r.level == AlertLevel.CRITICAL for r in results):
        header_color = "red"
    elif any(r.level == AlertLevel.URGENT for r in results):
        header_color = "orange"
    else:
        header_color = "yellow"

    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"{title} — {now.strftime('%Y-%m-%d')}"},
            "template": header_color,
        },
        "elements": elements,
    }

    return card


def send_feishu_alert(
    results: List[CheckResult],
    webhook_url: str,
    secret: str = "",
    min_level: str = "warning",
) -> bool:
    """发送飞书告警卡片。

    Args:
        results: 检测结果列表
        webhook_url: 飞书 Webhook URL
        secret: 签名密钥（可选）
        min_level: 最低推送级别

    Returns:
        是否发送成功
    """
    if not webhook_url:
        logger.warning("飞书 Webhook URL 未配置，跳过推送")
        return False

    # 过滤达到最低告警级别的结果
    level_map = {lv.value: lv for lv in AlertLevel}
    min_lv = level_map.get(min_level, AlertLevel.WARNING)

    filtered = [r for r in results if r.level.severity >= min_lv.severity]

    if not filtered:
        logger.info("无达到 %s 级别的告警，跳过飞书推送", min_level)
        return True

    # 分批（如果项目太多）
    batches = []
    if len(filtered) <= MAX_CARD_ELEMENTS // 3:
        batches.append(filtered)
    else:
        batch_size = MAX_CARD_ELEMENTS // 3
        for i in range(0, len(filtered), batch_size):
            batches.append(filtered[i:i + batch_size])

    success = True
    for idx, batch in enumerate(batches):
        batch_info = f" (第 {idx + 1}/{len(batches)} 批)" if len(batches) > 1 else ""
        card = _build_card(batch, batch_info=batch_info)

        payload: dict = {
            "msg_type": "interactive",
            "card": card,
        }

        # 签名
        if secret:
            timestamp = str(int(time.time()))
            sign = _gen_sign(timestamp, secret)
            payload["timestamp"] = timestamp
            payload["sign"] = sign

        try:
            resp = requests.post(
                webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=15,
            )
            resp_data = resp.json()
            if resp_data.get("code", -1) != 0 and resp_data.get("StatusCode", -1) != 0:
                # 飞书成功时 code=0 或 StatusCode=0
                if resp_data.get("code") == 0 or resp_data.get("StatusCode") == 0 or resp.status_code == 200:
                    logger.info("飞书推送成功 (batch %d/%d)", idx + 1, len(batches))
                else:
                    logger.error("飞书推送失败: %s", resp_data)
                    success = False
            else:
                logger.info("飞书推送成功 (batch %d/%d)", idx + 1, len(batches))
        except Exception as e:
            logger.error("飞书推送异常: %s", e)
            success = False

        # 多批之间延迟
        if idx < len(batches) - 1:
            time.sleep(1)

    return success
