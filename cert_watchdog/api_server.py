"""API 服务模块 — 基于 FastAPI 提供 REST API 与前端静态文件服务。"""

from __future__ import annotations

import asyncio
import datetime as _dt
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import uvicorn
import yaml
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .checker import run_checks
from .database import CheckHistory, PushLog, get_database
from .exporter import results_to_metrics
from .feishu import send_feishu_alert
from .models import AlertLevel, CheckResult

logger = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class CertWatchdogAPIServer:
    """证书预警 API 服务器 (基于 FastAPI)。"""

    def __init__(
        self,
        config: dict,
        config_path: str,
        check_types: Optional[List[str]] = None,
        interval: int = 3600,
    ):
        self.config = config
        self.config_path = config_path
        self.check_types = check_types
        self.interval = interval

        self._latest_results: Optional[List[CheckResult]] = None
        self._metrics_text: str = ""
        self._lock = threading.Lock()
        
        self.is_checking = False
        self._check_lock = threading.Lock()
        self._stop_event = threading.Event()

        # 初始化 FastAPI
        self.app = FastAPI(title="Cert Watchdog API", docs_url=None, redoc_url=None)
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
        self._setup_routes()

    def _setup_routes(self) -> None:
        """配置所有的 FastAPI 路由。"""
        app = self.app

        @app.get("/api/status")
        def get_status():
            results = self.get_latest_results()
            if results is None:
                return {
                    "timestamp": time.time(),
                    "results": [],
                    "summary": {"total": 0, "by_level": {}, "by_category": {}, "abnormal": 0, "earliest_expiry": None},
                    "is_checking": self.is_checking,
                    "message": "正在检测中，请稍后刷新" if self.is_checking else "暂无数据，请点击「立即刷新」按钮执行检测"
                }

            return {
                "timestamp": time.time(),
                "results": [r.to_dict() for r in results],
                "summary": self._calculate_summary(results),
            }

        @app.get("/api/history")
        def get_history(limit: int = 100, offset: int = 0, name: str = None, category: str = None, level: str = None):
            db = get_database()
            history = db.get_check_history(limit=limit, offset=offset, name=name, category=category, level=level)
            total = db.get_check_history_count(name=name, category=category, level=level)
            return {
                "total": total,
                "limit": limit,
                "offset": offset,
                "items": [self._check_history_to_dict(h) for h in history],
            }

        @app.get("/api/statistics")
        def get_statistics():
            db = get_database()
            current_results = self.get_latest_results()
            current_stats = {}
            if current_results:
                current_stats = {
                    "by_level": self._count_by_level(current_results),
                    "by_category": self._count_by_category(current_results),
                    "total": len(current_results),
                    "abnormal": sum(1 for r in current_results if r.level.severity >= AlertLevel.WARNING.severity),
                }
            return {
                "current": current_stats,
                "history": db.get_statistics(),
                "unique_targets": db.get_unique_targets(),
            }

        @app.get("/api/push-logs")
        def get_push_logs(limit: int = 50, offset: int = 0, success: str = None):
            success_bool = None if success is None else (success.lower() == "true")
            db = get_database()
            logs = db.get_push_logs(limit=limit, offset=offset, success=success_bool)
            return {
                "total": db.get_push_log_count(success=success_bool),
                "limit": limit,
                "offset": offset,
                "items": [self._push_log_to_dict(l) for l in logs],
            }

        @app.get("/api/config")
        def get_config():
            return self._sanitize_config(self.config)

        @app.get("/api/config/versions")
        def get_config_versions(limit: int = 20, offset: int = 0):
            versions = get_database().get_config_versions(limit=limit, offset=offset)
            return {"items": [{"id": v.id, "version_time": v.version_time, "comment": v.comment} for v in versions]}

        @app.get("/metrics")
        @app.get("/api/metrics")
        def get_metrics():
            return PlainTextResponse(self.get_metrics(), media_type="text/plain; version=0.0.4; charset=utf-8")

        @app.get("/health")
        def get_health():
            return PlainTextResponse("ok\n")

        @app.post("/api/refresh")
        async def post_refresh():
            if self.is_checking:
                return JSONResponse(status_code=429, content={"success": False, "message": "当前正在检测中，请稍后重试", "is_checking": True})
            
            # 使用 asyncio.to_thread 防止阻塞主事件循环
            results = await asyncio.to_thread(self._run_checks_and_save)
            return {
                "success": True,
                "timestamp": time.time(),
                "results": [r.to_dict() for r in results],
                "summary": self._calculate_summary(results),
                "message": "检测完成",
            }

        @app.post("/api/check")
        async def post_check(request: Request):
            if self.is_checking:
                return JSONResponse(status_code=429, content={"success": False, "message": "当前正在检测中，请稍后重试", "is_checking": True})
            
            try:
                params = await request.json()
            except Exception:
                params = {}

            results = await asyncio.to_thread(self._run_checks_and_save)
            push_feishu = params.get("push_feishu", False)
            
            if push_feishu:
                feishu_cfg = self.config.get("feishu", {})
                webhook_url = feishu_cfg.get("webhook_url", "")
                if webhook_url:
                    success = send_feishu_alert(results, webhook_url, feishu_cfg.get("secret", ""), feishu_cfg.get("min_level", "warning"))
                    min_lv = {lv.value: lv for lv in AlertLevel}.get(feishu_cfg.get("min_level", "warning"), AlertLevel.WARNING)
                    get_database().save_push_log(
                        success=success,
                        total_items=len(results),
                        pushed_items=sum(1 for r in results if r.level.severity >= min_lv.severity),
                        min_level=feishu_cfg.get("min_level", "warning"),
                        error_message=None if success else "推送失败",
                    )

            return {
                "timestamp": time.time(),
                "results": [r.to_dict() for r in results],
                "summary": self._calculate_summary(results),
                "pushed_feishu": push_feishu,
            }

        @app.put("/api/config")
        async def put_config(request: Request):
            body = await request.body()
            if not body:
                raise HTTPException(status_code=400, detail="请求体为空")
            try:
                new_config = yaml.safe_load(body.decode("utf-8"))
                if not isinstance(new_config, dict):
                    raise ValueError("配置格式必须是字典")
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"配置解析失败: {e}")

            db = get_database()
            db.save_config_version(config_content=yaml.dump(self.config, allow_unicode=True), comment="更新前的版本")
            
            with open(self.config_path, "w", encoding="utf-8") as f:
                yaml.dump(new_config, f, allow_unicode=True, default_flow_style=False)

            self.config = new_config
            db.save_config_version(config_content=yaml.dump(new_config, allow_unicode=True), comment="更新后的版本")
            
            return {"success": True, "message": "配置已更新"}

        # ========== 静态文件代理与前端 SPA 路由兜底 ==========
        assets_dir = FRONTEND_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{catchall:path}")
        def serve_spa(catchall: str):
            if ".." in catchall:
                raise HTTPException(status_code=403, detail="非法路径")
                
            file_path = FRONTEND_DIR / catchall
            if catchall and file_path.exists() and file_path.is_file():
                return FileResponse(file_path)

            index_path = FRONTEND_DIR / "index.html"
            if index_path.exists():
                return FileResponse(index_path)

            return PlainTextResponse("前端页面未构建，请先在 frontend 目录下执行 npm run build", status_code=404)

    # ========== 核心任务方法 ==========

    def _run_checks_and_save(self) -> List[CheckResult]:
        """执行检测，带防抖与互斥锁。"""
        if not self._check_lock.acquire(blocking=False):
            raise RuntimeError("当前正在检测中，请稍后重试")

        self.is_checking = True
        try:
            logger.info("API Server: 开始检测...")
            start = time.time()
            results = run_checks(self.config, self.check_types)
            duration = time.time() - start
            
            with self._lock:
                self._latest_results = results
                self._metrics_text = results_to_metrics(results, duration, time.time())

            get_database().save_check_results_batch(results, _dt.datetime.now(_dt.timezone.utc))
            logger.info("API Server: 检测完成 — %d 项，耗时 %.1fs", len(results), duration)
            return results
        finally:
            self.is_checking = False
            self._check_lock.release()

    def _background_loop(self) -> None:
        """后台轮询线程。"""
        try:
            self._run_checks_and_save()
        except Exception as e:
            logger.warning(f"首次检测异常或被跳过: {e}")

        while not self._stop_event.is_set():
            self._stop_event.wait(self.interval)
            if self._stop_event.is_set():
                break
            try:
                self._run_checks_and_save()
            except RuntimeError:
                pass # 已有检测在运行，静默跳过
            except Exception as e:
                logger.error(f"后台检测异常: {e}")

    def _run_once_check(self) -> None:
        try:
            self._run_checks_and_save()
        except Exception as e:
            logger.error(f"单次检测异常: {e}")

    def get_latest_results(self) -> Optional[List[CheckResult]]:
        with self._lock:
            return self._latest_results

    def get_metrics(self) -> str:
        with self._lock:
            return self._metrics_text

    def start(self, port: int = 9115) -> None:
        """启动 API Server (Uvicorn 托管)。"""
        logger.info("API Server 准备启动: http://0.0.0.0:%d/ (检测间隔 %ds)", port, self.interval)
        print(f"🌐 API Server 运行中: http://0.0.0.0:{port}/")
        print(f"   前端页面目录: {FRONTEND_DIR}")

        if self.interval > 0:
            threading.Thread(target=self._background_loop, daemon=True, name="certwatch-api-bg").start()
        else:
            threading.Thread(target=self._run_once_check, daemon=True, name="certwatch-api-once").start()

        # 启动 Uvicorn (FastAPI)
        uvicorn.run(self.app, host="0.0.0.0", port=port, log_level="warning")

    # ========== 辅助方法 ==========
    
    def _calculate_summary(self, results: List[CheckResult]) -> Dict[str, Any]:
        valid = [r for r in results if r.expire_at is not None]
        earliest = min(valid, key=lambda x: x.expire_at) if valid else None
        return {
            "total": len(results),
            "by_level": self._count_by_level(results),
            "by_category": self._count_by_category(results),
            "abnormal": sum(1 for r in results if r.level.severity >= AlertLevel.WARNING.severity),
            "earliest_expiry": {
                "name": earliest.name,
                "expire_at": earliest.expire_at.isoformat() if earliest and earliest.expire_at else None,
                "days_remaining": earliest.days_remaining if earliest else None,
            } if earliest else None,
        }

    def _count_by_level(self, results: List[CheckResult]) -> Dict[str, int]:
        counts = {}
        for r in results: counts[r.level.value] = counts.get(r.level.value, 0) + 1
        return counts

    def _count_by_category(self, results: List[CheckResult]) -> Dict[str, int]:
        counts = {}
        for r in results: counts[r.category.value] = counts.get(r.category.value, 0) + 1
        return counts

    def _check_history_to_dict(self, h: CheckHistory) -> Dict[str, Any]:
        return {"id": h.id, "check_time": h.check_time, "category": h.category, "name": h.name, "target": h.target, "expire_at": h.expire_at, "days_remaining": h.days_remaining, "level": h.level, "error": h.error, "extra": h.extra}

    def _push_log_to_dict(self, l: PushLog) -> Dict[str, Any]:
        return {"id": l.id, "push_time": l.push_time, "success": l.success, "total_items": l.total_items, "pushed_items": l.pushed_items, "error_message": l.error_message, "min_level": l.min_level}

    def _sanitize_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        import copy
        safe = copy.deepcopy(config)
        if "feishu" in safe:
            if "webhook_url" in safe["feishu"]: safe["feishu"]["webhook_url"] = "***"
            if "secret" in safe["feishu"]: safe["feishu"]["secret"] = "***"
        if "kubernetes" in safe and "clusters" in safe["kubernetes"]:
            for c in safe["kubernetes"]["clusters"]:
                if "kubeconfig" in c: c["kubeconfig"] = "***"
        return safe