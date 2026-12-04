# 2.1.3 干净重装说明

此包只包含插件运行代码、通用 Clash/sing-box 模板、配置结构、运行依赖及说明。
不含订阅原文、实际节点、个人配置、代理内核、运行数据、测试、工具或缓存。

## 删除旧插件前

1. 备份 AstrBot 中本插件的配置，尤其是 subscription_sources、access_token、runtime_dir、http_host、http_port、public_base_url 等。备份自行保管，不要公开。
2. 保留已有持久化目录及其文件。默认目录为 `/AstrBot/data/runtime/astrbot_plugin_sub_aggregator/`；如设置了 runtime_dir 或 ASTRBOT_SUBAGG_RUNTIME_DIR，以实际配置为准。
3. 如果本地订阅位于旧插件目录的 sub/ 等位置，先另行备份；删除插件代码也会删除这些文件。此包不会包含个人订阅。

## 安装

- 在 AstrBot 插件管理中使用本地 ZIP 安装；本 ZIP 使用标准插件文件名。
- 或将包内 astrbot_plugin_sub_aggregator 目录放到 `/AstrBot/data/plugins/` 下；main.py 应直接位于该插件目录，避免重复套目录。
- 如需手动安装依赖，在 AstrBot 使用的 Python 环境中执行 `python -m pip install -r requirements.txt`。包内只有运行依赖，不包含开发测试环境。
- 恢复此前的配置，并将 runtime_dir 明确设置到持久化的 `/AstrBot/data/...` 目录；容器部署也要保留对应数据卷。
- 保留原 access_token 才能继续使用旧订阅链接。未恢复时，插件会生成新 token。来源和本地文件路径也必须保持有效。

## 2.1.3 配置迁移

- 已删除 rule_profile 和 singbox_tun_enable，配置面板不再提供这两个开关。旧配置中即使仍有这两个键，也不会影响输出，无需因此删除整份配置。
- Clash DNS、规则、提供器、端口和入站始终来自 clash.yaml，节点统一注入 PROXY。
- sing-box DNS、路由和全部模板入站始终来自 singbox.json，节点统一注入 proxy selector。
- 如需更改上述静态设置，直接修改对应的无节点模板。直连和拒绝规则保留。
- 下次成功刷新后会发布完整模板生成的输出；升级时不会直接清空已有持久化输出。

## 已包含的修复

- 热重载后自动恢复订阅 HTTP；已有成功输出无需等待远程刷新即可提供。
- 刷新不再寻找或执行 Mihomo/sing-box 内核，无需在服务器上为插件部署这些二进制。
- 插件不管理 Cloudflare Tunnel；重装本插件不需要删除或修改 Tunnel 插件。

生产配置和用户数据不随本包分发。此说明不包含访问凭据。
