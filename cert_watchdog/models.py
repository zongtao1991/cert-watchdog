"""数据模型 — 证书检测结果的统一表示。"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class CertCategory(str, Enum):
    """检测分类。"""
    TLS = "tls"
    K8S = "k8s"
    DOMAIN = "domain"


class AlertLevel(str, Enum):
    """告警级别（由高到低）。"""
    CRITICAL = "critical"   # 已过期
    URGENT = "urgent"       # 1-7 天
    WARNING = "warning"     # 8-14 天
    NOTICE = "notice"       # 15-30 天
    OK = "ok"               # >30 天

    @property
    def emoji(self) -> str:
        return {
            AlertLevel.CRITICAL: "🔴",
            AlertLevel.URGENT: "🟠",
            AlertLevel.WARNING: "🟡",
            AlertLevel.NOTICE: "🔵",
            AlertLevel.OK: "✅",
        }[self]

    @property
    def label(self) -> str:
        return {
            AlertLevel.CRITICAL: "已过期",
            AlertLevel.URGENT: "紧急",
            AlertLevel.WARNING: "警告",
            AlertLevel.NOTICE: "注意",
            AlertLevel.OK: "正常",
        }[self]

    @property
    def color(self) -> str:
        """飞书卡片颜色标识。"""
        return {
            AlertLevel.CRITICAL: "red",
            AlertLevel.URGENT: "orange",
            AlertLevel.WARNING: "yellow",
            AlertLevel.NOTICE: "blue",
            AlertLevel.OK: "green",
        }[self]

    @property
    def severity(self) -> int:
        """数值越大越严重，用于排序。"""
        return {
            AlertLevel.CRITICAL: 5,
            AlertLevel.URGENT: 4,
            AlertLevel.WARNING: 3,
            AlertLevel.NOTICE: 2,
            AlertLevel.OK: 1,
        }[self]


# 默认阈值
DEFAULT_THRESHOLDS = {
    "critical": 0,
    "urgent": 7,
    "warning": 14,
    "notice": 30,
}


def classify_alert(days_remaining: int, thresholds: Optional[dict] = None) -> AlertLevel:
    """根据剩余天数判断告警级别。"""
    t = thresholds or DEFAULT_THRESHOLDS
    if days_remaining <= t.get("critical", 0):
        return AlertLevel.CRITICAL
    elif days_remaining <= t.get("urgent", 7):
        return AlertLevel.URGENT
    elif days_remaining <= t.get("warning", 14):
        return AlertLevel.WARNING
    elif days_remaining <= t.get("notice", 30):
        return AlertLevel.NOTICE
    return AlertLevel.OK


@dataclass
class CheckResult:
    """单项检测结果。"""
    name: str
    category: CertCategory
    target: str                          # host:port / 文件路径 / 域名
    expire_at: Optional[_dt.datetime] = None
    days_remaining: Optional[int] = None
    level: AlertLevel = AlertLevel.OK
    error: Optional[str] = None          # 检测失败时的错误信息
    extra: dict = field(default_factory=dict)

    def compute_level(self, thresholds: Optional[dict] = None) -> None:
        """根据到期时间计算告警级别。"""
        if self.error:
            self.level = AlertLevel.CRITICAL
            self.days_remaining = None
            return
        if self.expire_at is None:
            self.level = AlertLevel.CRITICAL
            self.days_remaining = None
            return
        now = _dt.datetime.now(_dt.timezone.utc)
        expire_utc = self.expire_at if self.expire_at.tzinfo else self.expire_at.replace(tzinfo=_dt.timezone.utc)
        delta = expire_utc - now
        self.days_remaining = delta.days
        self.level = classify_alert(self.days_remaining, thresholds)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "category": self.category.value,
            "target": self.target,
            "expire_at": self.expire_at.isoformat() if self.expire_at else None,
            "days_remaining": self.days_remaining,
            "level": self.level.value,
            "level_label": self.level.label,
            "error": self.error,
            "extra": self.extra,
        }
