"""Member query catalogue and a request-local result channel for QWeb."""
from __future__ import annotations

import asyncio
import base64
import math
from contextlib import aclosing
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from ..plugin.commands.plugin_query_command_service import PluginQueryCommandService
from . import messages
from .host import ROOT


def field(key, label, *, choices=None, optional=False, hint="", kind="text", bounds=None, default=None):
    return dict(key=key, label=label, choices=choices, optional=optional, hint=hint,
                kind=kind, bounds=bounds, default=default)


def choice(key, label, *values, optional=False):
    return field(key, label, choices=values, optional=optional)


def number(key, label, low, high, default=None):
    return field(key, label, kind="number", bounds=(low, high), default=default)


def action(key, group, title, handler, *fields):
    return dict(key=key, group=group, title=title, handler=handler, fields=fields)


area = field("name", "雷达区域或站名", hint="全国、华南、深圳", default="全国")
product = choice("product_keyword", "累计降水产品", "24h", "6h")
station = field("keyword", "气象站名或站号", hint="怀集、59270")
province = field("province", "省份", optional=True, hint="留空查询全国")
timeslot = field("time_arg", "时次", optional=True, hint="例如 10时")
start = field("start", "开始日期", optional=True, kind="date")
end = field("end", "结束日期", optional=True, kind="date")
angles = (number("strike", "走向（°）", 0, 360), number("dip", "倾角（°）", 0, 90),
          number("rake", "滑动角（°）", -180, 180))
CATALOG = {item["key"]: item for item in (
    action("radar", "气象", "雷达实况", "handle_query_radar", area),
    action("radar-loop", "气象", "雷达动图", "handle_query_radar_gif", area),
    action("radar-sites", "气象", "雷达站点目录", "handle_query_radar_list"),
    action("rain", "气象", "降水量预报", "handle_query_precipitation", product,
           choice("hour_keyword", "预报时效（小时）", "最新", "6", "12", "18", "24", "48", "72", "96", "120", "144", "168")),
    action("rain-loop", "气象", "降水预报动图", "handle_query_precipitation_gif", product),
    action("station", "气象", "气象站实况", "handle_query_weather_real", station),
    action("station-history", "气象", "气象站近 24 小时", "handle_query_weather_history", station, timeslot),
    action("station-sites", "气象", "气象站目录", "handle_query_weather_station_list", province),
    action("rank", "气象", "气象排行", "handle_query_rank", choice("rank_keyword", "要素", "气温", "最低气温", "降水", "风速"),
           field("time_arg", "时段或时次", optional=True, hint="6小时、昨天15时")),
    action("aqi", "空气质量", "空气质量", "handle_query_aqi", field("keyword", "城市、省份或全国", hint="深圳"),
           choice("optional_a", "空气质量等级", "优", "良", "轻度污染", "中度污染", "重度污染", "严重污染", optional=True)),
    action("aqi-rank", "空气质量", "空气质量排行", "handle_query_aqi_rank", choice("direction", "排序", "最好", "最差", optional=True)),
    action("aqi-cities", "空气质量", "监测城市目录", "handle_query_aqi_city_list", province),
    action("earthquakes", "地震", "地震目录", "handle_query_earthquake_list", choice("source", "机构", "cenc", "jma"),
           field("count", "条数", kind="integer", bounds=(1, 50), default="9"), choice("mode", "显示", "text", "card")),
    action("jma", "地震", "日本震央分布", "handle_query_jma_hypo_list", start, end),
    action("jma-plot", "地震", "震央分布图", "handle_query_jma_hypo_plot",
           choice("projection", "投影", "经度纬度", "经度深度", "纬度深度", "经度时间", "纬度时间", "深度时间"), start, end),
    action("snet", "地震", "S-Net 海底测站实况", "handle_query_snet"),
    action("beachball", "地震", "震源机制球", "handle_generate_beachball", *angles),
    action("nodal-plane", "地震", "节面解析", "handle_parse_nodal_plane", *angles),
    action("ground-motion", "地震", "地震动估算", "handle_ground_motion_predict",
           number("lat", "震中纬度", -90, 90), number("lon", "震中经度", -180, 180),
           number("mag", "震级", 0, 10), number("depth", "震源深度（km）", 0, 800),
           number("target_lat", "预测点纬度", -90, 90), number("target_lon", "预测点经度", -180, 180),
           number("vs30", "Vs30（m/s）", 1, 5000, "600")),
    action("weather-alarm", "气象", "气象预警", "handle_query_weather_alarm",
           field("keyword", "地区或预警 ID", hint="例如 广东、深圳或预警编号", default="全国"),
           field("type", "预警类型", optional=True, hint="例如 暴雨、寒潮"),
           choice("color", "预警颜色", "红色", "橙色", "黄色", "蓝色", "白色", optional=True),
           choice("range", "时间范围", "近 72 小时", "全日期")),
    action("typhoon", "台风", "台风信息与路径", "handle_query_typhoon",
           field("keyword", "台风名称、编号或条数", hint="例如 巴威、202609 或 8", default="8", optional=True),
           choice("scope", "台风范围", "活跃", "全部"), choice("detail", "展示内容", "当前", "完整")),
    action("local-motion", "地震", "按速报估算本地震动", "handle_local_ground_motion_predict",
           field("quoted", "地震速报原文", kind="textarea", hint="粘贴带震中坐标、震级的速报"),
           number("lat", "预测点纬度", -90, 90), number("lon", "预测点经度", -180, 180)),
    action("status", "运行概况", "预警服务状态", "handle_disaster_status"),
    action("stats", "运行概况", "预警处理统计", "handle_disaster_stats"),
)}


def catalogue():
    return [{k: v for k, v in item.items() if k != "handler"} for item in CATALOG.values()]


def arguments(item, raw):
    if set(raw) - {f["key"] for f in item["fields"]}:
        raise ValueError("包含未知参数")
    args = []
    for f in item["fields"]:
        value = raw.get(f["key"], f["default"])
        if value is None and f["choices"] and not f["optional"]:
            value = f["choices"][0]
        if value is not None and not isinstance(value, str):
            raise ValueError("参数须为文本")
        value = (value or "").strip()
        if not value and f["optional"]:
            args.append(None)
            continue
        if f["kind"] == "textarea":
            if not value or len(value) > 4000 or any(ord(c) < 32 and c not in "\t\r\n" for c in value):
                raise ValueError("请填写 1 至 4000 字的地震速报")
            args.append(value)
            continue
        if not value or len(value) > 64 or any(ord(c) < 32 for c in value):
            raise ValueError(f"请填写有效的{f['label']}")
        try:
            if f["choices"] and value not in f["choices"]:
                raise ValueError()
            if f["bounds"]:
                n = float(value)
                if not math.isfinite(n) or not f["bounds"][0] <= n <= f["bounds"][1]:
                    raise ValueError()
                if f["kind"] == "integer":
                    value = int(value)
            if f["kind"] == "date":
                value = date.fromisoformat(value).isoformat()
        except (ValueError, OverflowError):
            raise ValueError(f"{f['label']}超出可用范围") from None
        if (item["key"], f["key"], value) in {
            ("weather-alarm", "range", "近 72 小时"), ("typhoon", "scope", "全部")
        }:
            value = None
        args.append(value)
    if item["key"] in {"jma", "jma-plot"}:
        first, last = args[-2:]
        if last and (not first or not 0 <= (date.fromisoformat(last) - date.fromisoformat(first)).days < 31):
            raise ValueError("日期须按先后顺序填写，最多 31 天")
    if item["key"] == "rain" and args[1] != "最新":
        hours = {6, 12, 18, 24} if args[0] == "6h" else set(range(24, 169, 24))
        if int(args[1]) not in hours:
            raise ValueError("所选时效不属于该降水产品")
    return args


class WebResult:
    """Capture yielded and forwarded messages inside one HTTP request."""
    unified_msg_origin = "qweb"
    chain_result = staticmethod(messages.MessageChain)

    def __init__(self, service):
        temp = getattr(getattr(service, "message_manager", None), "temp_dir", None)
        self.temp_dirs = {(ROOT / "temp").resolve()}
        if temp:
            self.temp_dirs.add(Path(temp).resolve())
        self.parts = []
        self.media_left = 16 * 1024 * 1024

    def get_self_id(self):
        return "0"

    def should_call_llm(self, _value):
        pass

    def image(self, component):
        if component.base64:
            if len(component.base64) > (self.media_left + 2) // 3 * 4:
                return None
            try:
                data = base64.b64decode(component.base64, validate=True)
            except ValueError:
                return None
        elif component.path:
            path = Path(component.path).resolve()
            if not any(root in path.parents for root in self.temp_dirs):
                return None
            with path.open("rb") as stream:
                data = stream.read(self.media_left + 1)
        else:
            return None
        if not data or len(data) > self.media_left:
            return None
        formats = ((b"\x89PNG\r\n\x1a\n", "png"), (b"GIF89a", "gif"), (b"GIF87a", "gif"), (b"\xff\xd8\xff", "jpeg"))
        mime = next((kind for prefix, kind in formats if data.startswith(prefix)), None)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime = "webp"
        if mime:
            self.media_left -= len(data)
            return f"data:image/{mime};base64," + base64.b64encode(data).decode("ascii")
        return None

    async def collect(self, components):
        for component in components:
            if isinstance(component, messages.Plain):
                value = str(component.text)
                if value.lstrip().startswith("❌"):
                    # Upstream errors can include request URLs, headers or disk paths.
                    value = "查询未取得结果，请检查查询条件、数据源或稍后重试。"
                self.parts.append({"text": value})
            elif isinstance(component, messages.Nodes):
                for node in component.nodes:
                    await self.collect(node.content)
            elif isinstance(component, messages.Image):
                src = await asyncio.to_thread(self.image, component)
                self.parts.append({"image": src} if src else {"text": "本次查询的图像不可用。"})

    async def send_message(self, _origin, chain):
        await self.collect(chain.chain)


async def run_query(plugin, item, args, *, quoted="", session="qweb"):
    service = plugin.disaster_service
    if service is None:
        raise RuntimeError("服务未就绪")
    sink = WebResult(service)
    sink.unified_msg_origin = session
    if quoted:
        sink.message_obj = SimpleNamespace(message=[messages.Reply("", quoted)])
    local = SimpleNamespace(context=sink, disaster_service=service, config=getattr(plugin, "config", {}),
                            _with_quote_reply=lambda event, parts: parts)
    shared_clients = PluginQueryCommandService(plugin)
    if item["key"] in {"rain", "rain-loop"}:
        local._precipitation_client = shared_clients._get_precipitation_client()
    if item["key"] in {"station", "station-history", "station-sites"}:
        local._weather_station_query_service = shared_clients._get_weather_station_service()
    if item["key"] in {"status", "stats"}:
        from ..plugin.commands.plugin_admin_command_service import PluginAdminCommandService

        handler = getattr(PluginAdminCommandService(local), item["handler"])
    else:
        handler = getattr(PluginQueryCommandService(local), item["handler"])
    async with aclosing(handler(sink, *args)) as results:
        async for chain in results:
            await sink.send_message("qweb", chain)
    return sink.parts


# Only public queries may be invoked without a platform administrator event.
MEMBER_QUERIES = {
    "地震列表查询": "earthquakes", "地震动预测": "ground-motion",
    "JMA震央分布": "jma", "JMA震央分布绘图": "jma-plot", "snet": "snet",
    "生成沙滩球": "beachball", "节面解析": "nodal-plane",
    "雷达": "radar", "雷达动图": "radar-loop", "雷达列表": "radar-sites",
    "降水量预报": "rain", "降水量预报动图": "rain-loop",
    "气温排行": "rank", "最低气温排行": "rank", "降水排行": "rank", "风速排行": "rank",
    "气象站实况": "station", "气象站历史": "station-history", "气象站列表": "station-sites",
    "空气质量": "aqi", "空气质量排行": "aqi-rank", "空气质量列表": "aqi-cities",
    "本地地震动预测": "local-motion", "灾害预警状态": "status", "灾害预警统计": "stats",
    "台风信息查询": "typhoon", "地震预警查询": "eew", "气象预警查询": "weather-alarm",
}


async def run_member_command(name: str, argument: str, *, quoted="", session="qweb"):
    """Run a public command using its verified canonical name and its original result channel."""
    from .runtime import plugin

    key = MEMBER_QUERIES.get(name)
    if key is None or not isinstance(argument, str) or len(argument) > 160:
        raise ValueError("未知预警查询或参数过长")
    values = argument.strip().split()
    if key == "eew":
        item = action(key, "地震", name, "handle_query_earthquake_warning")
    elif key == "local-motion":
        if not isinstance(quoted, str) or not quoted.strip():
            return [{"text": "请引用地震消息，发送「本地地震动预测 纬度 经度」。也可用「地震动预测」填写震中和预测点坐标。"}]
        if len(values) not in (0, 2):
            raise ValueError("请同时填写预测点的纬度、经度，或留空使用当前会话的监控点")
        item = action(key, "地震", name, "handle_local_ground_motion_predict",
                      field("lat", "纬度", kind="number", bounds=(-90, 90), optional=True),
                      field("lon", "经度", kind="number", bounds=(-180, 180), optional=True))
    elif key == "typhoon":
        item = action(key, "台风", name, "handle_query_typhoon",
                      *(field(option, "台风条件", optional=True) for option in ("a", "b", "c")))
    elif key == "weather-alarm":
        item = action(key, "气象", name, "handle_query_weather_alarm", field("keyword", "地区", optional=True),
                      *(field(option, "筛选条件", optional=True) for option in ("a", "b", "c")))
    else:
        item = CATALOG[key]
    if key == "rank":
        values.insert(0, name.removesuffix("排行"))
    fields = item["fields"]
    if len(values) > len(fields):
        raise ValueError("查询参数过多，请按菜单示例填写")
    raw = {field["key"]: value for field, value in zip(fields, values)}
    args = arguments(item, raw)
    if key == "local-motion":
        return await run_query(plugin(), item, args, quoted=quoted[:4000], session=session)
    return await run_query(plugin(), item, args)
