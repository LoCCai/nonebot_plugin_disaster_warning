"""Authenticated QWeb pages. Only current observations are exposed to members."""
from html import escape
from importlib import import_module

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse

from .runtime import latest_eew
from .tools import EEW

PREFIXES = ("/qweb/disaster-warning", "/qweb/api/v1/plugins/disaster-warning")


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

    def current_text():
        try:
            return latest_eew()
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    def make_router(prefix):
        router = APIRouter(prefix=prefix)

        @router.get("/", response_class=HTMLResponse, dependencies=[Depends(member)])
        @router.get("/embed", response_class=HTMLResponse, dependencies=[Depends(member)])
        async def page():
            text = escape(current_text())
            return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>七七 · 灾害预警</title>
<style>:root{{color-scheme:light dark}}body{{font:1rem/1.7 system-ui,sans-serif;max-width:50rem;margin:auto;padding:1.5rem}}
pre{{white-space:pre-wrap;font:inherit}}button{{padding:.45rem .85rem;font:inherit;cursor:pointer}}</style>
<main><h1>地震预警</h1><pre>{text}</pre><form><button>刷新预警状态</button></form></main></html>"""

        @router.get("/api/eew", dependencies=[Depends(member)])
        async def eew():
            return {"text": current_text()}

        @router.get("/api/qweb/tools", dependencies=[Depends(member)])
        async def tools():
            return {"tools": [EEW.schema()]}

        @router.get("/api/qweb/manifest", dependencies=[Depends(admin)])
        async def manifest():
            return {"schema": "qweb.plugin.v1", "id": "disaster-warning", "name": "灾害预警",
                    "version": "1.6.5", "mount": prefix, "entry": prefix + "/", "embed": prefix + "/embed",
                    "tools": prefix + "/api/qweb/tools", "api": prefix + "/api",
                    "chat": {"provider": "qweb", "endpoint": "/qweb/chat", "billing": "host_account"},
                    "capabilities": ["disaster.eew"]}

        return router

    for prefix in PREFIXES:
        app.include_router(make_router(prefix))
    app.state.disaster_warning_mounted = True
    return True
