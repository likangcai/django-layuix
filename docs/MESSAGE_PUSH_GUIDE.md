# 消息推送管理指南

作者：影子（Yingzi）　版本：v1.0　适用版本：django-layuix 1.18.0+

## 结论

【事实】1.18.0 起内置消息推送管理，支持企业微信、钉钉、飞书、邮箱、通用 Webhook 与对外 API 六种渠道。
【事实】页面采用“渠道卡片 + 配置抽屉 + 发送记录”的交互结构，参考 testhub 等测试平台的渠道管理体验。
【判断】这是通知发送基础设施，不提供站内消息中心；现有 SSE 仅用于系统信息实时推送（`/system/info/stream/`），不是通知通道。

## 页面入口

```text
系统管理 → 消息推送
/static/layui/pages/message.html
```

权限码：

- `message:view`：查看渠道与发送记录
- `message:edit`：新增、编辑、删除渠道
- `message:send`：测试与发送消息

## 渠道配置

| 渠道 | 必填配置 | 可选配置 |
|---|---|---|
| 企业微信 `wecom` | `webhook` | — |
| 钉钉 `dingtalk` | `webhook` | `secret`、`timeout` |
| 飞书 `feishu` | `webhook` | — |
| 邮箱 `email` | `recipients` | `from_email` |
| 通用 Webhook `webhook` | `url` | `headers`、`timeout` |
| 对外 API `api` | `endpoint` | `token`、`headers`、`timeout` |

`recipients` 支持字符串逗号分隔或 JSON 数组。`headers` 使用 JSON 对象字符串。

【安全】API 返回渠道配置时会对 `token`、`secret`、`password`、`api_key`、`access_key`、`webhook`、`url`、`endpoint`、`headers`、`authorization` 等字段脱敏为 `******`。保存时若值仍为 `******`，服务端保留原值。外发 URL 仅允许 http/https，并拒绝私网、回环、链路本地与保留地址；可通过 `LAYUIX_MESSAGE_ALLOWED_HOSTS` 设置主机白名单。生产环境建议通过环境变量注入配置，不要把敏感值提交到代码库。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/message/channels/` | 渠道分页列表，支持 `keyword`、`channel_type`、`enabled` |
| POST | `/admin/api/rbac/message/channels/create/` | 新增渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/update/` | 更新渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/delete/` | 软删除渠道 |
| POST | `/admin/api/rbac/message/channels/<id>/test/` | 配置测试，仅预览不发真实请求 |
| POST | `/admin/api/rbac/message/send/` | 发送消息，可设 `dry_run=true` |
| GET | `/admin/api/rbac/message/logs/` | 发送记录分页列表 |

发送示例：

```json
{
  "channel_id": 1,
  "subject": "构建失败",
  "content": "项目 demo 的构建任务失败，请及时处理。",
  "recipients": "ops@example.com",
  "dry_run": false
}
```

## 发送记录

每次测试或发送都会写入 `sys_message_send_log`，记录渠道、标题、内容摘要、接收人、状态、错误、请求标识与耗时。发送记录支持软删除。

## 实现边界

【本期不做】站内消息中心、消息模板变量引擎、失败自动重试、多渠道并发群发。需要异步发送时可结合 Celery/django-Q，在 worker 中调用同一 API 或服务函数。
