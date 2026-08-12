# 🏢 企业内部 OA / ERP 模板 — 使用说明

适用场景：公司内部管理系统，典型特征：**Session Cookie 登录 + 审批流 + 组织架构 + 管理员/普通用户权限分层**。
例如：OA 审批、HR 系统、CRM、进销存、ERP。

## 怎么用

把本文件夹下的 3 个 YAML 文件，复制到项目根目录的 `config/` 文件夹里覆盖。

然后按下面顺序改 5 处：

| 文件 | 要改的地方 | 怎么找 |
|------|-----------|--------|
| `environments.yaml` | 3 个 `base_url` | 👈 改 dev/test/prod 三个地址 |
| `auth.yaml` | `cookie_str` | 登录浏览器 → F12 → Network → 随便一个请求 → Request Headers → Cookie → 整串复制 |
| `auth.yaml` | `exclude_paths` | 加上你们系统登录页的路径 |
| `assertions.yaml` | `response_schema.fields` | 如果你们后端返回是 `{ code, msg, data }` 风格，对应改 message → msg |
| `assertions.yaml` | 最下面 2 个 `field_assertions` 例子 | 按你们模块改字段路径 |

⚠️ **OA 系统一般是 Cookie 模式**，所以这里用的是 Cookie 鉴权，不是 Bearer Token。
如果你登录成功后 Cookie 会变（有有效期），记得定期更新配置。

## 常见的「你可能要额外改」

- 如果你们系统不是 Cookie，而是 JWT Token：auth.yaml 换成 `type: bearer`
- 如果你们返回结构是 `{ resultCode, resultMsg, ... }`：搜 `response_schema` 改字段名
- 权限相关：在 `requirement_text` 里注明「管理员可以操作 xxx，普通用户只能看自己的」，LLM 会生成对应用例
