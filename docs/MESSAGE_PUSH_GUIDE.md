# 消息推送管理指南

作者：影子（Yingzi）　版本：v2.7　适用版本：django-layuix 3.1.35+

## 结论

【事实】内置消息推送管理，支持企业微信、钉钉、飞书、邮箱、通用 Webhook 与对外 API 六种渠道，支持模板绑定、变量替换、@人、多渠道批量发送与发送记录。
【事实】页面采用"左侧渠道/模板列表 + 右侧配置抽屉 + 发送弹窗 + 发送记录"的交互结构。
【判断】这是通知发送基础设施，不提供站内消息中心；现有 SSE 仅用于系统信息实时推送（`/system/info/stream/`），不是通知通道。

## 页面入口

```text
系统管理 → 消息推送
/static/layui/pages/message.html
```

权限码：

- `message:view`：查看渠道、模板与发送记录
- `message:edit`：新增、编辑、删除渠道与模板
- `message:send`：测试与发送消息

## 渠道配置

| 渠道 | 必填配置 | 可选配置 |
|---|---|---|
| 企业微信 `wecom` | `webhook` | 绑定模板 |
| 钉钉 `dingtalk` | `webhook` | `secret`、`timeout`、绑定模板 |
| 飞书 `feishu` | `webhook` | 绑定模板 |
| 邮箱 `email` | `recipients` | `from_email`、绑定模板 |
| 通用 Webhook `webhook` | `url` | `headers`、`body_json`、`timeout`、绑定模板 |
| 对外 API `api` | `endpoint` | `token`、`headers`、`body_json`、`timeout`、绑定模板 |

**邮箱收件人**支持"平台用户/自定义邮箱"标签式选择，存储格式：

```json
[{"type": "user", "id": 1}, {"type": "email", "email": "ops@example.com"}]
```

发送时实时查库取用户邮箱并去重。兼容历史逗号分隔字符串与"用户名 (邮箱)"格式。

**发件人**默认取系统配置 `mail_config` 的 `default_from_email`（见 README 系统配置章节）。

**Webhook / 对外 API**：

- `url` / `endpoint` 必须是以 `http://` 或 `https://` 开头的完整接收地址（不是查看页面）
- `headers` 是 JSON 对象字符串；键必须是 ASCII（HTTP 协议限制），值中的非 ASCII 字符会自动按 RFC 3986 URL 编码（如 `测试验证test123` → `%E6%B5%8B%E8%AF%95%E9%AA%8C%E8%AF%81test123`），发送结果中提示已编码的键名
- 对外 API 的 `token` 是**目标接口要求的鉴权令牌**，发送时自动加请求头 `Authorization: Bearer <token>`
- **请求头与 JSON 正文在表单中左右并排显式输入**
- 请求体：留空 `body_json` 时使用标准消息体 `{"subject":"...","content":"...","source":"django-layuix","timestamp":123}`；填写 `body_json` 后完全替代标准消息体，支持 `{{变量}}`，中文正文 UTF-8 正常传输
- HTTP 客户端统一使用 `httpx` 共享连接池（重定向默认关闭、gzip、超时控制）；3xx 重定向由 `_http_post` 逐跳手动校验，不启用客户端自动跟随
- **SSRF 防护**：外发前由 `_resolve_safe_ip` 解析并校验公网 IP，连接时锁定该 IP（HTTP `Host` / HTTPS `SNI` 保留原域名），防止 DNS 重绑定绕过校验。明确拒绝私网、回环、链路本地（含 `169.254.169.254`）、IPv4-mapped IPv6（如 `::ffff:127.0.0.1`）、多播、未指定与保留地址。若目标返回 3xx，由 `_http_post` 逐跳重新校验协议与内网 IP（最多 5 跳），跨域时剥离鉴权头，且禁止 HTTPS→HTTP 降级
- **Headers 编码**：键必须 ASCII；中文等值自动 URL 编码（RFC 3986），接收方需 URL decode 才能还原原文；如需原样中文请放入消息正文

【测试】新增真实调用 `_resolve_safe_ip`（经 `_validate_webhook_url`）的回归测试，直接断言私网、回环、链路本地（含 `169.254.169.254`）、IPv4-mapped IPv6（如 `::ffff:127.0.0.1`）、多播/未指定/保留地址均被拒绝；不再只 mock 判定函数。重定向链与主机白名单仍使用 mock 网络行为的单测。

**Webhook 自定义请求体示例**（渠道配置 → 左侧请求头、右侧 JSON 正文）：

```json
// 请求头（左侧输入框）：键英文，值含中文时自动编码
{"X-App": "demo", "X-Env": "production"}

// JSON 正文（右侧输入框）：中文直接写，{{变量}} 在发送时替换
{
  "event": "task.finished",
  "message": "任务 {{task_name}} 已完成，负责人 {{owner}}",
  "result": {"total": "{{total}}", "status": "success"}
}
```

发送时传入变量（POST `/admin/api/rbac/message/send/`）：

```json
{
  "channel_ids": [12],
  "variables": {"task_name": "数据同步", "owner": "张三", "total": "128"},
  "content": "兜底正文（body_json 有值时不会发送标准消息体）"
}
```

实际发出的 HTTP 请求体（中文原样保留，变量已替换）：

```json
{
  "event": "task.finished",
  "message": "任务 数据同步 已完成，负责人 张三",
  "result": {"total": "128", "status": "success"}
}
```

【事实】`body_json` 先解析为 JSON 对象再渲染变量，变量值含引号、反斜杠时不会破坏 JSON 结构；接收方需按 JSON 解析请求体。留空 `body_json` 时发送标准消息体。

【事实】消息推送始终真实投递，**不提供预览模式**（`dry_run` 已移除）。如需验证配置，用渠道"测试"按钮会真实发送一条测试消息。

【安全】API 返回渠道配置时对 `token`、`secret`、`password`、`api_key`、`access_key`、`webhook`、`url`、`endpoint`、`authorization`、`cookie` 等字段脱敏为 `******`；`headers` 明文展示便于排查，但内部 `Authorization`/`Cookie`/`Token`/`Secret` 值仍脱敏。保存时若值仍为 `******`，服务端保留原值。外发 URL 仅允许 http/https，并拒绝私网、回环、链路本地（含 `169.254.169.254`）、IPv4-mapped IPv6（如 `::ffff:127.0.0.1`）、多播、未指定与保留地址；可通过 `LAYUIX_MESSAGE_ALLOWED_HOSTS` 设置主机白名单。

【边界】第三方响应正文不会进入异常、API 响应或 `MessageSendLog.error`；失败只返回安全错误类别（如 `HTTP 500`）与 `request_id`，未知异常的堆栈仅写服务端日志。

## 消息模板

模板格式：`markdown` / `html` / `text`，正文支持 `{{变量名}}` 占位符，变量名从正文自动识别。

- `is_default`：同类型同租户下只保留一个默认模板
- `default_values`：JSON 对象，为未填变量提供兜底值；显式传入的变量优先
- 渠道可绑定模板；发送时优先级：**显式选择 > 推送目标渠道绑定 > 默认模板**

初始化默认模板：

```bash
python manage.py init_menu          # 建库后首次执行，init_menu 只含 mail_config，不创建默认模板
python manage.py init_message_templates   # 单独创建默认模板（幂等，--force 更新）
```

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/message/channels/` | 渠道分页列表 |
| POST | `/admin/api/rbac/message/channels/create/` | 新增渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/update/` | 更新渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/delete/` | 软删除渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/test/` | 真实发送测试消息（已移除仅预览） |
| GET | `/admin/api/rbac/message/templates/` | 模板分页列表 |
| POST | `/admin/api/rbac/message/templates/create/` | 新建模板 |
| POST | `/admin/api/rbac/message/templates/<id>/update/` | 更新模板 |
| POST | `/admin/api/rbac/message/templates/<id>/delete/` | 软删除模板 |
| POST | `/admin/api/rbac/message/send/` | 向一个或多个渠道发送消息 |
| GET | `/admin/api/rbac/message/logs/` | 发送记录分页列表 |

批量发送示例：

```json
{
  "channel_ids": [1, 2],
  "template_id": null,
  "subject": "构建失败",
  "content": "项目 demo 的构建任务失败，请及时处理。",
  "variables": {"project": "demo"},
  "at": {"user_ids": ["ou_abc"], "mobiles": [], "all": false}
}
```

`channel_ids` 为推送目标（渠道实例）列表；兼容单个 `channel_id` / `channel_code`。返回 `{"results": [...], "total": 2, "success": 2}`，每个渠道独立发送并记录日志。

## 发送记录

每次测试或发送都会写入 `sys_message_send_log`，记录渠道、标题、内容摘要、接收人、目标、状态、错误、请求标识与耗时。支持按渠道类型/状态筛选。

## @人能力

| 渠道 | 实现 |
|---|---|
| 钉钉 | markdown/text 均支持 `atMobiles`/`atUserIds`/`isAtAll`，正文追加 `@手机号/@userId` |
| 企微 | markdown 用 `<@userid>`；text 用 `mentioned_list`/`mentioned_mobile_list` |
| 飞书 | 卡片 `lark_md` 用 `<at id=ou_xxx></at>`、`<at id=all></at>`；自定义机器人仅支持 open_id |

前端"是否@所有人"为开关，按渠道类型显示对应输入项。

## 实现边界

【本期不做】站内消息中心、失败自动重试、异步队列。需要异步发送时可结合 Celery/django-Q，在 worker 中调用同一 API 或服务函数。
