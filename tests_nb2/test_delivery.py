import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import nonebot

try:
    nonebot.get_driver()
except ValueError:
    nonebot.init(driver="~fastapi")
if not (nonebot.get_plugin("nonebot_plugin_disaster_warning") or nonebot.load_plugin("nonebot_plugin_disaster_warning")):
    raise RuntimeError("disaster warning plugin was not registered")

from nonebot_plugin_disaster_warning.nb2 import messages as m, transport
from nonebot_plugin_disaster_warning.nb2.entry import HANDLERS
from nonebot_plugin_disaster_warning.nb2.runtime import shutdown, startup, plugin
from nonebot_plugin_disaster_warning.nb2.host import Settings, StarTools


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    def test_catalog_and_forward(self):
        commands = {handler.command_name for handler in HANDLERS}
        self.assertTrue({"地震预警查询", "气象预警查询", "台风信息查询", "灾害预警推送开关"} <= commands)
        nodes = [m.Nodes([m.Node("1", "预警", [m.Plain("区域"), m.Image.fromBase64("eA==")])])]
        self.assertEqual(transport.to_uniseg(nodes, True)[0].type, "reference")
        expanded = transport.to_uniseg(nodes, False)
        self.assertEqual(expanded[0].text, "区域")
        self.assertEqual(expanded[1].raw, b"x")

    async def test_passive_and_background_delivery(self):
        key = "QQ@bot:GroupMessage:opaque"
        adapter = SimpleNamespace(get_name=lambda: "QQ")
        bot = SimpleNamespace(self_id="bot", adapter=adapter)
        incoming = SimpleNamespace(bot=bot, event=object(), unified_msg_origin=key)
        token = transport.active_reply.set((asyncio.current_task(), incoming))
        try:
            with patch.object(transport.uniseg.UniMessage, "send", new_callable=AsyncMock) as send, \
                    patch.object(transport, "get_bot", return_value=bot) as lookup:
                context = transport.Context()
                await context.send_message(key, m.MessageChain([m.Plain("回复")]))
                self.assertIs(send.await_args.args[0], incoming.event)
                lookup.assert_not_called()
                await asyncio.create_task(context.send_message(key, m.MessageChain([m.Plain("预警")])))
                lookup.assert_called_once_with("bot")
                target = send.await_args.args[0]
                self.assertEqual((target.id, target.self_id, target.source), ("opaque", "bot", ""))
        finally:
            transport.active_reply.reset(token)

    async def test_disabled_lifecycle(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as directory, patch.object(StarTools, "get_data_dir", return_value=Path(directory)):
            config = Settings.load()
            config["enabled"] = False
            config.save_config()
            await startup()
            try:
                self.assertIsNone(plugin().disaster_service)
            finally:
                await shutdown()
