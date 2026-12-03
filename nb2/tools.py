"""Read-only warning query shared with MoEllmChats and the QWeb host."""
from dataclasses import dataclass
from importlib import import_module

from nonebot import get_plugin

from .runtime import latest_eew


@dataclass(frozen=True)
class WarningTool:
    name: str = "disaster_warning_eew"
    description: str = "查询机器人当前收到的各机构地震预警及数据源状态。"
    effect: str = "read_only"
    permission: str = "user"
    timeout_seconds: float = 10.0

    @property
    def parameters(self):
        return {"type": "object", "properties": {}, "additionalProperties": False}

    def schema(self):
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters,
        }}


EEW = WarningTool()


def register_tools():
    plugin = get_plugin("nonebot_plugin_moellmchats")
    if not plugin:
        return
    host = plugin.module
    if hasattr(host, "ToolSpec") and hasattr(host, "register_tool"):
        registry = import_module(f"{host.__name__}.tool_contracts").tool_registry
        if registry.get(EEW.name) is None:
            async def handler(*, _tool_context):
                return host.ToolResult(text=latest_eew())

            host.register_tool(host.ToolSpec(name=EEW.name, description=EEW.description, parameters=EEW.parameters,
                                             handler=handler, effect=host.ToolEffect.READ_ONLY,
                                             permission=EEW.permission, timeout_seconds=EEW.timeout_seconds))
    else:
        registry = import_module(f"{host.__name__}.tool_manager").tool_manager.custom_tools

        async def native(_event=None, _bot=None):
            return {"text": latest_eew()}

        registry.setdefault(EEW.name, {"name": EEW.name, "description": EEW.description,
                                      "parameters": EEW.parameters, "func": native})
