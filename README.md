# AstrBot 订阅聚合助手

一个面向 AstrBot 的多来源代理订阅聚合插件。

它可以读取远程订阅、本地文件和聊天上传文件，按内容识别 Clash/Mihomo YAML、sing-box JSON、Base64 订阅和常见分享链接，统一转换为规范化 Node List，再分别生成 Mihomo/Clash YAML、sing-box JSON 和对外纯分享链接 Node List，并通过本地 HTTP 服务提供订阅地址。


## 功能概览

- 支持远程 URL、本地文件、内联本地内容和 AstrBot 聊天文件
- 按内容识别输入，不依赖文件名、URL 后缀或响应头
- 支持 Clash/Mihomo YAML、sing-box JSON、Base64 订阅和常见代理分享链接
- 规范化与协议转换：VLESS 默认启用 `xudp`（未显式禁用 UDP 时）并清理无关字段；支持 Hysteria2 带单位带宽与端口跳跃、Shadowsocks `plugin-opts` 与 `udp-over-tcp`、Reality `short-id` 字符串引号保护与默认 uTLS；sing-box IPv4-only 模板自动跳过纯 IPv6 节点
- 支持多种代理协议转换：
  - VLESS
  - VMess
  - Trojan
  - Shadowsocks
  - Hysteria / Hysteria2
  - TUIC
  - AnyTLS
  - HTTP / SOCKS
  - WireGuard
- 节点规范化、语义指纹去重和稳定合并
- 数字越小的 `priority` 越优先；相同优先级保持配置顺序
- 生成三种输出：
  - Mihomo / Clash YAML
  - 基于模板的 sing-box JSON
  - 纯分享链接 Node List（每行一个原始 `ss://`、`vless://`、`vmess://` 等链接）
- 每个订阅源支持节点名称包含/排除正则
- 默认跳过缺少必要字段、非法 Reality 参数和无法适配的单个节点，并在刷新报告中说明原因
- 可通过全局 `strict_mode` 配置启用严格发布：来源或节点解析问题会阻止本次发布
- sing-box 支持多个独立节点 outbound 和手动选择
- Mihomo 默认使用单一 `PROXY` 手动选择组
- DNS、规则、端口和入站直接使用各自模板，不提供 profile 或入站启用开关
- 刷新失败时保留上一次成功输出
- 持久化节点状态、输出文件、元数据和运行日志
- 提供带 token 的 HTTP 订阅接口和健康检查接口

（因为我自己在实际使用中很少用到分流，如果很需要分流的话请告诉我）

## 工作流

```text
远程 URL / 本地文件 / 聊天上传文件
                │
                ▼
       内容检测与解码
                │
                ▼
  Clash YAML / Base64 / 分享链接解析
                │
                ▼
       协议适配与节点规范化
                │
                ▼
     按优先级合并并按指纹去重
                │
        ┌───────┴────────┐
        ▼                ▼
 Mihomo / Clash YAML   sing-box JSON
        │                │
        └───────┬────────┘
                ▼
       本地文件与 HTTP 订阅服务
```

核心代码按职责拆分：

```text
subagg/
├── subscription/       内容识别、协议适配、规范化、合并和输出
├── sources/            远程、本地和文件源处理
├── services/           刷新编排、变化通知和来源排序
├── state.py            持久化状态和输出文件
└── http_server.py      HTTP 订阅与健康检查
```

## 安装

将完整插件目录放入 AstrBot 的插件目录：

```text
AstrBot/data/plugins/astrbot_plugin_sub_aggregator/
```

目录至少应包含：

```text
astrbot_plugin_sub_aggregator/
├── main.py
├── _conf_schema.json
├── requirements.txt
└── subagg/
```

安装依赖：

```bash
python -m pip install -r requirements.txt
```

重载或重启 AstrBot 后，在插件配置中设置订阅源。

## 配置订阅源

### 远程订阅

```json
{
  "name": "example-remote",
  "source_type": "remote",
  "url": "https://example.invalid/subscription",
  "user_agent": "clash-verge",
  "priority": 100,
  "enabled": true,
  "notify_changes": true,
  "include_regex": "香港|日本",
  "exclude_regex": "过期|公告",
}
```

如果订阅服务要求特定 User-Agent，可以在单个来源上填写 `user_agent`。

来源筛选规则只匹配最终节点名称：`exclude_regex` 优先于 `include_regex`；包含为空表示不限制。缺少 `type/server/port`、Reality short-id 非法或分享链接适配失败的节点默认跳过，其他有效节点仍可发布。设置全局 `strict_mode` 为 `true` 后，这类解析问题会阻止本次发布。所有来源中真实存在且通过名称筛选的原始分享链接都会进入对外 Node List；不会把 Clash YAML 节点伪造反向转换为分享链接。


**！！不要把真实 token、密码或完整订阅地址提交到 Git 仓库。！！**

### 插件目录中的本地文件

推荐把文件手动放到插件目录下的 `sub` 文件夹：

```text
/AstrBot/data/plugins/astrbot_plugin_sub_aggregator/sub/XXXX
```

对应配置：

```json
{
  "name": "XXXX",
  "source_type": "local",
  "file_path": "sub/XXXX",
  "priority": 2,
  "enabled": true,
  "notify_changes": true
}
```

相对路径会相对于插件目录解析。也可以使用容器内的绝对路径：

```text
/AstrBot/data/plugins/astrbot_plugin_sub_aggregator/sub/XXXX
```

更新文件后执行：

```text
/subagg refresh
```

不需要再通过聊天框上传文件。

### 聊天上传文件

如果仍然希望通过 AstrBot 聊天上传，可以使用：

```text
/subagg localfile NAME
```

也支持本地路径或 HTTP(S) 地址：

```text
/subagg localfile NAME PATH_OR_URL
```

上传文件会被复制到持久化的 `local_sources` 目录，配置中保存文件路径而不是完整文件内容。

## 来源优先级与去重

来源使用数字 `priority` 表示优先级：

- `1` 比 `100` 优先
- 数字越小越早处理
- 相同优先级保持配置中的顺序
- 相同连接指纹重复出现时，先处理的来源获胜

示例：

```json
[
  {
    "name": "primary",
    "source_type": "local",
    "file_path": "sub/primary.yaml",
    "priority": 1,
    "enabled": true
  },
  {
    "name": "backup",
    "source_type": "remote",
    "url": "https://example.invalid/backup",
    "priority": 100,
    "enabled": true
  }
]
```

## AstrBot 命令

| 命令 | 作用 |
| --- | --- |
| `/subagg help` | 查看帮助 |
| `/subagg bind` | 绑定当前会话接收故障通知 |
| `/subagg url` | 查看带 token 的订阅地址 |
| `/subagg status` | 查看节点数、来源数、HTTP 和刷新状态 |
| `/subagg refresh` | 立即刷新所有启用的来源 |
| `/subagg list` | 查看已配置来源，不显示完整 URL |
| `/subagg add NAME URL` | 添加远程来源 |
| `/subagg localfile NAME` | 从聊天附件导入本地文件 |
| `/subagg localfile NAME PATH_OR_URL` | 从本地路径或 URL 导入文件 |
| `/subagg remove NAME` | 删除同名来源 |

## 输出与运行目录

生产环境建议将运行数据放在 AstrBot 的持久化数据目录，而不是插件代码目录：

```text
/AstrBot/data/runtime/astrbot_plugin_sub_aggregator/
```

主要文件包括：

```text
merged-subscription.yaml          # Mihomo / Clash 输出
merged-subscription.singbox.json  # sing-box 输出
merged-sub-HH-MM-node-list.txt   # 按刷新时间命名的内部规范化 JSONL Node List
merged-subscription.node-list.txt # 对外纯分享链接，每行一个真实原始链接
merged-subscription.metadata.json  # 输出元数据
state.json                         # 节点状态和指纹
subagg.log                         # 脱敏运行日志
```

插件 HTTP 服务默认监听：

```text
127.0.0.1:8077
```

路由形式：

```text
/sub/<access_token>/clash
/sub/<access_token>/singbox
/sub/<access_token>/node-list
/sub/healthz
```

`/sub/healthz` 用于 Tunnel 或反向代理健康检查，不包含访问 token。

### 插件热重载与 HTTP 恢复（2.1.1）

- HTTP 服务和后台任务在 AstrBot 的 `initialize()` 中启动；首次加载和单独热重载都能恢复监听，不依赖全局 `on_astrbot_loaded` 事件再次触发。
- 初始化幂等，重复加载事件不会创建多份刷新/看门狗任务。启动刷新在后台执行，HTTP 可以立即读取持久化目录中上次成功的订阅，不需要等待远程来源刷新。
- 卸载/重载时取消启动刷新、定时刷新和看门狗任务，关闭 HTTP 并释放端口；已停止的旧实例不会重新开启监听。
- 端口绑定失败或启动被取消时会清理未完成的服务；看门狗检查实际监听状态，并每 30 秒尝试恢复启用但未监听的服务。
- 原有 `http_host`、`http_port`、`access_token` 和订阅路由不变；生产环境继续使用明确配置的 `/AstrBot/data/...` 持久化目录。本插件不管理 Cloudflare Tunnel。

重载切换期间可能短暂中断，但不应持续不可用。若公网仍返回 502，先在 **cloudflared 所在的网络环境**请求已配置回源地址的 `/sub/healthz`：正常应返回 204。若回源正常而公网仍报错，再检查 Tunnel 的目标地址、容器网络和相关配置；不要重新生成访问 token，也不需要清空已发布订阅。

## Mihomo 与 sing-box 行为

### Mihomo / Clash

始终读取 `subagg/subscription/clash/clash.yaml`。该模板由 Clash 格式订阅提取，已剔除全部实际节点及旧分组，转换器只填充 `proxies` 和唯一 `PROXY` 组的成员。

- 仅保留一个 `PROXY` 手动选择组；不保留 url-test、load-balance、地区或业务分组。
- 保留原模板的 49 条路由规则及顺序：17 条 `DIRECT`、3 条 `REJECT`、29 条 `PROXY`，最终为 `MATCH,PROXY`。
- 原本直连的流量继续直连，包括原本默认直连的中国服务、中国 IP、Bilibili；Microsoft、Google 等其他业务规则统一使用 `PROXY`。
- 保留 20 个 MRS 规则提供器。这些是规则数据来源，不是节点订阅；DNS 地址中的旧分组参数及规则下载出站引用同步归一化，其他 DNS 参数不变。
- 保留源配置的代理端口、TUN、DNS/FakeIP、嗅探、NTP 和 profile 设置；模板内没有节点服务器、UUID 或密码。
- 源配置的 HTTP/SOCKS/mixed 端口分别为 7890/7891/7892，生成时不改写模板监听端口。

**2.1.3 起删除 `rule_profile` 配置和旧 profile 生成器**，不再提供 `metacubex` / `minimal` 模式选择。DNS、规则提供器和路由规则只以当前模板为准；旧配置中的该键即使保留也不会再生效。

历史版本的默认模板与 minimal 配置曾使用虚构节点通过本地 Mihomo `v1.19.30` 的 `-t` 检查；minimal 模式现已删除，该历史检查不等于验证了真实节点连通性或规则集运行时下载。

### sing-box

生成的 sing-box 配置来自 `subagg/subscription/singbox/singbox.json`。转换器只注入节点 outbound，并保留模板中的 DNS、route、inbounds、NTP、experimental 和 services 等固定字段。

新模板已去掉业务、地区和自动测速分组，仅保留：

- `proxy`：唯一的手动 selector；所有可转换节点都注入此组，默认选择第一个节点。
- `direct`：独立的直连 outbound。
- 不生成 URLTest，也不为 Microsoft、Google 等服务分别维护节点列表。

分组移除不等于移除路由规则：

- 保留原模板的 34 条路由规则、匹配条件和顺序，4 条 `reject` 规则保持不变。
- 原有直连流量继续走 `direct`，包括原本默认直连的 Bilibili、中国服务/中国 IP，以及模板中的其他直连规则。
- Microsoft、Google、AI、Netflix、Telegram 等其余业务规则统一走 `proxy`，`route.final` 也为 `proxy`。
- DNS 服务器标签、DNS 规则与 DNS `final` 不改名；DNS 及规则下载等位置引用的出站标签同步改为 `proxy` 或 `direct`。

**2.1.3 起删除 `singbox_tun_enable` 配置及清空入站的分支**。模板自身的 DNS/FakeIP、NTP、DNS/mixed/TUN 入站及 API 设置始终保留；旧配置中的该键即使为 `false` 也不会再改写模板。需要变更入站时直接修改 `singbox.json`。

本次只简化出站分组，不改变规则集内容，也不证明实际节点连通性、DNS 行为或客户端端口可用性。插件刷新不执行核心配置校验，客户端兼容性与历史开发检查见下方“模板与内核”。

### 配置迁移（2.1.3）

配置面板已移除 `rule_profile` 和 `singbox_tun_enable`。升级或重装时无需为了这两个旧键删除整份配置；旧键会被忽略，仍应保留订阅来源、`access_token`、HTTP 监听设置和持久化 `runtime_dir`。输出会在下次成功刷新时切换为完整模板，旧的持久化输出不会在升级时直接被清空。

## 失败处理

刷新过程中如果某个来源失败，插件会：

1. 记录来源级错误
2. 保留上一次成功的 Mihomo、sing-box 和 Node List 输出
3. 在刷新结果中显示失败来源
4. 不用不完整结果覆盖已发布配置

默认模式下，单个非法节点、目标协议不支持的节点和失败来源会记录在刷新报告中；只要仍有可用节点，就允许发布其余有效来源。目标渲染器独立过滤：Clash 不支持的节点不会阻断 sing-box，反之亦然。未知或实验性协议会保留在内部 JSONL Node List，但会从不支持它的目标配置中跳过。如果最终没有任何目标可用节点，刷新失败且不发布空配置。

启用全局 `strict_mode` 后，任意来源/节点解析问题都会阻止本次发布。插件完成解析、合并和配置生成后，由 `StateStore` 原子替换输出和状态文件；不再查找或执行 Mihomo / sing-box 内核，也不会因服务端未安装内核而拒绝发布。

## 模板与内核

- `subagg/subscription/clash/clash.py` 读取 `clash.yaml`，注入 Mihomo 节点并保留当前通用模板的 DNS、profile、规则和固定字段。
- `subagg/subscription/singbox/core.py` 只负责把单个规范化节点转换为 sing-box outbound，并对无法安全转换的协议返回明确原因。
- `subagg/subscription/singbox/singbox.py` 读取 `singbox.json`，调用单节点转换器，维护 selector 引用并保留模板固定结构。
- **2.1.2 起移除发布前内核检查**：删除 `subagg/core_validation.py` 和刷新流程中的调用；运行插件无需部署 Mihomo 或 sing-box 二进制，`MIHOMO_CORE` / `SINGBOX_CORE` 不再参与刷新。
- `subagg/subscription/singbox/core.py` 是节点格式转换器，不是可执行内核校验模块，继续保留。生成配置的客户端兼容性由实际使用的客户端处理；开发者仍可独立执行配置检查，但它不属于插件刷新/发布流程。

**已验证核心版本**：2026-10-06 核对本地核心已更新为 sing-box `1.14.2`。历史版本的模板默认入站和关闭全部入站两种配置曾使用虚构节点通过 `check -c`，其中入站关闭开关已在 2.1.3 删除；VLESS、VMess、Hysteria2、AnyTLS 转换结果也通过了实际核心校验。旧 `1.13.18` 不支持 `route.rule_set[].http_client` 的问题已通过本次核心更新解决，无需删改模板功能。以上是独立开发验证的历史结果，不再作为插件运行或发布的前置条件；配置检查通过不代表真实节点、DNS 或规则集下载已验证。

运行日志只记录错误类型、来源名和统计信息，不应写入完整订阅内容、节点密码或 token。

## 开发与验证

安装开发依赖后运行测试：

```bash
python -m pip install -r requirements.txt
pytest -q
python -m compileall .
```

项目测试覆盖：

- 内容识别和 Base64 解码
- 各协议分享链接适配
- 节点规范化和指纹去重
- 来源优先级
- 模板专属输出与旧 profile/入站开关失效的回归测试
- 模板保留、目标独立跳过、无内核环境发布，以及独立的可选 sing-box 开发验证
- 本地文件来源
- 远程请求和重试
- HTTP 订阅路由、热重载恢复、启动失败重试与任务清理
- 插件生命周期相关方法

## 安全边界

请不要提交以下内容：

- 真实订阅 URL 和 token
- UUID、密码、私钥和 Cookie
- 完整运行日志
- 包含真实节点信息的测试样本
- 服务器 SSH 信息

建议使用：

- `example.invalid` 等占位域名
- 脱敏后的节点样本
- 独立的本地配置文件
- 环境变量或部署平台的 secret 管理

这个插件会读取并转换第三方订阅内容，但不会替你验证每个节点的可用性，也不保证上游订阅长期稳定。

## 项目定位

这个项目的核心不是简单下载一个订阅文件，而是把多个不稳定、格式不同的来源，转换成稳定、可验证、可回滚的本地配置发布流程：

```text
来源接入 → 内容识别 → 协议转换 → 节点合并 → 配置生成 → HTTP 发布 → 客户端验证
```

它适合作为：

- AstrBot 插件示例
- Python 异步网络服务练习
- 代理协议适配和配置生成项目
- 个人基础设施自动化项目
- 订阅解析、持久化和故障恢复的实践案例

## License

本项目采用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 授权，完整文本见 [`LICENSE`](LICENSE)。使用或再发布本项目时请保留署名、许可证链接和变更说明，并以相同方式共享衍生版本。
