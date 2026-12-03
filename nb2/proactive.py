"""Group alerts share Qiqi's scheduled sender, verified group identity and operation journal."""
from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, fields
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from . import messages as m
from .session import decode_session


class AlertDeliveryStopped(RuntimeError):
    """A managed delivery ended. Do not retry or change transport."""


def _digest(parts):
    return sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def event_key(event):
    from ..core.services.identity.event_identity import resolve_report_num

    identity, domain = event.identity, event.event
    # received_at is local observation time. Public changes and final reports can
    # legitimately share a source event ID, sometimes even a report number.
    values = {item.name: getattr(domain, item.name) for item in fields(domain) if item.name != "metadata"}
    return _digest([identity.unique_key, resolve_report_num(event), identity.is_final,
                    identity.published_at, values])


@dataclass(frozen=True)
class GroupTarget:
    number: str
    personal: bool


@dataclass(frozen=True)
class AlertBatch:
    """A forwarded weather node with one headline followed by one node per event."""
    keys: tuple[str, ...]


def _accounts():
    try:
        from deploy.runtime_tools import qq_official_account
    except ModuleNotFoundError as exc:
        if exc.name not in {"deploy", "deploy.runtime_tools", "deploy.runtime_tools.qq_official_account"}:
            raise
        return None
    return qq_official_account


def _targets(sessions):
    accounts = _accounts()
    if accounts is None or not (app := accounts.qiqi_app_id()):
        return {}
    verified = {openid: number for (owner, openid), number in accounts.verified_group_numbers().items()
                if owner == app}
    counts = Counter(verified.values())
    targets = {}
    for session in sessions:
        try:
            adapter, bot, data = decode_session(session)
        except (AttributeError, ValueError):
            continue
        if data["private"] or data["channel"]:
            continue
        peer = data["id"]
        if adapter == "OneBot V11" and peer.isascii() and peer.isdecimal():
            targets[session] = GroupTarget(peer, True)
        elif adapter == "QQ" and bot == app:
            number = verified.get(peer)
            # An explicit OpenID of this app cannot silently bypass the group
            # gate when verification is missing or ambiguous.
            targets[session] = GroupTarget(number if number and counts[number] == 1 else "", False)
    return targets


async def select_sessions(sessions, eligible=None):
    """Choose one subscribed settings profile per real group before fan-out."""
    sessions = list(dict.fromkeys(sessions))
    if len(sessions) < 2:
        return sessions
    targets = await asyncio.to_thread(_targets, sessions)
    groups = {}
    for session, target in targets.items():
        if target.number:
            groups.setdefault(target.number, []).append(session)
    removed = set()
    for aliases in groups.values():
        if len(aliases) < 2:
            continue
        allowed = [s for s in aliases if eligible is None or eligible(s)]
        # The personal profile retains its exact subscribed sender for 'prefer'
        # if the official transport is unavailable before an attempt.
        selected = next((s for s in allowed if targets[s].personal), next(iter(allowed), None))
        removed.update(s for s in aliases if s != selected)
    return [s for s in sessions if s not in removed]


def _official_message(parts):
    from nonebot.adapters.onebot.v11 import Message, MessageSegment

    message = Message()
    for part in parts:
        if isinstance(part, m.Plain):
            message.append(MessageSegment.text(part.text))
        elif isinstance(part, m.Image):
            image = part.url
            if part.base64:
                image = "base64://" + part.base64
            elif part.path:
                image = Path(part.path).absolute().as_uri()
            message.append(MessageSegment.image(image))
        elif isinstance(part, m.Nodes):
            for index, node in enumerate(part.nodes):
                if index:
                    message.append(MessageSegment.text("\n\n"))
                message.extend(_official_message(node.content))
        elif not isinstance(part, m.Reply):
            raise ValueError(f"不支持的预警消息段 {type(part).__name__}")
    return message


@lru_cache(maxsize=1)
def _journal():
    from deploy.runtime_tools.operations import Journal

    return Journal("disaster-warning")


async def _publish_batch(batch, chain, operation, publish):
    nodes = chain.chain[0].nodes
    if len(nodes) != len(batch.keys) + 1:
        raise ValueError("聚合预警节点与事件数量不一致")
    claimed = []
    previous_unconfirmed = []

    async def claim_remaining(start):
        # A batch is capped at 20 by the plugin's aggregation settings. Nest
        # the member claims around one send so a crash also seals all siblings.
        for index in range(start, len(batch.keys)):
            async def with_member(_, position=index):
                claimed.append(position)
                return await claim_remaining(position + 1)

            result = await _journal().execute(operation(batch.keys[index]), with_member)
            if not result.get("replayed"):
                return result
            if result["status"] != "sent":
                previous_unconfirmed.append(index)

        if not claimed:
            return {"status": "sent"}
        heading = m.Node(nodes[0].uin, nodes[0].name,
                         [m.Plain(f"📋 气象预警聚合推送（共 {len(claimed)} 条）")])
        return await publish(m.MessageChain([m.Nodes([heading, *(nodes[i + 1] for i in claimed)])]))

    result = await claim_remaining(0)
    if previous_unconfirmed and result["status"] == "sent":
        return {"status": "partial", "reason": "previous_unconfirmed"}
    return result


async def deliver(session, chain, key, original):
    """Return None for standalone/unmanaged routes. Claim before any transport call."""
    target = (await asyncio.to_thread(_targets, [session])).get(session)
    if target is None:
        return None
    if not target.number:
        raise AlertDeliveryStopped("官机群映射未核验，本条预警已跳过")

    from deploy.runtime_tools.contracts import onebot_receipt
    from src.utils.official_group_push import configured_sender, send_messages
    from src.utils.zmws_official_push import sender_for_group

    group = target.number
    def operation(member_key):
        return {"operation_id": "disaster:" + _digest([group, member_key]), "target_type": "group",
                "target_id": int(group), "capability": "disaster:alert"}

    async def publish(message):
        from src.plugins.qi_group_admin.outbound_gate import is_group_send_allowed

        attempt = {}
        try:
            if not await is_group_send_allowed(int(group)):
                return {"status": "skipped", "reason": "group_policy"}
            sender = (await configured_sender(group) if target.personal
                      else await sender_for_group(group, require_proactive=True))
            if sender:
                if not target.personal:
                    _, app, data = decode_session(session)
                    if (str(sender[0].self_id), sender[1]) != (app, data["id"]):
                        return {"status": "skipped", "reason": "mapping_changed"}
                result = await send_messages(sender, group, [_official_message(message.chain)], attempt=attempt)
                return {"status": "sent", **result}
            if not target.personal:
                return {"status": "skipped", "reason": "official_unavailable"}
            attempt["submitted"] = True
            receipt = await original(session, message)
            ids = [onebot_receipt(part) for part in receipt.msg_ids]
            if ids and all(ids):
                return {"status": "sent", "message_ids": [item["message_id"] for item in ids],
                        "bot_id": decode_session(session)[1]}
            return {"status": "unknown", "reason": "missing_receipt"}
        except Exception as exc:
            return {"status": "unknown" if attempt.get("submitted") else "failed", "reason": type(exc).__name__}

    try:
        if isinstance(key, AlertBatch):
            result = await _publish_batch(key, chain, operation, publish)
        else:
            result = await _journal().execute(operation(key), lambda _: publish(chain))
    except Exception as exc:
        raise AlertDeliveryStopped(f"预警投递账本不可用（{type(exc).__name__}）") from exc
    if result["status"] != "sent":
        raise AlertDeliveryStopped(f"预警本次不再投递（{result['status']}，{result.get('reason', '')}）")
    return True
