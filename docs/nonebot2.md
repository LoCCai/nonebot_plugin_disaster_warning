# 灾害预警 · NoneBot2

在机器人使用的 Python 环境里安装插件。

```bash
pip install "nonebot-plugin-disaster-warning @ git+https://github.com/LoCCai/nonebot_plugin_disaster_warning.git@qiqi"
playwright install chromium
```

在机器人项目的 `[tool.nonebot]` 中把 `nonebot_plugin_disaster_warning` 加到 `plugins`。启用 OneBot v11、v12 或 QQ 官方适配器。官机另装 `nonebot-adapter-qq`。插件在 NoneBot 启动时连接灾害数据源，关闭时释放连接与数据库。

首次启动会创建 `data/disaster_warning/config.json`，可用 NoneBot 配置项 `DISASTER_WARNING_DATA_DIR` 更改目录。数据源密钥、地域筛选和推送条件沿用仓库的 `_conf_schema.json`。设置具备使用权限的数据源后，可用 `/灾害预警重启` 重载配置。

1. 在要接收预警的群或私聊中发送 `/灾害预警会话`，复制机器人返回的完整会话标识。
2. 把标识作为字符串加入配置文件的 `target_sessions` 数组。多机器人部署中，每个标识绑定具体协议和机器人账号。
3. 用 `/灾害预警状态` 检查连接，用 `/地震预警查询` 查看当前 EEW 状态，用 `/灾害预警` 查看完整菜单。官机能否后台主动推送取决于账号和宿主投递权限，命令回复会使用原事件。

图片和合并消息经 UniSeg 投递。OneBot v11 使用原生合并转发，其他协议展开节点内容。管理操作沿用 NoneBot 超级用户与插件的 `admin_users`。宿主进程由部署方管理。独立 Web 管理台可在 `web_admin` 中配置。


## 七七与 QWeb

七七的 `/灾害预警` 调用宿主 PicMenu Next，独立安装时仍可打开文字菜单。QWeb 工作台为 `/qweb/disaster-warning/`，公共 API 网关挂载路径为 `/qweb/api/v1/plugins/disaster-warning/`。页面和预警状态要求宿主会员身份及绑定 QQ；插件清单要求管理员。独立管理台沿用自己的配置与认证。

宿主聊天加载 `nonebot_plugin_disaster_warning.qiqi_chat` 的 `definitions()` 与 `call(...)` 即可使用只读工具 `disaster_warning_eew`。已加载的 MoEllmChats 可自动注册同名工具。聊天与网页共用机器人当前收到的预警状态。QQ 官机的群与用户 OpenID 仅用于该机器人投递，QWeb 账号以宿主认证返回的绑定信息为准。

### 网页工作台

在已登录七七的浏览器打开 `/qweb/disaster-warning/`。宿主内嵌页使用同一路径下的 `embed`，两个挂载前缀支持相同功能。

| 入口 | 可用功能 |
| --- | --- |
| 实时监测 | 优先展示有生效预警的机构，以及地点、震级、发布时间和有效期。页面可见时每分钟刷新。 |
| 查询台 | 雷达单图与动图、降水预报、气象站与实况排行、空气质量与排行、地震目录、JMA 震央图、S-Net 实况、震源机制、地震动估算、台风路径，以及按地区、编号、颜色检索气象预警。可粘贴地震速报并填写预测点坐标，查看本地震动估算。输入关键词可定位查询项目，结果图可点击查看原图，亦可固定结果与下一次查询对照。 |
| 我的收藏 | 保存当前查询及参数，点击即可重跑。收藏保存在当前浏览器，按绑定账号区分。 |
| 历史记录 | 可组合筛选灾种、描述、来源、日期及演练或取消标记，翻页及导出本页 CSV。每条摘要仅含类型、描述、来源、时间、演练及取消标记。 |
| 管理 | 宿主管理员可查看运行时间、重连离线数据源，或暂停和恢复已配置会话的推送。写操作使用宿主会话的 CSRF 令牌。 |

可收藏页面直达地址，例如 `/qweb/disaster-warning/#query/radar-loop` 和 `/qweb/disaster-warning/#history/weather_alarm`。网页查询在当前 HTTP 请求内返回文字或图像。台风查询与群指令共用 EQSC 和本地资料回退，轨迹可用时附路径图。网页可查看服务状态及累计处理统计。群内的会话标识、管理指令仍在对应会话或管理入口使用。群号、订阅配置、投递记录、密钥和日志均未纳入会员历史接口。
