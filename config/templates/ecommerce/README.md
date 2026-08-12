# 🛒 电商后端模板 — 使用说明

适用场景：B2C 商城、外卖平台、O2O 等，典型业务流程：**登录 → 浏览商品 → 加入购物车 → 下单 → 支付 → 查订单 → 退款**。

## 怎么用

把本文件夹下的 3 个 YAML 文件，复制到项目根目录的 `config/` 文件夹里覆盖（或者直接粘贴到原文件对应位置也行）。

然后按下面顺序改 5 处：

| 文件 | 要改的地方 | 怎么找 |
|------|-----------|--------|
| `environments.yaml` | 4 个 `base_url` | 搜索 👈 改，把 dev/test/staging/prod 四个地址换成你们公司的 |
| `auth.yaml` | `login.url` | 👈 改 登录接口地址 |
| `auth.yaml` | `login.body` | 👈 改 登录传的账号密码，改成你们测试账号 |
| `auth.yaml` | `token_path` | 调一次登录接口，看返回 JSON 里 token 在哪一层，填路径（点号分隔） |
| `assertions.yaml` | 最下面 `field_assertions` 里的业务字段 | 换成你们自己的分页/订单状态字段名 |

## 这套模板默认假设

- 鉴权：JWT Bearer Token（先调登录接口拿）
- 接口响应结构：`{ code, message, data }`
- 分页列表接口返回：`data.list + data.total + data.page`
- 订单状态枚举：`pending / paid / shipped / completed / cancelled`
- 生产环境：`read_only: true`，CLI 下不会真的执行

## 常见的「你可能要额外改」

- 如果你们订单状态枚举不一样：搜 `enum:` 改列表
- 如果你们分页字段不是 data.list / data.total：搜 `path: "data.list"` 改路径
- 如果你们响应结构是 `{ status, msg, result }` 这种：搜 `response_schema` 改字段名
- 如果你们不需要这么多环境：删掉 environments.yaml 里没用的块就行
