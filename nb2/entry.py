"""Register upstream command handlers with real NoneBot dependencies."""
import asyncio
import inspect

from nonebot import get_driver, on_command, require
from nonebot.adapters import Bot, Event, Message
from nonebot.params import CommandArg
from nonebot.permission import SUPERUSER
from nonebot.plugin import PluginMetadata

require("nonebot_plugin_alconna")

from ..main import DisasterWarningPlugin
from .commands import catalog
from .runtime import plugin, shutdown, startup
from .tools import register_tools
from .qweb import mount_webui
from .host import logger
from .transport import Incoming, active_reply

HANDLERS = catalog(DisasterWarningPlugin)
ADMIN_COMMANDS = {
    "simulate_disaster", "disaster_restart", "disaster_reconnect", "clear_statistics",
    "toggle_push", "disaster_config", "set_location", "disaster_logs", "disaster_log_export",
    "toggle_message_logging", "clear_message_logs", "server_switch",
}
MENU = [
    dict(func=fn.command_name,
         qweb={"key": fn.__name__, "slug": "disaster-" + fn.__name__.replace("_", "-")},
         pmn_hidden=fn.__name__ in ADMIN_COMMANDS,
         pmn_triggers=[{"type": "command", "value": cmd}
                       for cmd in [fn.command_name, *sorted(fn.command_aliases)]],
         trigger_method="消息触发",
         trigger_condition="预警管理员" if fn.__name__ in ADMIN_COMMANDS else "普通成员可查询",
         brief_des=inspect.getdoc(fn) or fn.command_name,
        detail_des=inspect.getdoc(fn) or fn.command_name)
    for fn in HANDLERS
]
SESSION_COMMAND = "灾害预警会话"
MENU.append({
    "func": SESSION_COMMAND, "qweb": {"key": "session", "slug": "disaster-session"},
    "pmn_triggers": [{"type": "command", "value": SESSION_COMMAND}], "trigger_method": "消息触发",
    "trigger_condition": "当前会话成员", "brief_des": "查看当前会话的预警推送目标标识",
    "detail_des": "显示当前机器人的会话标识，供管理员配置订阅时使用。",
})
META = PluginMetadata(
    name="灾害预警", description="多数据源地震、海啸、气象与台风预警",
    usage="/灾害预警 查看菜单，/灾害预警会话 获取当前推送目标", type="application",
    homepage="https://github.com/LoCCai/nonebot_plugin_disaster_warning",
    supported_adapters={"~onebot.v11", "~onebot.v12", "~qq"},
    extra={"menu_data": MENU, "version": "1.6.8",
           "qweb": {"catalog_provider": True, "key": "disaster-warning", "slug": "disaster-warning",
                    "audience": "群聊、私聊与网页用户", "icon": "radio"},
           "pmn": {"inherit_func_template": True, "sort_order": 181, "menu_group": {
               "key": "utilities", "name": "查询与工具", "sort_order": 40,
               "description": "天气、铁路、域名、账号、百科和 API 查询工具。",
           }}},
)


async def send_host_menu(bot, event):
    try:
        from src.plugins.nonebot_plugin_picmenu_next.__main__ import render_menu
    except ImportError:
        return False
    try:
        menu, _, _ = await render_menu(bot, event, plugin_id="nonebot_plugin_disaster_warning")
    except Exception:
        logger.exception("七七菜单渲染失败，使用预警文字菜单")
        return False
    if menu is None:
        return False
    await menu.send(target=event, bot=bot)
    return True


def bind(fn):
    matcher = on_command(fn.command_name, aliases=fn.command_aliases, priority=5, block=True)
    arg_count = len(inspect.signature(fn).parameters) - 2

    @matcher.handle()
    async def run(bot: Bot, event: Event, args: Message = CommandArg()):
        text = args.extract_plain_text().strip()
        values = text.split(maxsplit=arg_count - 1) if arg_count and text else []
        instance = plugin()
        if not instance.config.get("enabled", True):
            await matcher.finish("灾害预警服务已禁用。")
        if fn.command_name == "灾害预警" and await send_host_menu(bot, event):
            return
        incoming = Incoming(bot, event, await SUPERUSER(bot, event))
        token = active_reply.set((asyncio.current_task(), incoming))
        try:
            async for result in fn(instance, incoming, *values):
                await instance.context.send_message(incoming.unified_msg_origin, result)
        finally:
            active_reply.reset(token)


for handler in HANDLERS:
    bind(handler)


@on_command(SESSION_COMMAND, priority=5, block=True).handle()
async def show_session(bot: Bot, event: Event):
    incoming = Incoming(bot, event, False)
    await bot.send(event, incoming.unified_msg_origin)


driver = get_driver()
driver.on_startup(startup)
driver.on_shutdown(shutdown)


@driver.on_startup
async def startup_tools():
    mount_webui(getattr(driver, "server_app", None))
    try:
        register_tools()
    except (ImportError, AttributeError, TypeError) as error:
        logger.warning("MoEllmChats 预警查询工具注册失败: %s", error)
