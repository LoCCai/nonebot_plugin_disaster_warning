"""QWeb member workbench and host-authorized administration."""
import asyncio
import hashlib
from datetime import date
from html import escape
from importlib import import_module

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, StrictBool, StrictStr

from .host import ROOT, logger
from .runtime import latest_eew, plugin
from .tools import EEW
from .web_history import summaries
from .web_queries import CATALOG, arguments, catalogue, run_query

PREFIXES = ("/qweb/disaster-warning", "/qweb/api/v1/plugins/disaster-warning")
ASSETS = ROOT / "resources" / "qweb"


class SubscriptionChange(BaseModel):
    target: StrictStr
    enabled: StrictBool


def instance():
    try:
        current = plugin()
    except RuntimeError:
        current = None
    if current is None or current.disaster_service is None:
        raise HTTPException(503, "灾害预警服务尚未就绪")
    return current


def mount_webui(app, host=None):
    if app is None:
        return False
    if host is None:
        try:
            host = import_module("src.qi_web.dependencies")
        except ModuleNotFoundError as error:
            if error.name in {"src", "src.qi_web", "src.qi_web.dependencies"}:
                return False
            raise
    if getattr(app.state, "disaster_warning_mounted", False):
        return True

    def account_identity(account):
        if not str(getattr(account, "qq", "") or "").strip():
            raise HTTPException(403, "请先绑定 QQ。")
        return account

    async def member(account=Depends(host.require_membership)):
        return account_identity(account)

    async def admin(account=Depends(host.admin_account)):
        return account_identity(account)

    async def missing_csrf():
        raise HTTPException(503, "宿主尚未提供 CSRF 校验")

    async def csrf(request: Request, _=Depends(getattr(host, "csrf_protected", missing_csrf))):
        if not request.headers.get("X-CSRF-Token", "").strip():
            raise HTTPException(403, "缺少 CSRF 令牌")

    def private(response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Cookie, Authorization"

    def current_text():
        try:
            return latest_eew()
        except RuntimeError:
            raise HTTPException(503, "灾害预警服务尚未就绪") from None

    write_guards = [Depends(admin), Depends(csrf)]
    slots = asyncio.Semaphore(4)

    def make_router(prefix):
        router = APIRouter(prefix=prefix, dependencies=[Depends(private)])

        @router.get("/", response_class=HTMLResponse)
        @router.get("/embed", response_class=HTMLResponse)
        async def page(account=Depends(member)):
            try:
                initial = latest_eew()
            except RuntimeError:
                initial = "灾害预警服务尚未就绪。"
            profile = hashlib.sha256(("disaster-warning/" + str(account.qq)).encode()).hexdigest()
            template = (ASSETS / "index.html").read_text(encoding="utf-8")
            return template.replace("{{BASE}}", prefix).replace("{{PROFILE}}", profile).replace("{{EEW}}", escape(initial))

        @router.get("/assets/{name}", dependencies=[Depends(member)])
        async def asset(name: str):
            media = {"app.js": "text/javascript", "app.css": "text/css"}
            if name not in media:
                raise HTTPException(404)
            return FileResponse(ASSETS / name, media_type=media[name], headers={"Cache-Control": "private, no-cache"})

        @router.get("/api/eew", dependencies=[Depends(member)])
        async def eew():
            return {"text": current_text()}

        @router.get("/api/live", dependencies=[Depends(member)])
        async def live():
            data = instance().disaster_service.get_eew_query_status_data()
            institutions = []
            for row in data["institutions"]:
                entry = {k: row.get(k) for k in ("display_name", "status")}
                if entry["status"] == "active":
                    entry.update({k: row.get(k) for k in ("issued_at", "expires_at", "place", "magnitude")})
                institutions.append(entry)
            return {"time": data["timestamp"], "institutions": institutions}

        @router.get("/api/catalog", dependencies=[Depends(member)])
        async def catalog():
            return {"items": catalogue()}

        @router.post("/api/query/{key}", dependencies=[Depends(member)])
        async def query(key: str, params: dict[str, StrictStr]):
            item = CATALOG.get(key)
            if item is None:
                raise HTTPException(404, "未知查询")
            try:
                args = arguments(item, params)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            current = instance()
            if slots.locked():
                raise HTTPException(429, "查询繁忙，请稍后重试")
            async with slots:
                try:
                    if key == "stats":
                        # Group and private delivery targets are not member-visible web data.
                        text = current.disaster_service.statistics_manager.get_summary(include_sessions=False)
                        return {"parts": [{"text": text}]}
                    if key == "local-motion":
                        quoted, *coordinates = args
                        work = run_query(current, item, coordinates, quoted=quoted)
                    else:
                        work = run_query(current, item, args)
                    parts = await asyncio.wait_for(work, timeout=90)
                except asyncio.TimeoutError:
                    raise HTTPException(504, "查询超时，请稍后重试") from None
                except Exception:
                    logger.exception("QWeb 查询失败 [%s]", key)
                    raise HTTPException(502, "暂时无法获取查询结果") from None
            return {"parts": parts}

        @router.get("/api/history", dependencies=[Depends(member)])
        async def history(category: str = "", keyword: str = Query("", max_length=80),
                          source: str = Query("", max_length=80), start: date | None = None,
                          end: date | None = None, flag: str = "", page: int = Query(1, ge=1, le=100000),
                          limit: int = Query(20, ge=1, le=50)):
            manager = getattr(instance().disaster_service, "statistics_manager", None)
            connection = getattr(getattr(manager, "db", None), "connection", None)
            if connection is None:
                raise HTTPException(503, "历史数据库尚未就绪")
            try:
                return await summaries(connection, category=category, keyword=keyword, source=source,
                                       start=start, end=end, flag=flag, page=page, limit=limit)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None

        @router.get("/api/admin/status", dependencies=[Depends(admin)])
        async def admin_status():
            service = instance().disaster_service
            status = service.get_service_status()
            mgr = service.session_config_manager
            return {"uptime": status["uptime"], "running": bool(status.get("running")),
                    "connections": [{"name": name, "enabled": bool(info.get("enabled")),
                                     "connected": bool(info.get("connected"))}
                                    for name, info in status.get("connections", {}).items()],
                    "subscriptions": [{"target": target, "name": mgr.get_session_display_name(target),
                                       "enabled": bool(mgr.get_effective_config(target).get("push_enabled", True))}
                                      for target in dict.fromkeys(mgr.list_target_sessions())]}

        @router.post("/api/admin/subscription", dependencies=write_guards)
        async def set_subscription(change: SubscriptionChange):
            mgr = instance().disaster_service.session_config_manager
            if change.target not in mgr.list_target_sessions():
                raise HTTPException(404, "目标会话未配置")
            patch = mgr.get_override(change.target)
            patch["push_enabled"] = change.enabled
            try:
                mgr.set_override(change.target, patch, require_save=True)
            except OSError:
                raise HTTPException(503, "订阅设置保存失败，请重试") from None
            return {"enabled": change.enabled}

        @router.post("/api/admin/reconnect", dependencies=write_guards)
        async def reconnect():
            result = await instance().disaster_service.reconnect_all_sources()
            return {"connections": result}

        @router.get("/api/qweb/tools", dependencies=[Depends(member)])
        async def tools():
            return {"tools": [EEW.schema()]}

        @router.get("/api/qweb/manifest", dependencies=[Depends(admin)])
        async def manifest():
            return {"schema": "qweb.plugin.v1", "id": "disaster-warning", "name": "灾害预警",
                    "version": "1.6.8", "mount": prefix, "entry": prefix + "/", "embed": prefix + "/embed",
                    "tools": prefix + "/api/qweb/tools", "api": prefix + "/api",
                    "chat": {"provider": "qweb", "endpoint": "/qweb/chat", "billing": "host_account"},
                    "capabilities": ["disaster.eew", "disaster.queries", "disaster.history", "disaster.admin"]}

        return router

    try:
        from src.qi_web.plugin_pages import include_plugin_router
    except ModuleNotFoundError as error:
        if error.name not in {"src", "src.qi_web", "src.qi_web.plugin_pages"}:
            raise
        include_plugin_router = None
    for prefix in PREFIXES:
        router = make_router(prefix)
        if include_plugin_router is None:
            app.include_router(router)
        else:
            include_plugin_router(app, router)
    app.state.disaster_warning_mounted = True
    return True
