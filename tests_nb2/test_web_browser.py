"""Exercise the packaged QWeb UI in Chrome using deterministic upstream responses."""
import csv
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


class WorkbenchBrowserTests(unittest.TestCase):
    def test_mobile_bookmark_compare_history_and_csv(self):
        assets = Path(__file__).resolve().parents[1] / "resources" / "qweb"
        base = "/qweb/disaster-warning"
        key = "workbench-browser-test"
        app_html = (assets/"index.html").read_text("utf-8").replace("{{BASE}}",base).replace("{{PROFILE}}",key).replace("{{EEW}}","测试")
        field = {"key":"name","label":"雷达区域或站名","choices":None,"optional":False,
                 "hint":"全国","kind":"text","bounds":None,"default":"全国"}
        queries = []
        def fixture(route):
            from urllib.parse import urlsplit, parse_qs
            url = urlsplit(route.request.url)
            path = url.path.removeprefix(base)
            if path == "/":
                return route.fulfill(body=app_html,content_type="text/html; charset=utf-8")
            if path in ("/assets/app.css","/assets/app.js"):
                return route.fulfill(path=assets/Path(path).name,content_type="text/css" if path.endswith("css") else "text/javascript")
            if path == "/api/catalog":
                payload = {"items":[{"key":"radar","group":"气象","title":"雷达实况","fields":[field]}]}
            elif path == "/api/query/radar":
                name = route.request.post_data_json["name"]
                queries.append(name)
                payload = {"parts":[{"text":name+"雷达结果"}, {"image":"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1ioAAAAASUVORK5CYII="}]}
            elif path == "/api/history":
                q = parse_qs(url.query)
                p = int(q["page"][0])
                desc = "海啸通报" if q.get("category") == ["tsunami"] else "=SUM(1,2)"
                payload = {"page":p,"has_more":p == 1,
                           "items":[{"type":"tsunami","description":desc,"source":"海洋台","time":"2026-01-02","is_training":True,"is_cancelled":False}]}
            elif path == "/api/live":
                payload = {"time":"2026-01-02T01:00:00Z","institutions":[{"display_name":"观测台","status":"no_data"}]}
            elif path == "/api/eew":
                payload = {"text":"机构原文"}
            else:
                return route.fulfill(status=403,body="{}")
            route.fulfill(body=json.dumps(payload,ensure_ascii=False),content_type="application/json")
        with sync_playwright() as engine:
            executable = shutil.which("google-chrome") or shutil.which("chromium")
            if not executable and not Path(engine.chromium.executable_path).exists():
                if os.environ.get("GITHUB_ACTIONS"):
                    self.fail("Chrome is required on the CI runner")
                self.skipTest("Chrome is unavailable")
            browser = engine.chromium.launch(executable_path=executable,headless=True)
            try:
                page = browser.new_page(viewport={"width":390,"height":844})
                errors = []
                page.on("pageerror",lambda error: errors.append(str(error)))
                page.route("**/*",fixture)
                page.goto("http://workbench.test"+base+"/")
                expect(page.get_by_text("观测台",exact=True)).to_be_visible()
                expect(page.locator("#admin-link")).to_be_hidden()
                expect(page.get_by_text("暂无可用预警数据")).to_be_visible()
                page.get_by_role("link",name="查询台",exact=True).click()
                page.get_by_label("查找功能").fill("雷达")
                page.locator("#find-results").get_by_role("link",name="雷达实况").click()
                page.get_by_label("雷达区域或站名").fill("深圳")
                page.get_by_role("button",name="收藏条件").click()
                page.get_by_role("button",name="查询",exact=True).click()
                expect(page.get_by_text("深圳雷达结果")).to_be_visible()
                page.get_by_role("button",name="查看原图：雷达实况").click()
                expect(page.get_by_role("dialog")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.get_by_role("dialog")).not_to_be_visible()
                page.get_by_role("button",name="固定对照").click()
                page.get_by_label("雷达区域或站名").fill("香港")
                page.get_by_role("button",name="查询",exact=True).click()
                expect(page.locator("#results .result")).to_have_count(2)
                expect(page.get_by_text("香港雷达结果")).to_be_visible()
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.set_viewport_size({"width":1280,"height":850})
                boxes = [node.bounding_box() for node in page.locator("#results .result").all()]
                self.assertLess(boxes[0]["x"],boxes[1]["x"])
                page.goto("http://workbench.test"+base+"/")
                page.reload()
                page.locator("#home-saves").get_by_role("button",name="雷达实况 · 深圳",exact=True).click()
                expect(page.get_by_text("深圳雷达结果")).to_be_visible()
                self.assertEqual(queries,["深圳","香港","深圳"])
                page.get_by_role("link",name="历史记录").click()
                expect(page.get_by_text("=SUM(1,2)",exact=True)).to_be_visible()
                page.get_by_role("button",name="下一页").click()
                expect(page.locator("#page")).to_have_text("第 2 页")
                with page.expect_download() as download:
                    page.get_by_role("button",name="导出本页 CSV").click()
                with tempfile.TemporaryDirectory() as tmp:
                    dest = Path(tmp)/"archive.csv"
                    download.value.save_as(dest)
                    text = dest.read_text(encoding="utf-8-sig")
                    self.assertEqual(list(csv.reader(text.splitlines()))[1][1], "'=SUM(1,2)")
                    self.assertEqual(text.splitlines()[0],'"类型","描述","来源","时间","演练","取消"')
                page.get_by_label("灾害类型").select_option("tsunami")
                page.get_by_role("button",name="筛选",exact=True).click()
                expect(page.get_by_text("海啸通报",exact=True)).to_be_visible()
                page.get_by_role("button",name="近 7 天").click()
                expect(page.get_by_label("开始日期")).to_have_value(re.compile(r"\d{4}-\d{2}-\d{2}"))
                expect(page.get_by_label("灾害类型")).to_have_value("tsunami")
                page.get_by_role("button",name="不限日期").click()
                expect(page.get_by_label("结束日期")).to_have_value("")
                self.assertEqual(errors,[])
            finally:
                browser.close()
