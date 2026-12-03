import unittest
from types import SimpleNamespace
from unittest.mock import patch

import nonebot
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

try:
    nonebot.get_driver()
except ValueError:
    nonebot.init(driver="~fastapi")
if not (nonebot.get_plugin("nonebot_plugin_disaster_warning") or nonebot.load_plugin("nonebot_plugin_disaster_warning")):
    raise RuntimeError("disaster warning plugin was not registered")

from nonebot_plugin_disaster_warning import qiqi_chat
from nonebot_plugin_disaster_warning.nb2 import qweb


class QiqiTests(unittest.IsolatedAsyncioTestCase):
    def test_qweb_auth_and_both_mounts(self):
        async def member():
            return SimpleNamespace(qq="10001")
        async def admin():
            raise HTTPException(403)
        host = SimpleNamespace(require_membership=member, admin_account=admin)
        app = FastAPI()
        self.assertTrue(qweb.mount_webui(app, host))
        routes = len(app.routes)
        self.assertTrue(qweb.mount_webui(app, host))
        self.assertEqual(routes, len(app.routes))
        with TestClient(app) as client, patch.object(qweb, "latest_eew", return_value="<sample>"):
            for root in qweb.PREFIXES:
                self.assertIn("&lt;sample&gt;", client.get(root + "/").text)
                self.assertEqual(client.get(root + "/api/eew").json(), {"text": "<sample>"})
                self.assertEqual(client.get(root + "/api/qweb/manifest").status_code, 403)
            app.dependency_overrides[member] = lambda: SimpleNamespace(qq="")
            self.assertEqual(client.get(qweb.PREFIXES[0] + "/api/eew", headers={"X-QQ": "123"}).status_code, 403)

    async def test_chat_identity_and_result(self):
        args = dict(thread="x", is_admin=False, confirmed=False)
        name, = qiqi_chat.definitions()
        with self.assertRaises(ValueError):
            await qiqi_chat.call(name, {}, qq="", **args)
        with patch.object(qiqi_chat, "latest_eew", return_value="sample"):
            text, data, media = await qiqi_chat.call(name, {}, qq="10001", **args)
        self.assertEqual((text, data["text"], media), ("sample", "sample", []))
