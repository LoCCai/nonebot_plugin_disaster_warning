import asyncio
import inspect
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import aiosqlite
import nonebot
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

try:
    nonebot.get_driver()
except ValueError:
    nonebot.init(driver="~fastapi")
if not nonebot.get_plugin("nonebot_plugin_disaster_warning"):
    nonebot.load_plugin("nonebot_plugin_disaster_warning")

from nonebot_plugin_disaster_warning.plugin.commands.plugin_admin_command_service import PluginAdminCommandService
from nonebot_plugin_disaster_warning.core.storage.session_config_manager import SessionConfigManager
from nonebot_plugin_disaster_warning.nb2 import messages, qweb, web_history, web_queries as queries


class WorkbenchTests(unittest.IsolatedAsyncioTestCase):
    async def test_member_command_only_dispatches_bounded_read_queries(self):
        service = NS(get_eew_query_text=lambda: "机构状态")
        bot = NS(context=NS(send_message=AsyncMock(side_effect=AssertionError("unsolicited push"))), disaster_service=service)
        with patch("nonebot_plugin_disaster_warning.nb2.runtime.plugin", return_value=bot):
            self.assertEqual(await queries.run_member_command("地震预警查询", ""), [{"text": "机构状态"}])
            service.message_logger = None
            service.get_service_status = lambda: {"running": True, "active_websocket_connections": 0,
                                                  "total_connections": 0, "statistics_summary": "已处理12条"}
            stats = await queries.run_member_command("灾害预警统计", "")
            self.assertIn("已处理12条", str(stats))
            status = await queries.run_member_command("灾害预警状态", "")
            self.assertIn("运行中", str(status))
            self.assertIn("请引用", str(await queries.run_member_command("本地地震动预测", "")))
            forecast = await queries.run_member_command("本地地震动预测", "30.6 104.1", quoted="M5.0 深度10km 30.0°N, 104.0°E")
            self.assertIn("预测", str(forecast))
            for name, value in [("地震列表查询", "cenc 999 text"), ("灾害预警推送开关", ""), ("雷达列表", "extra")]:
                with self.assertRaises(ValueError):
                    await queries.run_member_command(name, value)
            with patch.object(queries, "run_query", new_callable=AsyncMock) as existing:
                await queries.run_member_command("最低气温排行", "昨天15时")
                existing.assert_awaited_once_with(bot, queries.CATALOG["rank"], ["最低气温", "昨天15时"])

    async def test_typhoon_fallback_and_weather_details_use_native_sources(self):
        bot = NS(disaster_service=NS(statistics_manager=NS(db=object())))
        prefix = "nonebot_plugin_disaster_warning.plugin.commands.plugin_query_command_service."
        typhoon = {"success": True, "source": "local", "fallback_from": "eqsc", "detail": "full",
                   "total": 1, "items": [{"summary_text": "巴威完整轨迹"}]}
        item = queries.CATALOG["typhoon"]
        with patch(prefix+"query_typhoon_data", new=AsyncMock(return_value=typhoon)) as fetch:
            parts = await queries.run_query(bot, item, queries.arguments(item, {"keyword":"巴威", "scope":"全部", "detail":"完整"}))
            self.assertIn("巴威完整轨迹", str(parts))
            self.assertIn("本地数据库", str(parts))
            fetch.assert_awaited_once_with(bot.disaster_service.statistics_manager.db, None, typhoon_id=None,
                                           keyword="巴威", count=1, detail="full", active_only=False)
        warning = {"success": True, "query_mode": "id", "data": {"title_text":"暴雨红色预警", "body_text":"测试公告"}}
        item = queries.CATALOG["weather-alarm"]
        with patch(prefix+"query_weather_alarm_data", new=AsyncMock(return_value=warning)) as fetch:
            parts = await queries.run_query(bot, item, queries.arguments(item, {"keyword":"测试编号"}))
            self.assertIn("测试公告", str(parts))
            fetch.assert_awaited_once_with(bot.disaster_service.statistics_manager.db, "测试编号", None, None, optional_c=None)

    async def test_history_projects_only_six_columns_and_filters_current_version(self):
        async with aiosqlite.connect(":memory:") as db:
            await db.execute("""CREATE TABLE events (id INTEGER, unique_id, real_event_id, type,
                             description, source, time, is_training, is_cancelled, updated_at, private_body)""")
            await db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
                (1,"x","r","weather","旧摘要","台站","2026-01-01",0,0,"","secret"),
                (2,"x","r","weather","新摘要","台站","2026-01-02",1,1,"","secret"),
                (3,None,None,"tsunami","海啸通报","海洋台","2026-01-03",0,0,"","secret"),
            ])
            first = await web_history.summaries(db, limit=1)
            self.assertTrue(first["has_more"])
            self.assertEqual(first["items"][0]["type"], "tsunami")
            second = await web_history.summaries(db, page=2, limit=1)
            self.assertFalse(second["has_more"])
            self.assertEqual(second["items"], [{"type":"weather_alarm","description":"新摘要","source":"台站",
                                                "time":"2026-01-02","is_training":True,"is_cancelled":True}])
            for word in ("旧摘要","secret","%' OR 1=1 --"):
                self.assertEqual((await web_history.summaries(db, keyword=word))["items"], [])
            filtered = await web_history.summaries(db, category="weather_alarm", source="台", keyword="新", flag="training",
                                                   start=date(2026,1,2), end=date(2026,1,2))
            self.assertEqual(filtered["items"],second["items"])
            app = FastAPI()
            async def member():
                return NS(qq="101")
            async def admin():
                raise HTTPException(403)
            qweb.mount_webui(app, NS(require_membership=member, admin_account=admin))
            service = NS(statistics_manager=NS(db=NS(connection=db)))
            with TestClient(app) as client, patch.object(qweb, "plugin", return_value=NS(disaster_service=service)):
                for base in qweb.PREFIXES:
                    response = client.get(base + "/api/history", params={"category":"weather_alarm","flag":"training"})
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("no-store", response.headers["cache-control"])
                    self.assertEqual(response.json()["items"], filtered["items"])

    async def test_query_capture_and_no_bot_delivery(self):
        async def station(name):
            await asyncio.sleep(0)
            return {"success":True,"blocks":[name + "一",name + "二"]}
        bot_context = NS(send_message=AsyncMock(side_effect=AssertionError("bot delivery")))
        plugin = NS(context=bot_context, disaster_service=NS(), _weather_station_query_service=NS(query_list=station))
        results = await asyncio.gather(*(queries.run_query(plugin,queries.CATALOG["station-sites"],[place])
                                         for place in ("广东","广西")))
        self.assertEqual(results, [[{"text":"广东一"},{"text":"广东二"}],[{"text":"广西一"},{"text":"广西二"}]])
        bot_context.send_message.assert_not_awaited()
        with tempfile.TemporaryDirectory() as directory:
            manager = NS(temp_dir=Path(directory) / "output")
            sink = queries.WebResult(NS(message_manager=manager))
            path = Path(directory) / "private.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\nprivate")
            self.assertIsNone(sink.image(messages.Image.fromFileSystem(path)))
            await sink.collect([messages.Plain("❌ 查询失败: credential"),messages.Image.fromBase64("YWJj")])
            self.assertNotIn("credential", str(sink.parts))
            self.assertNotIn("image", sink.parts[-1])
            parts = await queries.run_query(NS(disaster_service=NS(message_manager=NS(temp_dir=directory))),
                                            queries.CATALOG["beachball"], ["20","30","40"])
            self.assertTrue(parts[0]["image"].startswith("data:image/png;base64,"))

    def test_catalog_has_only_invocable_queries(self):
        self.assertEqual(len(queries.catalogue()), len(queries.CATALOG))
        for item in queries.CATALOG.values():
            self.assertNotIn("simulate",item["handler"])
            service = PluginAdminCommandService if item["key"] in {"stats", "status"} else queries.PluginQueryCommandService
            handle = getattr(service, item["handler"])
            inspect.signature(handle).bind(None, None, *[None for f in item["fields"] if f["kind"] != "textarea"])
        self.assertTrue(set(queries.MEMBER_QUERIES.values()) <= set(queries.CATALOG) | {"eew"})
        self.assertEqual(queries.arguments(queries.CATALOG["weather-alarm"], {"keyword":"广东","color":"红色"}),
                         ["广东", None, "红色", None])
        self.assertEqual(queries.arguments(queries.CATALOG["typhoon"], {"keyword":"巴威","scope":"全部","detail":"完整"}),
                         ["巴威", None, "完整"])
        for name, args in [("snet",{"arg":"random"}),("ground-motion",{}),("rain",{"product_keyword":"6h","hour_keyword":"72"}),
                           ("jma",{"start":"2026-01-01","end":"2026-03-01"}),("beachball",{"strike":"nan","dip":"20","rake":"0"})]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                queries.arguments(queries.CATALOG[name],args)

    def test_web_quoted_prediction_and_stats_use_the_native_read_handlers(self):
        from nonebot_plugin_disaster_warning.core.storage.stats.stats_query_service import StatsQueryService
        stats = {"start_time": "2026-10-01", "total_events": 12, "by_type": {}, "by_source": {},
                 "earthquake_stats": {"by_magnitude": {}}, "weather_stats": {"by_level": {}, "by_type": {}},
                 "session_stats": {"top_sessions": [{"session": "private-group-id"}]}}
        store = StatsQueryService(stats)
        self.assertIn("private-group-id", store.get_summary())
        service = NS(statistics_manager=store)
        app = FastAPI()
        async def member():
            return NS(qq="101")
        qweb.mount_webui(app, NS(require_membership=member, admin_account=member))
        key = "/qweb/disaster-warning/api/query/"
        with TestClient(app) as client, patch.object(qweb, "plugin", return_value=NS(disaster_service=service)):
            summary = str(client.post(key+"stats", json={}).json())
            self.assertIn("去重后的事件总数: 12", summary)
            self.assertNotIn("private-group-id", summary)
            form = {"quoted": "地震速报\nM5.0 深度10km 30.0°N, 104.0°E", "lat":"30.6", "lon":"104.1"}
            response = client.post(key+"local-motion", json=form)
            self.assertEqual(response.status_code, 200)
            self.assertIn("预测", str(response.json()))
            for invalid in (dict(form, quoted="x"*4001), dict(form, lat="91"), {"quoted":form["quoted"]}):
                self.assertEqual(client.post(key+"local-motion", json=invalid).status_code, 422)

    def test_routes_and_privileges(self):
        async def member():
            return NS(qq="101")
        async def admin():
            raise HTTPException(403)
        async def csrf(request: Request):
            if request.headers.get("X-CSRF-Token") != "host-verified":
                raise HTTPException(403)
        app = FastAPI()
        qweb.mount_webui(app, NS(require_membership=member, admin_account=admin, csrf_protected=csrf))
        svc = NS(session_config_manager=Mock(), reconnect_all_sources=AsyncMock(return_value={"source":"ok"}),
                 get_eew_query_status_data=lambda: {"timestamp":"now","institutions":[{"display_name":"台","enabled_sources":["secret"]}]})
        manager = svc.session_config_manager
        manager.list_target_sessions.return_value = ["existing"]
        manager.get_override.return_value = {"session_name":"abc"}
        with TestClient(app) as client, patch.object(qweb, "plugin", return_value=NS(disaster_service=svc)):
            for base in qweb.PREFIXES:
                self.assertEqual(client.get(base+"/api/catalog").status_code, 200)
                self.assertNotIn("enabled_sources", client.get(base+"/api/live").text)
                self.assertEqual(client.get(base+"/assets/app.js").status_code, 200)
                self.assertEqual(client.get(base+"/api/admin/status",headers={"X-Admin":"true"}).status_code, 403)
                self.assertEqual(client.post(base+"/api/query/reconnect",json={}).status_code,404)
                self.assertEqual(client.post(base+"/api/query/snet",json={"arg":"7"}).status_code,422)
            base = qweb.PREFIXES[0]
            payload = {"target":"existing","enabled":False}
            url = base+"/api/admin/subscription"
            headers = {"X-CSRF-Token":"host-verified"}
            self.assertEqual(client.post(url,json=payload,headers=headers).status_code,403)
            app.dependency_overrides[admin] = lambda: NS(qq="101")
            self.assertEqual(client.post(url,json=payload).status_code,403)
            self.assertEqual(client.post(url,json=payload,headers={"X-CSRF-Token":"bad"}).status_code,403)
            self.assertEqual(client.post(url,json={**payload,"target":"new"},headers=headers).status_code,404)
            self.assertEqual(client.post(url,json=payload,headers=headers).json(),{"enabled":False})
            manager.set_override.assert_called_once_with("existing",{"session_name":"abc","push_enabled":False},require_save=True)
            self.assertEqual(client.post(base+"/api/admin/reconnect",headers=headers).json(),{"connections":{"source":"ok"}})
            app.dependency_overrides[member] = lambda: NS(qq="")
            for base in qweb.PREFIXES:
                for path in ("/","/embed","/api/eew","/api/history","/api/catalog","/api/live","/assets/app.js"):
                    self.assertEqual(client.get(base+path,headers={"X-QQ":"101"}).status_code,403)
                self.assertEqual(client.post(base+"/api/query/radar",json={}).status_code,403)
            async def expired():
                raise HTTPException(401)
            app.dependency_overrides[member] = expired
            self.assertEqual(client.get(base+"/api/history").status_code,401)

    def test_failed_subscription_save_preserves_state(self):
        with tempfile.TemporaryDirectory() as tmp, patch("nonebot_plugin_disaster_warning.nb2.host.StarTools.get_data_dir",return_value=Path(tmp)):
            manager = SessionConfigManager({"target_sessions":["existing"]})
            manager.set_override("existing",{"session_name":"名称"},require_save=True)
            before = manager.get_override("existing")
            with patch("os.replace",side_effect=OSError("disk full")), self.assertRaises(OSError):
                manager.set_override("existing",{**before,"push_enabled":False},require_save=True)
            self.assertEqual(manager.get_override("existing"),before)
            self.assertEqual(SessionConfigManager({}).get_override("existing"),before)
