"""数据存储模块 — 基于 SQLite 的检测历史、推送日志、配置版本管理。

提供以下功能：
1. 检测历史记录存储和查询
2. 飞书推送日志记录
3. 配置版本管理
"""

from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .models import AlertLevel, CertCategory


DB_PATH = Path(__file__).parent.parent / "data" / "cert_watchdog.db"


@dataclass
class CheckHistory:
    """单次检测的历史记录。"""
    id: Optional[int]
    check_time: _dt.datetime
    category: str
    name: str
    target: str
    expire_at: Optional[_dt.datetime]
    days_remaining: Optional[int]
    level: str
    error: Optional[str]
    extra: Optional[str]


@dataclass
class PushLog:
    """飞书推送日志记录。"""
    id: Optional[int]
    push_time: _dt.datetime
    success: bool
    total_items: int
    pushed_items: int
    error_message: Optional[str]
    min_level: str


@dataclass
class ConfigVersion:
    """配置版本记录。"""
    id: Optional[int]
    version_time: _dt.datetime
    config_content: str
    comment: Optional[str]


class Database:
    """SQLite 数据库管理器。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._ensure_db_dir()
        self._init_tables()

    def _ensure_db_dir(self) -> None:
        """确保数据库目录存在。"""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        """获取数据库连接（上下文管理器）。"""
        conn = sqlite3.connect(self.db_path, detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_tables(self) -> None:
        """初始化数据库表。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # 检测历史表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS check_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    check_time TIMESTAMP NOT NULL,
                    category TEXT NOT NULL,
                    name TEXT NOT NULL,
                    target TEXT NOT NULL,
                    expire_at TIMESTAMP,
                    days_remaining INTEGER,
                    level TEXT NOT NULL,
                    error TEXT,
                    extra TEXT
                )
            """)

            # 检测历史索引
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_check_history_time 
                ON check_history(check_time)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_check_history_name 
                ON check_history(name, check_time)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_check_history_level 
                ON check_history(level)
            """)

            # 推送日志表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS push_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    push_time TIMESTAMP NOT NULL,
                    success INTEGER NOT NULL,
                    total_items INTEGER NOT NULL,
                    pushed_items INTEGER NOT NULL,
                    error_message TEXT,
                    min_level TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_push_log_time 
                ON push_log(push_time)
            """)

            # 配置版本表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS config_version (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version_time TIMESTAMP NOT NULL,
                    config_content TEXT NOT NULL,
                    comment TEXT
                )
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_config_version_time 
                ON config_version(version_time)
            """)

            conn.commit()

    # ========== 检测历史相关 ==========

    def save_check_result(self, result: Any, check_time: _dt.datetime = None) -> int:
        """保存单个检测结果到历史记录。

        Args:
            result: CheckResult 对象
            check_time: 检测时间（默认当前时间）

        Returns:
            记录 ID
        """
        check_time = check_time or _dt.datetime.now(_dt.timezone.utc)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO check_history 
                (check_time, category, name, target, expire_at, days_remaining, level, error, extra)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                check_time,
                result.category.value,
                result.name,
                result.target,
                result.expire_at,
                result.days_remaining,
                result.level.value,
                result.error,
                json.dumps(result.extra, ensure_ascii=False) if result.extra else None
            ))
            conn.commit()
            return cursor.lastrowid

    def save_check_results_batch(self, results: List[Any], check_time: _dt.datetime = None) -> int:
        """批量保存检测结果。

        Args:
            results: CheckResult 列表
            check_time: 检测时间

        Returns:
            保存的记录数量
        """
        check_time = check_time or _dt.datetime.now(_dt.timezone.utc)
        count = 0

        with self._get_connection() as conn:
            cursor = conn.cursor()
            for result in results:
                cursor.execute("""
                    INSERT INTO check_history 
                    (check_time, category, name, target, expire_at, days_remaining, level, error, extra)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    check_time,
                    result.category.value,
                    result.name,
                    result.target,
                    result.expire_at,
                    result.days_remaining,
                    result.level.value,
                    result.error,
                    json.dumps(result.extra, ensure_ascii=False) if result.extra else None
                ))
                count += 1
            conn.commit()

        return count

    def get_check_history(
        self,
        limit: int = 100,
        offset: int = 0,
        name: str = None,
        category: str = None,
        level: str = None,
        start_time: _dt.datetime = None,
        end_time: _dt.datetime = None,
    ) -> List[CheckHistory]:
        """查询检测历史记录。

        Args:
            limit: 返回条数限制
            offset: 偏移量
            name: 按名称过滤（模糊匹配）
            category: 按分类过滤
            level: 按级别过滤
            start_time: 开始时间
            end_time: 结束时间

        Returns:
            CheckHistory 列表
        """
        conditions = []
        params = []

        if name:
            conditions.append("name LIKE ?")
            params.append(f"%{name}%")
        if category:
            conditions.append("category = ?")
            params.append(category)
        if level:
            conditions.append("level = ?")
            params.append(level)
        if start_time:
            conditions.append("check_time >= ?")
            params.append(start_time)
        if end_time:
            conditions.append("check_time <= ?")
            params.append(end_time)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        query = f"""
            SELECT id, check_time, category, name, target, expire_at, days_remaining, level, error, extra
            FROM check_history
            WHERE {where_clause}
            ORDER BY check_time DESC
            LIMIT ? OFFSET ?
        """

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params + [limit, offset])
            rows = cursor.fetchall()

        return [
            CheckHistory(
                id=row["id"],
                check_time=row["check_time"],
                category=row["category"],
                name=row["name"],
                target=row["target"],
                expire_at=row["expire_at"],
                days_remaining=row["days_remaining"],
                level=row["level"],
                error=row["error"],
                extra=row["extra"],
            )
            for row in rows
        ]

    def get_check_history_count(
        self,
        name: str = None,
        category: str = None,
        level: str = None,
        start_time: _dt.datetime = None,
        end_time: _dt.datetime = None,
    ) -> int:
        """获取检测历史记录总数。

        参数同上，返回符合条件的记录数。
        """
        conditions = []
        params = []

        if name:
            conditions.append("name LIKE ?")
            params.append(f"%{name}%")
        if category:
            conditions.append("category = ?")
            params.append(category)
        if level:
            conditions.append("level = ?")
            params.append(level)
        if start_time:
            conditions.append("check_time >= ?")
            params.append(start_time)
        if end_time:
            conditions.append("check_time <= ?")
            params.append(end_time)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        query = f"SELECT COUNT(*) FROM check_history WHERE {where_clause}"

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            return cursor.fetchone()[0]

    def get_latest_check_by_name(self, name: str) -> Optional[CheckHistory]:
        """获取指定名称的最新检测记录。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, check_time, category, name, target, expire_at, days_remaining, level, error, extra
                FROM check_history
                WHERE name = ?
                ORDER BY check_time DESC
                LIMIT 1
            """, (name,))
            row = cursor.fetchone()

        if not row:
            return None

        return CheckHistory(
            id=row["id"],
            check_time=row["check_time"],
            category=row["category"],
            name=row["name"],
            target=row["target"],
            expire_at=row["expire_at"],
            days_remaining=row["days_remaining"],
            level=row["level"],
            error=row["error"],
            extra=row["extra"],
        )

    def get_unique_targets(self) -> List[Dict[str, Any]]:
        """获取所有唯一的监控目标（去重）。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT name, category, target
                FROM check_history
                ORDER BY category, name
            """)
            rows = cursor.fetchall()

        return [
            {
                "name": row["name"],
                "category": row["category"],
                "target": row["target"],
            }
            for row in rows
        ]

    def get_statistics(
        self,
        start_time: _dt.datetime = None,
        end_time: _dt.datetime = None,
    ) -> Dict[str, Any]:
        """获取统计信息。

        Returns:
            包含各类统计数据的字典
        """
        conditions = []
        params = []

        if start_time:
            conditions.append("check_time >= ?")
            params.append(start_time)
        if end_time:
            conditions.append("check_time <= ?")
            params.append(end_time)

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        with self._get_connection() as conn:
            cursor = conn.cursor()

            # 按级别统计
            cursor.execute(f"""
                SELECT level, COUNT(*) as cnt
                FROM check_history
                WHERE {where_clause}
                GROUP BY level
            """, params)
            level_stats = {row["level"]: row["cnt"] for row in cursor.fetchall()}

            # 按分类统计
            cursor.execute(f"""
                SELECT category, COUNT(*) as cnt
                FROM check_history
                WHERE {where_clause}
                GROUP BY category
            """, params)
            category_stats = {row["category"]: row["cnt"] for row in cursor.fetchall()}

            # 总记录数
            cursor.execute(f"SELECT COUNT(*) FROM check_history WHERE {where_clause}", params)
            total = cursor.fetchone()[0]

            # 最近检测时间
            cursor.execute(f"SELECT MAX(check_time) FROM check_history WHERE {where_clause}", params)
            latest_time = cursor.fetchone()[0]

        return {
            "total_records": total,
            "level_stats": level_stats,
            "category_stats": category_stats,
            "latest_check_time": latest_time,
        }

    # ========== 推送日志相关 ==========

    def save_push_log(
        self,
        success: bool,
        total_items: int,
        pushed_items: int,
        min_level: str,
        error_message: str = None,
        push_time: _dt.datetime = None,
    ) -> int:
        """保存推送日志。

        Args:
            success: 是否推送成功
            total_items: 总检测项数
            pushed_items: 实际推送项数
            min_level: 最低推送级别
            error_message: 错误信息（失败时）
            push_time: 推送时间

        Returns:
            记录 ID
        """
        push_time = push_time or _dt.datetime.now(_dt.timezone.utc)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO push_log 
                (push_time, success, total_items, pushed_items, error_message, min_level)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                push_time,
                1 if success else 0,
                total_items,
                pushed_items,
                error_message,
                min_level,
            ))
            conn.commit()
            return cursor.lastrowid

    def get_push_logs(
        self,
        limit: int = 50,
        offset: int = 0,
        success: bool = None,
    ) -> List[PushLog]:
        """获取推送日志列表。"""
        conditions = ["1=1"]
        params = []

        if success is not None:
            conditions.append("success = ?")
            params.append(1 if success else 0)

        where_clause = " AND ".join(conditions)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
                SELECT id, push_time, success, total_items, pushed_items, error_message, min_level
                FROM push_log
                WHERE {where_clause}
                ORDER BY push_time DESC
                LIMIT ? OFFSET ?
            """, params + [limit, offset])
            rows = cursor.fetchall()

        return [
            PushLog(
                id=row["id"],
                push_time=row["push_time"],
                success=bool(row["success"]),
                total_items=row["total_items"],
                pushed_items=row["pushed_items"],
                error_message=row["error_message"],
                min_level=row["min_level"],
            )
            for row in rows
        ]

    def get_push_log_count(self, success: bool = None) -> int:
        """获取推送日志总数。"""
        conditions = ["1=1"]
        params = []

        if success is not None:
            conditions.append("success = ?")
            params.append(1 if success else 0)

        where_clause = " AND ".join(conditions)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT COUNT(*) FROM push_log WHERE {where_clause}", params)
            return cursor.fetchone()[0]

    # ========== 配置版本相关 ==========

    def save_config_version(
        self,
        config_content: str,
        comment: str = None,
        version_time: _dt.datetime = None,
    ) -> int:
        """保存配置版本。

        Args:
            config_content: 配置内容（YAML 字符串）
            comment: 版本注释
            version_time: 版本时间

        Returns:
            版本 ID
        """
        version_time = version_time or _dt.datetime.now(_dt.timezone.utc)

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO config_version 
                (version_time, config_content, comment)
                VALUES (?, ?, ?)
            """, (version_time, config_content, comment))
            conn.commit()
            return cursor.lastrowid

    def get_config_versions(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> List[ConfigVersion]:
        """获取配置版本列表。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, version_time, config_content, comment
                FROM config_version
                ORDER BY version_time DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
            rows = cursor.fetchall()

        return [
            ConfigVersion(
                id=row["id"],
                version_time=row["version_time"],
                config_content=row["config_content"],
                comment=row["comment"],
            )
            for row in rows
        ]

    def get_config_version_by_id(self, version_id: int) -> Optional[ConfigVersion]:
        """根据 ID 获取配置版本。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, version_time, config_content, comment
                FROM config_version
                WHERE id = ?
            """, (version_id,))
            row = cursor.fetchone()

        if not row:
            return None

        return ConfigVersion(
            id=row["id"],
            version_time=row["version_time"],
            config_content=row["config_content"],
            comment=row["comment"],
        )

    def get_latest_config_version(self) -> Optional[ConfigVersion]:
        """获取最新的配置版本。"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, version_time, config_content, comment
                FROM config_version
                ORDER BY version_time DESC
                LIMIT 1
            """)
            row = cursor.fetchone()

        if not row:
            return None

        return ConfigVersion(
            id=row["id"],
            version_time=row["version_time"],
            config_content=row["config_content"],
            comment=row["comment"],
        )


# 全局数据库实例
_db_instance: Optional[Database] = None


def get_database() -> Database:
    """获取全局数据库实例。"""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
    return _db_instance
