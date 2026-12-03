"""Encode the bot and conversation in the upstream three-part session format."""
from urllib.parse import quote, unquote


def session_key(adapter, bot_id, target):
    platform = f"{quote(adapter, safe='')}@{quote(str(bot_id), safe='')}"
    kind = "FriendMessage" if target.private else "GroupMessage"
    peer = quote(str(target.id), safe="")
    if target.channel:
        kind = "DirectMessage" if target.private else "GuildMessage"
        peer = f"{quote(str(target.parent_id or ''), safe='')}/{peer}"
    return f"{platform}:{kind}:{peer}"


def decode_session(session):
    platform, kind, peer = session.split(":")
    adapter, bot_id = (unquote(part) for part in platform.split("@"))
    if kind not in {"GroupMessage", "FriendMessage", "GuildMessage", "DirectMessage"}:
        raise ValueError("未知的预警会话类型")
    channel = kind in {"GuildMessage", "DirectMessage"}
    parent, peer = peer.split("/", 1) if channel else ("", peer)
    if not (adapter and bot_id and peer):
        raise ValueError("预警会话缺少平台、机器人或目标 ID")
    return adapter, bot_id, dict(id=unquote(peer), parent_id=unquote(parent), channel=channel,
                                 private=kind in {"DirectMessage", "FriendMessage"})
