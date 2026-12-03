"""Tool discovery and execution for the QWeb chat host."""
from .nb2.runtime import latest_eew
from .nb2.tools import EEW


def definitions():
    return {EEW.name: EEW}


async def call(name, arguments, *, qq, thread, is_admin, confirmed):
    if not str(qq or "").strip():
        raise ValueError("请先在 QWeb 绑定 QQ。")
    if name != EEW.name or arguments:
        raise ValueError("未知的预警查询或参数")
    text = latest_eew()
    return text, {"text": text}, []
