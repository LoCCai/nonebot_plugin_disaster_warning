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
