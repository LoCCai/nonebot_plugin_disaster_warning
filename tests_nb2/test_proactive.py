import asyncio
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timezone
import os
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import nonebot

try:
    nonebot.get_driver()
except ValueError:
    nonebot.init(driver="~fastapi")
if not nonebot.get_plugin("nonebot_plugin_disaster_warning"):
    nonebot.load_plugin("nonebot_plugin_disaster_warning")

from nonebot_plugin_disaster_warning.nb2 import messages as m, proactive
from nonebot_plugin_disaster_warning.nb2.transport import Context
from nonebot_plugin_disaster_warning.core.app.pipeline.event_pipeline import EventPipeline
from nonebot_plugin_disaster_warning.core.domain.event_identity import EventIdentity
from nonebot_plugin_disaster_warning.core.domain.event_models import EventEnvelope, WeatherEvent
from nonebot_plugin_disaster_warning.core.message.system.system_notification_service import MessageSystemNotificationService
from nonebot_plugin_disaster_warning.core.message.push.session_sender import SessionSender
from nonebot_plugin_disaster_warning.core.message.push.push_execution_service import PushExecutionService
from nonebot_plugin_disaster_warning.core.message.push.weather_aggregation_service import WeatherBufferEntry

APP = "1234567"
P1 = "OneBot%20V11@111:GroupMessage:12345"
P2 = "OneBot%20V11@222:GroupMessage:23456"
Q1 = "QQ@1234567:GroupMessage:openid1"
Q2 = "QQ@1234567:GroupMessage:openid2"


class AlertKeys(unittest.TestCase):
    def test_updates_do_not_depend_on_local_arrival_time(self):
        event = EventEnvelope(EventIdentity("same", "source", "weather_alarm"), WeatherEvent("大风", "首报"))
        key = proactive.event_key(event)
        self.assertEqual(key, proactive.event_key(replace(event, received_at=datetime.now(timezone.utc))))
        for updated in (replace(event, identity=replace(event.identity, is_final=True)),
                        replace(event, identity=replace(event.identity, report_num=2)),
                        replace(event, event=replace(event.event, headline="升级")),
                        replace(event, identity=replace(event.identity, event_id="other"))):
            self.assertNotEqual(key, proactive.event_key(updated))


@unittest.skipUnless(proactive._accounts() is not None, "七七宿主离线集成测试")
class QiqiProactive(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from src.utils import official_group_push, zmws_official_push

        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ, QI_FRAMEWORK_OPERATIONS_DIR=directory))
        accounts = proactive._accounts()
        stack.enter_context(patch.object(accounts, "qiqi_app_id", return_value=APP))
        self.verified = stack.enter_context(patch.object(accounts, "verified_group_numbers", return_value={
            (APP, "openid1"): "12345", (APP, "openid2"): "23456", ("77777", "other"): "12345",
        }))
        self.gate = AsyncMock(return_value=True)
        gate_module = SimpleNamespace(is_group_send_allowed=self.gate)
        stack.enter_context(patch.dict(sys.modules, {"src.plugins.qi_group_admin.outbound_gate": gate_module}))
        self.sender = SimpleNamespace(self_id=APP), "openid1"
        self.route = stack.enter_context(patch.object(official_group_push, "configured_sender",
                                                     new=AsyncMock(return_value=self.sender)))
        self.direct = stack.enter_context(patch.object(zmws_official_push, "sender_for_group",
                                                      new=AsyncMock(return_value=self.sender)))
        self.send = stack.enter_context(patch.object(official_group_push, "send_messages", new=AsyncMock(
            return_value={"message_id": "receipt", "message_ids": ["receipt"], "bot_id": APP})))
        self.ctx = Context()
        self.personal = stack.enter_context(patch.object(self.ctx, "_send_original", new=AsyncMock(
            return_value=SimpleNamespace(msg_ids=[{"message_id": 875}]))))
        self.chain = m.MessageChain([m.Plain("测试")])

    async def test_only_subscribed_eligible_aliases_are_selected(self):
        self.assertEqual(await proactive.select_sessions([]), [])
        self.assertEqual(await proactive.select_sessions([Q1, P1, P1, P2, Q2]), [P1, P2])
        self.assertEqual(await proactive.select_sessions([Q1, P1], eligible=lambda s: s == Q1), [Q1])
        self.assertEqual(await proactive.select_sessions([Q1, P1], eligible=lambda _: False), [])
        self.assertEqual(await proactive.select_sessions([P1, "QQ@77777:GroupMessage:other"]),
                         [P1, "QQ@77777:GroupMessage:other"])

    async def test_concurrent_aliases_use_one_claim_and_receipt(self):
        results = await asyncio.gather(self.ctx.send_alert(P1, self.chain, "event"),
                                       self.ctx.send_alert(Q1, self.chain, "event"), return_exceptions=True)
        self.assertIn(True, results)
        self.send.assert_awaited_once()
        self.personal.assert_not_awaited()
        self.assertTrue(await self.ctx.send_alert(Q1, self.chain, "event"))
        self.assertTrue(await self.ctx.send_alert(P1, self.chain, "next-report"))
        self.assertEqual(self.send.await_count, 2)

    async def test_official_only_and_prefer_personal_and_denial(self):
        await self.ctx.send_alert(Q1, self.chain, "official")
        self.direct.assert_awaited_once_with("12345", require_proactive=True)
        self.route.return_value = None
        self.assertTrue(await self.ctx.send_alert(P1, self.chain, "fallback"))
        self.personal.assert_awaited_once_with(P1, self.chain)
        self.route.side_effect = LookupError("强制官机不可用")
        with self.assertRaises(proactive.AlertDeliveryStopped):
            await self.ctx.send_alert(P1, self.chain, "strict")
        self.gate.return_value = False
        with self.assertRaises(proactive.AlertDeliveryStopped):
            await self.ctx.send_alert(P1, self.chain, "blacklisted")
        self.assertEqual(self.personal.await_count, 1)

    async def test_missing_conflicting_and_changed_openid_are_not_sent(self):
        self.verified.return_value[(APP, "duplicate")] = "12345"
        for key in [Q1, "QQ@1234567:GroupMessage:notmapped"]:
            with self.assertRaisesRegex(proactive.AlertDeliveryStopped, "未核验"):
                await self.ctx.send_alert(key, self.chain, "ambiguous")
        self.direct.return_value = SimpleNamespace(self_id=APP), "wrong"
        with self.assertRaisesRegex(proactive.AlertDeliveryStopped, "mapping_changed"):
            await self.ctx.send_alert(Q2, self.chain, "remapped")
        self.send.assert_not_awaited()
        self.personal.assert_not_awaited()

    async def test_unknown_and_partial_results_never_fall_back_or_repeat(self):
        async def partial(_sender, _group, _messages, *, attempt):
            attempt["submitted"] = True
            raise TimeoutError("partial")

        self.send.side_effect = partial
        for session in (P1, Q1):
            with self.assertRaisesRegex(proactive.AlertDeliveryStopped, "unknown"):
                await self.ctx.send_alert(session, self.chain, "unknown")
        self.send.assert_awaited_once()
        self.personal.assert_not_awaited()
        self.route.return_value = None
        self.personal.return_value = SimpleNamespace(msg_ids=[{}])
        for _ in range(2):
            with self.assertRaisesRegex(proactive.AlertDeliveryStopped, "unknown"):
                await self.ctx.send_alert(P1, self.chain, "no_receipt")
        self.personal.assert_awaited_once()

    async def test_system_notices_send_to_configured_groups_once_per_occurrence(self):
        manager = SimpleNamespace(config={}, session_sender=SessionSender(self.ctx), _get_session_log_str=str)
        notices = MessageSystemNotificationService(manager)
        self.assertEqual(await notices.push_system_message("数据源离线"), 0)
        self.send.assert_not_awaited()
        for _ in range(2):
            self.assertEqual(await notices.push_system_message("数据源离线", [Q1, P1, P2]), 2)
        self.assertEqual([call.args[1] for call in self.send.await_args_list], ["12345", "23456"] * 2)

    async def test_native_official_payload_preserves_text_and_images(self):
        segments = proactive._official_message([m.Nodes([
            m.Node("bot", "预警", [m.Plain("公告"), m.Image.fromBase64("eA==")]),
            m.Node("bot", "预警", [m.Plain("下一条")]),
        ])])
        self.assertEqual([s.type for s in segments], ["text", "image", "text", "text"])
        self.assertEqual(segments[1].data["file"], "base64://eA==")

    async def test_normal_and_aggregated_alerts_share_each_event_claim(self):
        events = [EventEnvelope(EventIdentity(name, "source", "weather_alarm"), WeatherEvent(name, name))
                  for name in ("大风", "暴雨", "冰雹")]
        manager = SimpleNamespace(config={"target_sessions": [Q1, P1]}, session_sender=SessionSender(self.ctx),
                                  _get_session_log_str=str, evaluate_push_decision=lambda *args, **kw:
                                  SimpleNamespace(accepted=True), message_build_service=SimpleNamespace(
                                      build_message_async=AsyncMock(side_effect=lambda event, **kw:
                                          m.MessageChain([m.Plain(event.id)]))))
        normal = PushExecutionService(manager)
        result = await normal.execute(events[0])
        self.assertEqual(result["passed_sessions"], [P1])
        pipeline = EventPipeline(SimpleNamespace(message_manager=manager, session_config_manager=SimpleNamespace(
            list_target_sessions=lambda: [Q1], get_effective_config=lambda _: {
                "push_frequency_control": {"weather_aggregation": {"fill_nodes": False}}
            })))
        await pipeline._flush_weather_buffer(Q1, [WeatherBufferEntry(e) for e in events], {})
        self.assertEqual(self.send.await_count, 2)
        self.assertEqual(self.send.await_args.args[2][0].extract_plain_text(), "📋 气象预警聚合推送（共 2 条）\n\n暴雨\n\n冰雹")
        await pipeline._flush_weather_buffer(Q1, [WeatherBufferEntry(events[1])], {})
        await normal.execute(events[2])
        self.assertEqual(self.send.await_count, 2)

    async def test_failed_aggregate_is_not_requeued_or_replayed_as_normal(self):
        event = EventEnvelope(EventIdentity("雪", "source", "weather_alarm"), WeatherEvent("雪", "雪"))
        chain = m.MessageChain([m.Nodes([m.Node("b", "预警", []), m.Node("b", "预警", [m.Plain("雪")])])])
        self.send.side_effect = ConnectionError()
        with self.assertRaises(proactive.AlertDeliveryStopped):
            await self.ctx.send_alert(P1, chain, proactive.AlertBatch((proactive.event_key(event),)))
        with self.assertRaises(proactive.AlertDeliveryStopped):
            await self.ctx.send_alert(Q1, self.chain, proactive.event_key(event))
        self.send.assert_awaited_once()
