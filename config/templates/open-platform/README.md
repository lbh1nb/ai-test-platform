# 🔌 开放平台 / 对外 API 模板 — 使用说明

适用场景：**对外提供 API 给第三方开发者调用的平台**，典型特征：API Key 鉴权 + 严格限流 + 高性能要求 + 严格的固定响应结构。
例如：支付开放平台、地图/天气/短信 API、云服务 OpenAPI。

## 怎么用

把本文件夹下的 3 个 YAML 文件，复制到项目根目录的 `config/` 文件夹里覆盖。

然后按下面顺序改 4 处：

| 文件 | 要改的地方 | 怎么找 |
|------|-----------|--------|
| `environments.yaml` | 4 个 `base_url` | 👈 改 sandbox/prod 等地址 |
| `auth.yaml` | `api_key.key` | 👈 改：把你的 App Key 复制过来 |
| `auth.yaml` | `header_name` | 如果你们 API Key 自定义 Header 名，改这里 |
| `assertions.yaml` | `field_assertions` 里的配额/限流字段 | 换成你们开放平台返回的字段名 |

## 这套模板默认假设

- 鉴权：API Key + App ID 双 Header 模式
- 性能要求高：响应时间 ≤ 1 秒
- 严格响应码：2xx 才算成功
- 配额/限流字段：quota.remaining / rate_limit.remaining / rate_limit.limit
- 沙箱环境可以真执行，生产环境建议 read_only（只测 GET 查询接口）

## 常见的「你可能要额外改」

- 如果你们除了 API Key，还要签名（HMAC / RSA）：这种脚本里需要动态算签名，配置文件做不到，需要在生成的脚本里自定义一个 requests 签名 Session。可以在 `requirement_text` 里加一句说明，让 LLM 生成时考虑签名。
- 如果你们响应时间要求不严：把 `max_response_time` 改成 3
