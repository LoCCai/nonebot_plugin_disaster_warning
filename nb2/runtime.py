"""Own exactly one warning service per NoneBot process."""
import asyncio

from ..main import DisasterWarningPlugin
from .host import Settings
from .transport import Context

_instance = None
_lock = asyncio.Lock()


def plugin():
    if _instance is None:
        raise RuntimeError("灾害预警服务尚未就绪")
    return _instance


async def _start():
    global _instance
    candidate = DisasterWarningPlugin(Context(), Settings.load())
    await candidate.initialize()
    _instance = candidate


async def _stop():
    global _instance
    if _instance is not None:
        instance, _instance = _instance, None
        await instance.terminate()


async def startup():
    async with _lock:
        if _instance is None:
            await _start()


async def shutdown():
    async with _lock:
        await _stop()


async def restart():
    async with _lock:
        await _stop()
        await _start()


def latest_eew():
    service = plugin().disaster_service
    if service is None:
        raise RuntimeError("灾害预警服务未启用")
    return service.get_eew_query_text()


_reload_task = None


async def schedule_restart():
    global _reload_task
    if _reload_task is None or _reload_task.done():
        _reload_task = asyncio.create_task(restart())
