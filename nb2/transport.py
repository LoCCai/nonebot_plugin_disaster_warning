"""Translate replies on their original event and alerts on the configured route."""
from __future__ import annotations

import asyncio
import base64
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace

from nonebot import get_bot
from nonebot_plugin_alconna import uniseg

from . import messages as m
from .session import decode_session, session_key

active_reply = ContextVar("disaster_warning_reply", default=None)


class Incoming:
    def __init__(self, bot, event, admin):
        self.bot, self.event, self.admin = bot, event, admin
        target = uniseg.get_target(event, bot)
        self.private = target.private
        self.unified_msg_origin = session_key(bot.adapter.get_name(), bot.self_id, target)
        parts = [m.Plain(event.get_plaintext())]
        quoted = getattr(event, "reply", None)
        text = getattr(quoted, "message", None)
        if text:
            parts.insert(0, m.Reply(str(getattr(quoted, "message_id", "")),
                                    text.extract_plain_text() if hasattr(text, "extract_plain_text") else str(text)))
        self.message_obj = SimpleNamespace(message=parts, message_id=uniseg.get_message_id(event, bot))

    def is_admin(self):
        return self.admin

    def is_private_chat(self):
        return self.private

    def get_sender_id(self):
        return str(self.event.get_user_id())

    def get_self_id(self):
        return str(self.bot.self_id)

    def should_call_llm(self, _value):
        # NoneBot stops propagation through the matcher's block flag.
        pass

    def plain_result(self, text):
        return m.MessageChain([m.Plain(text)])

    def chain_result(self, parts):
        return m.MessageChain(parts)


def to_uniseg(parts, forward):
    msg = uniseg.UniMessage()
    for part in parts:
        if isinstance(part, m.Plain):
            msg.append(uniseg.Text(part.text))
        elif isinstance(part, m.Reply):
            if forward:
                msg.append(uniseg.Reply(str(part.id)))
        elif isinstance(part, m.Image):
            if part.base64:
                msg.append(uniseg.Image(raw=base64.b64decode(part.base64)))
            elif part.path:
                msg.append(uniseg.Image(path=Path(part.path)))
            else:
                msg.append(uniseg.Image(url=part.url))
        elif isinstance(part, m.Nodes):
            if forward:
                children = [uniseg.CustomNode(str(node.uin), node.name, to_uniseg(node.content, False))
                            for node in part.nodes]
                msg.append(uniseg.Reference()(*children))
            else:
                for index, node in enumerate(part.nodes):
                    if index:
                        msg.append(uniseg.Text("\n\n"))
                    msg.extend(to_uniseg(node.content, False))
        else:
            raise TypeError(f"无法投递消息段 {type(part).__name__}")
    return msg


class Context:
    def get_config(self):
        # SUPERUSER permissions are evaluated on the real event at dispatch time.
        return {}

    async def send_message(self, session, chain):
        active = active_reply.get()
        if active and active[0] is asyncio.current_task() and active[1].unified_msg_origin == session:
            incoming = active[1]
            bot, target = incoming.bot, incoming.event
            await to_uniseg(chain.chain, bot.adapter.get_name() == "OneBot V11").send(target, bot=bot)
        else:
            await self._send_original(session, chain)
        return True

    async def send_alert(self, session, chain, key):
        from .proactive import AlertDeliveryStopped, deliver

        try:
            routed = await deliver(session, chain, key, self._send_original)
        except AlertDeliveryStopped:
            raise
        except Exception as exc:
            raise AlertDeliveryStopped(f"预警群路由不可用（{type(exc).__name__}）") from exc
        if routed is None:
            return await self.send_message(session, chain)
        return routed

    async def _send_original(self, session, chain):
        adapter, bot_id, data = decode_session(session)
        bot = get_bot(bot_id)
        if bot.adapter.get_name() != adapter:
            raise ValueError("预警目标与在线机器人的协议不一致")
        target = uniseg.Target(**data, adapter=adapter, self_id=bot_id)
        return await to_uniseg(chain.chain, adapter == "OneBot V11").send(target, bot=bot)
