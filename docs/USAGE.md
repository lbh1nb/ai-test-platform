# AI 测试效能平台 — 普通人也能看懂的使用指南

> 当前版本：**v1.1.0**
>
> 本指南的目标只有一个：**让你 30 分钟内把这个工具用到你们公司的真实项目上。**
>
> 不扯术语、不说架构、不讲概念，直接告诉你「复制什么、粘贴到哪里、改哪几个字段」。

---

## 目录

- 10 分钟上手：一个完整的电商下单测试案例（从第 1 步走到第 6 步）
- 第 1 步：把工具跑起来（3 分钟，双击一个文件就行）
- 页面分析模式（新）：输入页面 URL，自动识别表单、智能填充、抓取接口、生成用例
- 快速开始（6 步引导流程，所有配置在页面上填）
- 第 3 步：接入你们公司的真实项目（在浏览器页面里完成）
  - 3.1 先准备 2 个东西：需求文档 + Swagger 文件
  - 3.2 在页面上配置「环境」：告诉工具测哪个地址
  - 3.3 在页面上配置「登录/鉴权」：让脚本有权限调接口
  - 3.4 一键加载企业模板（不知道怎么配？直接套模板）
  - 3.5 一键执行 + 看报告
- 第 4 步：接入 Jenkins / GitLab CI（让它每天自动跑）
- 第 5 章：业务链路测试（v0.9.0 新功能，多接口串起来测）
  - 5.1 什么是业务链路测试
  - 5.2 快速上手
  - 5.3 十条 Case 教程
- 附录 A：3 套现成的企业模板说明
- 附录 B：踩坑问答（报 401 / 报错 / 不会用 全在这）

---

## 10 分钟上手：一个完整的电商下单测试案例

> 这一章带你用一个**电商下单**的真实例子，把 quickstart 页面的 6 步引导流程完整走一遍。
> 每一步都标了【截图位置】，方便你对照页面操作或制作培训材料。

**案例背景**：你们要测一个电商后台的「下单」功能，测试环境地址是 `http://192.168.1.100:8080`，接口需要先登录拿 Token。

### 第 1 步：你要测什么？

1. 在需求输入框里粘贴下面这段需求描述：

```text
需求：电商下单模块
1. 用户可以查询商品详情（含库存）
2. 用户可以创建订单，下单时校验库存，库存不足返回错误
3. 用户可以对未支付订单发起支付
4. 用户可以查询自己的订单详情
```

2. 点击「**AI 识别功能点**」，AI 会拆出 4 个功能点：查询商品、创建订单、支付订单、查询订单。
3. 4 个功能点全部勾选。

【截图位置：第 1 步页面 — 需求输入框 + 下方「AI 识别功能点」按钮 + 识别出的功能点勾选列表】

### 第 2 步：涉及哪些接口？

用**方式二（从浏览器复制，推荐）** 添加下单接口：

1. 浏览器打开你们电商页面，按 **F12** 打开开发者工具，切换到 **Network（网络）** 标签。
2. 在页面上真实下一次单，Network 里会出现 `POST /api/orders` 这条请求。
3. 右键这条请求 → **Copy** → **Copy as cURL**。
4. 回到 quickstart 页面，把 cURL 粘贴进输入框，点击「**解析 cURL**」，接口自动填入列表。
5. 同样方法再添加 `GET /api/products/{id}`、`POST /api/orders/{id}/pay`、`GET /api/orders/{id}`。

【截图位置：第 2 步页面 — cURL 粘贴输入框 + 「解析 cURL」按钮 + 已解析出的 4 条接口列表】

### 第 3 步：测试数据

1. 点击「**生成测试数据**」，AI 自动给每个接口生成示例，比如创建订单生成：

```json
{ "sku_id": 1001, "quantity": 1, "address_id": 10 }
```

2. 手动把 `quantity` 改成 `2`（模拟真实买 2 件），其他保持不动。

【截图位置：第 3 步页面 — 各接口的测试数据 JSON 编辑框，高亮刚改的 quantity 字段】

### 第 4 步：跑通冒烟

1. 点击「**执行冒烟测试**」，工具按顺序真实调用 4 个接口。
2. 查看结果列表：4 个接口全部显示绿色 ✓（HTTP 200，响应时间 < 3 秒）。
3. 全部通过，进入下一步。如果有红色 ✗，先点展开看返回内容，多半是鉴权没配（到「高级配置」里配登录）。

【截图位置：第 4 步页面 — 冒烟测试结果列表，4 条绿色通过记录 + 状态码/耗时列】

### 第 5 步：深入测试

1. 勾选测试类型：**边界测试** + **异常测试** + **性能测试**。
2. 性能测试的并发数填 **20**。
3. 执行后查看结果，例如：
   - 边界：`quantity = 0` 时接口返回了 200（预期应报错）→ 发现一个后端校验遗漏的 Bug；
   - 边界：`quantity = 99999`（超库存）正确返回「库存不足」✓；
   - 异常：模拟服务不可用时接口有友好错误提示 ✓；
   - 性能：20 并发创建订单全部成功，平均耗时 320ms ✓。

【截图位置：第 5 步页面 — 测试类型勾选项 + 并发数输入框 + 边界/异常/性能三类结果面板】

### 第 6 步：回归 & 报告

1. 点击「**保存为方案**」，命名 `电商下单-每日回归`，下次打开一键加载全部配置。
2. 后端修复 `quantity = 0` 的 Bug 后，点击「**一键回归**」，工具自动对比上次结果，显示「1 个失败项已修复」。
3. 点击「**生成测试报告**」，下载 HTML 报告发给团队。

【截图位置：第 6 步页面 — 方案保存输入框 + 「一键回归」按钮 + 回归对比结果 + 报告下载链接】

> ✅ 走完这 6 步，你就完成了一次「需求 → 接口 → 数据 → 冒烟 → 深入测试 → 回归报告」的完整闭环，全程没写一行代码。

---

## 第 1 步：把工具跑起来（3 分钟）

这一步不需要你懂 Python、不需要懂命令行。

### Windows 用户（双击党）

1. 进入项目文件夹，直接双击 `start.bat`
2. 它会自动：
   - 检查你电脑有没有 Python（没有的话，它会提醒你去官网下一个，**安装时记得勾选「Add to PATH」**）
   - 建一个独立的运行环境（不用管它是什么）
   - 装依赖（第一次会慢点，几分钟）
   - 第一次还会问你要不要填 LLM Key，按提示输 N，先用演示模式
3. 看到提示 `服务启动中... API 文档：http://localhost:8000/docs` 时，就好了

### Mac / Linux 用户

```bash
chmod +x start.sh
./start.sh
```

后面的过程跟 Windows 一样。

### 跑起来后，打开浏览器访问

- **🚀 一站式快速开始页（强烈推荐新手）**：http://localhost:8000/quickstart  👈 所有配置都在这个页面填，不用改任何文件
- **功能总览**：http://localhost:8000
- **在线调试工具（Swagger UI）**：http://localhost:8000/docs

> 💡 **提示**：首次启动可以不填任何 LLM Key，进入「演示模式」。演示模式生成的内容简单些，但完全能用，能让你先跑通整个流程。等你觉得好用了，再申请一个 DeepSeek 的 Key（10 块钱够用好久）。

---

## 页面分析模式（新）

### 什么是页面分析模式？

页面分析模式让你输入一个页面 URL，工具自动：
1. 打开页面，识别表单元素（输入框、下拉框、按钮等）
2. 根据你的需求描述，智能填充测试数据
3. 自动点击提交，抓取接口调用
4. 生成测试用例

### 使用步骤

#### 第 1 步：输入页面 URL
- 在 Tab1 顶部切换到「页面分析」模式
- 输入要测试的页面 URL（如 http://your-system.com/order/create）
- 点击「打开页面」

#### 第 2 步：登录（可选）
- 如果页面需要登录，输入登录页面 URL
- 点击「打开登录页」，在浏览器中手动完成登录
- 登录完成后点击「我已登录完成」
- 工具会自动保存登录态（Cookie）

#### 第 3 步：查看页面元素
- 工具自动识别页面上的表单元素
- 显示每个元素的类型、标签、选择器

#### 第 4 步：输入需求
- 粘贴或输入需求描述
- 例如："用户下单功能，需要选择商品、填写数量、选择地址"

#### 第 5 步：智能填充
- 点击「智能填充」
- AI 根据需求自动生成测试数据并填充到页面
- 你也可以手动修改填充值

#### 第 6 步：抓取接口
- 选择提交按钮
- 点击「执行并抓取接口」
- 工具自动点击按钮，抓取 Network 请求

#### 第 7 步：生成测试用例
- 查看抓取到的接口调用
- 点击「生成测试用例」
- 自动生成 Word 格式的测试用例文档

#### 第 7 步：生成 Word 报告
- 点击「截取操作截图」自动截取页面操作过程
- 点击「生成 Word 测试报告」
- 下载 Word 文档，包含：
  - 用例编号、标题、前置条件
  - 测试步骤（操作 + 预期结果）
  - 实际结果（通过/失败）
  - 操作截图
  - 测试汇总（总用例数/通过/失败/通过率）

### 与接口模式的区别

| 对比项 | 接口模式 | 页面分析模式 |
|-------|---------|-------------|
| 输入 | cURL / Swagger / 手动填接口 | 页面 URL |
| 接口获取 | 手动提供 | 自动抓取 |
| 数据生成 | AI 根据接口定义生成 | AI 根据页面元素+需求生成 |
| 适用场景 | 后端 API 测试 | 前端页面+后端联调测试 |

---

## 快速开始（6 步引导流程）

> 浏览器访问 **http://localhost:8000/quickstart**，页面上就是下面这 6 步引导，跟着点就行。

### 第 1 步：你要测什么？
- 粘贴需求文档或功能描述
- 点击「AI 识别功能点」
- 勾选要测试的功能点

### 第 2 步：涉及哪些接口？
三种方式添加接口：
- 方式一：粘贴 Swagger JSON（如果有）
- 方式二：从浏览器复制（推荐）
  1. 按 F12 打开开发者工具
  2. 切换到 Network（网络）标签
  3. 操作网页触发接口调用
  4. 右键接口 → Copy → Copy as cURL
  5. 粘贴到输入框，点击「解析 cURL」
- 方式三：手动添加（填路径和方法）

### 第 3 步：测试数据
- 点击「生成测试数据」，AI 自动生成示例
- 可以手动修改示例值

### 第 4 步：跑通冒烟
- 点击「执行冒烟测试」
- 查看每个接口的调用结果
- 全部通过后进入下一步

### 第 5 步：深入测试
- 勾选要执行的测试类型：
  - 边界测试：最大值、最小值、空值
  - 异常测试：网络超时、服务不可用
  - 性能测试：并发处理能力
- 性能测试可配置并发数

### 第 6 步：回归 & 报告
- 保存配置为方案（下次一键加载）
- 一键回归（对比上次结果）
- 生成/下载测试报告

### 高级配置
点击底部「高级配置」展开：
- 环境配置：多套环境切换
- 登录鉴权：Bearer/API Key/Cookie/Basic
- 快速填充模板：电商/OA/开放平台

---

## 第 3 步：接入你们公司的真实项目（核心章节）

> 💡 **重要提示**：从 v0.8.0 开始，**所有配置都可以在前端页面 http://localhost:8000/quickstart 上完成**，无需手动编辑任何 yaml 文件。本章下面讲的 yaml 编辑方式主要用于：
> 1. CI/CD 命令行模式（流水线里没法点浏览器）
> 2. 配置需要持久化保存、团队共享的场景
>
> 如果你只是想跑通一次测试，直接在 quickstart 页面填表 + 勾选「同时保存配置到 yaml 文件」即可，下面这些 yaml 内容可以跳过。

这一章我们假设一个**大家都能看懂的场景**：

> 假设你在一家电商公司工作，公司后端提供 REST 接口，现在你要接入这个 AI 测试工具。
>
> 公司里常见的情况是：
> - 开发把接口文档（Swagger）放在内网地址：`http://192.168.1.100:8080/v3/api-docs`
> - 有 4 套环境：本地开发、测试环境、预发环境、生产环境
> - 所有接口都要登录才能调，调用登录接口后拿到一个 Token
> - 接口返回有固定格式：`{ code, message, data }`

如果你公司跟上面不一样也没关系，后面每一步我都会告诉你「怎么改」。

> 📌 **两种配置方式对照表**：
>
> | 配置项 | 前端页面（推荐新手） | yaml 文件（CI/CD 用） |
> |-------|---------------------|----------------------|
> | 环境地址 | 第 3 步「环境配置」表单 | `config/environments.yaml` |
> | 登录鉴权 | 第 4 步「登录鉴权」表单 | `config/auth.yaml` |
> | 断言规则 | 暂未暴露（用默认值） | `config/assertions.yaml` |
>
> 前端勾选「同时保存配置到 yaml 文件」后，表单内容会自动写入对应 yaml，两种方式无缝衔接。

---

### 3.1 先准备 2 个东西

你需要准备 2 个文件/文本，这 2 个是所有测试工具的基础，不是本工具独有：

#### ① 需求文档（可以是 word / markdown / 纯文本）

作用：告诉 AI 「这个业务是干嘛的，要测哪些点」，AI 会根据它来生成测试用例。

要求：能复制成纯文字就行，不要求格式。如果暂时没有，写一段中文描述也行，比如：

```text
需求：商城订单模块
功能点：
1. 用户可以把商品加入购物车
2. 下单时校验库存，库存不足返回错误
3. 已支付订单可以申请退款
4. 订单状态流转：待支付 → 已支付 → 已发货 → 已完成 / 已取消
5. 只有管理员能查看所有订单，普通用户只能看自己的
```

#### ② Swagger / OpenAPI 文件（接口定义）

**这是最关键的文件**，告诉工具「你有多少接口、每个接口叫什么、传什么参数、返回什么」。

**怎么拿到？** 3 种最常见的方法，按你公司情况选一种：

| 公司情况 | 操作 |
|---------|------|
| 后端给了一个 Swagger 页面地址，比如 `http://xxx/swagger-ui.html` | 把地址里的 `swagger-ui.html` 换成 `v3/api-docs` 或 `v2/api-docs`，浏览器打开后「另存为」`swagger.json` |
| 后端给了一个 .json 文件 | 直接用就行，重命名成 `swagger.json` |
| 是老的 Swagger 2.0 文档（地址里有 `swagger: "2.0"`） | 没关系，工具会自动识别，另存为 JSON 即可 |

> ⚠️ **不用改任何字段**，工具自动兼容 Swagger 2.0 / OpenAPI 3.0 / 3.1，你只要把整个 JSON 保存下来就行。

---

### 3.2 配置「环境」：告诉工具测哪个地址

**这一步对应文件**：`config/environments.yaml`（直接双击用记事本打开）

先看一眼默认内容，不用怕，**你只需要改 base_url 这 4 行**：

```yaml
default: dev        # 默认用哪个环境，不用改
environments:
  dev:
    base_url: "http://localhost:8000"     # 👈 改成你本地开发环境的地址
    description: "开发环境"
  test:
    base_url: "http://192.168.1.100:8080" # 👈 改成你们测试环境的地址
    description: "测试环境"
  staging:
    base_url: "https://staging.shop.com"  # 👈 改成预发/灰度地址
    description: "预发环境"
    read_only: true                       # ✅ 预发和生产建议加上这个，工具会跳过写操作，防止误下单
  prod:
    base_url: "https://api.shop.com"      # 👈 改成真实线上地址
    description: "生产环境（仅 GET 请求冒烟）"
    read_only: true                       # ✅ 生产环境一定要加，CLI 模式会自动不执行
```

**每个字段是什么意思（用大白话）**：

| 字段 | 人话解释 |
|------|---------|
| `base_url` | 接口的「域名前缀」，所有接口都拼在它后面，比如测 `/api/users` 时完整地址就是 `base_url + /api/users` |
| `read_only: true` | 给这个环境贴个标签：「只读，只能查不能改」。加上后工具不会真的去执行 POST/PUT/DELETE，**保护生产环境不会被误下单、误删数据** |

**什么时候用哪个环境？**

- 平时自己写脚本、调试：用 `dev`
- 提测后冒烟：用 `test`，命令行里加 `-e test`
- 上线前回归：用 `staging`
- 线上冒烟（只查不写）：用 `prod`

> 💡 **不想配这么多？** 全删了只留一个也行，比如只留 test。配置文件写几个环境完全由你决定。

---

### 3.3 配置「登录/鉴权」：让生成的脚本有权限调你们的接口

**这一步对应文件**：`config/auth.yaml`

> 🔑 **大白话解释**：你们公司的接口，肯定不会谁都能调吧？比如创建订单肯定要先登录。这一步就是告诉工具「我们公司是怎么鉴权的，token 在哪」，这样生成的脚本一跑就有权限，不会全是 401。

**先看你们公司是哪种登录方式，再选对应的配置。** 常见有 4 种，90% 的公司属于前 2 种：

---

#### 🅰 情况 1：最常见 — 调登录接口拿 Token（JWT / Bearer Token）

**特征**：你们调用登录接口后，返回一个长字符串（叫 token），以后每个请求都要在 Header 里带上：`Authorization: Bearer xxxxx`

**配置方式**：把 `auth.yaml` 改成下面这样，只改 `login` 下面的 4 行：

```yaml
enabled: true                      # ✅ 一定要改成 true
type: bearer                       # 这种模式就叫 bearer

bearer:
  source: login                    # ✅ 代表：先调登录接口拿 token
  login:
    url: "http://192.168.1.100:8080/api/auth/login"  # 👈 改成你们登录接口地址
    method: "POST"
    body:                          # 👈 改成你们登录接口传的参数
      username: "tester"
      password: "Tester@123"
    token_path: "data.token"       # 👈 这是「从登录返回里怎么把 token 拿出来」

# 这些接口不要带 token（不然登录接口自己也需要鉴权就死循环了）
exclude_paths:
  - "/api/auth/login"
  - "/health"
```

**关于 token_path 怎么填**（看你们登录返回 JSON 长啥样）：

```
如果登录返回是：
{
  "code": 200,
  "message": "ok",
  "data": {
    "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9....",
    "user": { "id": 1, "name": "tester" }
  }
}
那 token 在 data.token 里，就填  token_path: "data.token"
```

---

#### 🅱 情况 2：你已经自己拿到 Token 了（简单粗暴）

如果你已经用 Postman 登录过、拿到了一个临时 Token，不想每次重新登录，直接这么配：

```yaml
enabled: true
type: bearer

bearer:
  source: static              # ✅ 固定 token 模式
  token: "你的长token复制到这里"
```

缺点：Token 过期了要手动改配置。适合临时测试用。

---

#### 🅲 情况 3：用 Cookie 鉴权（老项目常见）

特征：登录成功后浏览器里有一个 Session Cookie，把那一串复制过来：

```yaml
enabled: true
type: cookie

cookie:
  cookie_str: "JSESSIONID=abc123xyz; token=xxx"  # 👈 从浏览器开发者工具的 Cookie 里复制
```

---

#### 🅳 情况 4：开放平台用 API Key

特征：每个请求 Header 里都要带 `X-API-Key: xxx` 或自定义的 Key：

```yaml
enabled: true
type: api_key

api_key:
  header_name: "X-API-Key"    # 👈 改成你们的 Header 名，比如 X-App-Key
  key: "你的key复制到这里"
```

---

**配完之后效果**：生成的脚本顶部会自动带鉴权头，所有请求都带上，不用你手动写。

```mermaid
flowchart LR
    A[脚本运行] --> B[读取 config/auth.yaml]
    B --> C{type?}
    C -->|bearer + login| D[调登录接口]
    D --> E[从返回里拿 token]
    E --> F[把 Authorization: Bearer xxx 注入每个请求]
    C -->|bearer + static| G[直接用填好的 token]
    G --> F
    C -->|cookie/api_key/basic| H[用填好的值拼 header]
    H --> F
    F --> I[调接口就不会 401 了 🎉]
```

---

### 3.4 （可选）配置「断言」：告诉工具怎么算「通过」

**这一步对应文件**：`config/assertions.yaml`

> 🔍 **大白话解释**：断言 = 预期结果。接口返回了，你怎么判断这个接口返回的对不对？
>
> 默认情况下工具只判断：
> - HTTP 状态码是不是 200/201（这个接口请求成功了）
> - 响应时间是不是 < 3 秒（这个接口不慢）
>
> 如果你们接口返回**有固定的业务字段**，想让工具顺便也校验一下，就在这里加规则。不配也完全能用。

#### 举 3 个最常用的场景，对着改就行：

---

##### ✅ 场景 1：你们接口都有固定返回结构 { code, message, data }

90% 公司的后端都是这个风格，把 `response_schema` 打开就行：

```yaml
enabled: true
max_response_time: 3

response_schema:
  enabled: true
  fields:
    - path: "code"
      type: "int"
      description: "业务状态码，0 或 200 才算成功"
    - path: "message"
      type: "str"
      description: "提示文字"
    - path: "data"
      description: "业务数据，可能是对象或数组"
```

效果：每个接口校验返回里一定有 code / message / data 这 3 个字段，类型也要对。

---

##### ✅ 场景 2：分页列表接口，我想校验 data 里有 list 和 total

比如 GET `/api/orders?page=1` 返回：
```json
{ "code": 200, "message": "ok",
  "data": { "list": [...], "total": 123, "page": 1, "pageSize": 10 } }
```

配置方式：

```yaml
field_assertions:
  - path_pattern: "/api/orders$"   # ✅ 对这个路径生效，$ 表示精确匹配
    method: "GET"
    assertions:
      - path: "data.list"          # JSON 字段路径：用点号连接
        type: "list"
        description: "订单列表必须是数组"
      - path: "data.total"
        type: "int"
        min: 0
        description: "总数不能是负数"
      - path: "data.page"
        type: "int"
        description: "页码必须是数字"
```

---

##### ✅ 场景 3：订单状态只能是固定几个值（枚举校验）

比如 GET `/api/orders/123` 返回里的 status 字段，只能是这几个：`pending / paid / shipped / completed / cancelled`

```yaml
field_assertions:
  - path_pattern: "/api/orders/.*"    # .* 表示后面带什么都匹配（正则表达式）
    method: "GET"
    assertions:
      - path: "status"
        type: "str"
        enum: ["pending", "paid", "shipped", "completed", "cancelled"]
        description: "订单状态非法"
```

> ⚠️ 关于 `path_pattern`：这是个正则表达式，不用怕，常用写法就 3 种：
> - 精确匹配一个路径：`"/api/users$"` （加 `$` 表示结尾就是这个）
> - 匹配前缀：`"/api/orders.*"` （只要开头是 `/api/orders` 都匹配）
> - 中间包含：`".*login.*"` （路径里有 login 就匹配）

---

### 3.5 一键生成脚本 + 执行 + 看报告

准备工作都做好了，现在有 2 种用法，你挑一种：

---

#### 🖥 用法 1：Web 界面 + 浏览器点按钮（最简单）

适合：日常临时跑一下，手动改配置后试一下。

1. 打开 http://localhost:8000/docs
2. 找到 **POST /api/orchestration/run**，点 Try it out
3. 把下面的模板 JSON 贴进去，改成你们自己的：

```json
{
  "requirement_text": "（这里粘贴你的需求文档，复制成纯文本就行）",
  "swagger": {},
  "base_url": "这行不用改，环境配置里的 base_url 会自动覆盖",
  "execute": true,
  "title": "电商订单模块回归测试",
  "environment": "test"
}
```

其中 `swagger` 那个空对象 `{}`，你要换成**之前 3.1 步保存的 swagger.json 的全部内容**（全选复制粘贴）。

`environment` 填 `test` 或 `staging` 或 `prod`，对应你配置文件里写的环境名。

4. 点 Execute，等一会儿，返回的 JSON 里找：
   - `case_count`：生成了多少条用例
   - `total / passed / failed`：执行了多少条、通过多少、失败多少
   - `report_html_url`：打开看 HTML 报告
   - `analysis_task_id`：有失败的话，失败分析任务 ID

---

#### 💻 用法 2：命令行 + 配置文件（推荐，适合长期用、接 CI）

把刚才 2 个文件放到项目根目录：`requirement.txt` 和 `swagger.json`。

然后在项目根目录打开命令行（Windows 可以在文件夹里按住 Shift 点右键 → 在此处打开 PowerShell），运行：

```bash
# 测试环境下跑一遍，报告输出到 reports/ 文件夹
python cli.py run \
  --requirement requirement.txt \
  --swagger swagger.json \
  -e test \
  --output reports/ \
  --title "电商订单模块 - 测试环境回归"
```

运行完后会告诉你：
- 用例数 / 脚本数 / 执行统计
- 失败的话会自动做失败分析
- HTML 报告和 JUnit XML 都会保存到你指定的 `reports/` 文件夹

> 💡 **生产环境一定要注意**：如果你配置里 prod 环境写了 `read_only: true`，这里 `-e prod` 的话，工具会**自动跳过实际执行**，只会生成脚本和报告，不会真的调线上接口。

---

## 第 4 步：接入 Jenkins / GitLab CI（让它每天自动跑）

> 📦 **大白话解释**：CI/CD 就是「让服务器帮你每天自动执行一次，出了问题发邮件提醒你」。不需要手动点了。

核心只有 1 点：**服务器上跑的命令，跟你刚才在本地命令行里跑的命令一模一样**，只是外面套了一层 Jenkins/GitLab 的配置文件。

### 4.1 Jenkins（传统公司最常用）

在 Jenkins 里建一个「流水线项目」，把下面这段粘到 Jenkinsfile 里，不用改原理，**只改 `--environment test` 和文件名**：

```groovy
pipeline {
    agent any
    stages {
        stage('安装依赖') {
            steps {
                sh 'python -m venv .venv'
                sh '. .venv/bin/activate && pip install -r requirements.txt'
            }
        }
        stage('执行AI自动测试') {
            steps {
                sh '''
                    . .venv/bin/activate
                    python cli.py run \
                        --requirement requirement.txt \
                        --swagger swagger.json \
                        -e test \
                        --output reports/ \
                        --title "每日回归"
                '''
            }
        }
    }
    post {
        always {
            junit 'reports/*.xml'                 // Jenkins 会自动把这个解析成测试结果图表
            publishHTML([ reportDir: 'reports', reportFiles: '*.html', reportName: 'AI测试报告' ])
        }
    }
}
```

### 4.2 GitLab CI

在项目根目录建一个 `.gitlab-ci.yml`：

```yaml
stages:
  - test

daily-api-test:
  stage: test
  image: python:3.11
  before_script:
    - pip install -r requirements.txt
  script:
    - python cli.py run
        --requirement requirement.txt
        --swagger swagger.json
        -e test
        --output reports/
  artifacts:
    when: always
    reports:
      junit: reports/*.xml        # GitLab 会自动解析成测试结果
    paths:
      - reports/*.html
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"   # 建一个定时任务：每天凌晨 2 点自动跑
```

### 4.3 GitHub Actions

建 `.github/workflows/api-test.yml`：

```yaml
name: 每日接口测试
on:
  schedule:
    - cron: '0 2 * * *'  # 每天凌晨 2 点（UTC）

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - run: pip install -r requirements.txt
      - run: |
          python cli.py run \
            --requirement requirement.txt \
            --swagger swagger.json \
            -e test \
            --output reports/
      - uses: dorny/test-reporter@v1
        if: always()
        with:
          name: 测试结果
          path: reports/*.xml
          reporter: java-junit
```

---

## 第 5 章 业务链路测试（v0.9.0）

### 5.1 什么是业务链路测试

业务链路测试解决的是「多接口有前后依赖」的真实业务测试场景。比如跨境物流的全链路：
下单 → 确认订单 → 同步商品数据 → 入柜 → 入国内仓 → 出库 → 海运 → 入海外仓 → 出库 → 派送

每一步对应 Web 系统的一个子功能，每一步的响应字段是下一步的入参。
传统接口测试工具只能测单个接口，无法串起这条链路。

### 5.2 快速上手

打开 http://localhost:8000/quickstart，点击「业务链路」Tab。

### 5.3 十条 Case 教程

#### Case 1：从内置模板克隆「跨境物流-全链路」并保存
- 输入：点击「业务链路」Tab → 点击「加载内置模板」→ 在列表中看到「跨境物流-全链路标准流程（模板）」→ 点击「克隆」→ 输入新名称「我的跨境物流测试」
- 预期输出：列表中出现新链路「我的跨境物流测试」，非内置，包含 10 个步骤和 2 个链路断言

#### Case 2：修改画布——把 S1 路径改成你们真实的接口
- 输入：点击新链路的「编辑」→ 在步骤列表中找到 S1「创建订单」→ 把 path 从 /api/orders 改成 /api/oms/v2/orders/create → 点击「保存」
- 预期输出：保存成功，重新打开编辑器后 S1 的 path 显示为 /api/oms/v2/orders/create

#### Case 3：变量传递——给 S2 body 填引用 S1 响应的变量
- 输入：编辑链路 → 点击 S2「确认订单」的「详情」→ 在 body_template 里填 {"order_no": "{{S1.response.data.order_no}}"} → 保存
- 预期输出：保存成功。运行时引擎会自动把 {{S1.response.data.order_no}} 替换成 S1 响应里 data.order_no 的值

#### Case 4：单步骤断言——给 S1 加状态码断言
- 输入：编辑链路 → 点击 S1 的「详情」→ 在 step_asserts 里添加一条 {field_path: "response.data.order_status", op: "eq", expected: "CREATED", desc: "订单状态应为已创建"} → 保存
- 预期输出：保存成功。运行时 S1 响应的 order_status 不等于 "CREATED" 时，该步骤标记为 failed

#### Case 5：链路断言——S1 目的地区域 == S10 派送地
- 输入：编辑链路 → 在「链路级断言」区域看到预置的「目的地区域一致性」断言：from_step=S1, from_field=data.dest_region, to_step=S10, to_field=data.delivery.region → 保存
- 预期输出：运行时如果 S1 下单指定的目的地和 S10 派送地不一致，链路断言标记为失败

#### Case 6：单功能新增——从全链路克隆后插入「质检复核」步骤
- 输入：克隆「跨境物流-全链路」→ 命名「跨境物流-含质检」→ 编辑 → 在 S6「国内出库」和 S7「海运发船」之间点击「添加步骤」→ 命名「质检复核」，path 填 /api/quality/check → 保存
- 预期输出：新链路有 11 个步骤，质检复核在 S6 和 S7 之间，order_index 自动重排

#### Case 7：并发分支——海运组两条并行
- 输入：编辑链路 → 复制 S7「海运发船」为 S7a 和 S7b → 给两者都设 parallel_group="ocean" → 保存并运行
- 预期输出：S7a 和 S7b 并发执行，都完成后才继续 S8

#### Case 8：回归 Diff——跑旧代码 Run → 改运费逻辑 → 跑新 Run → Diff
- 输入：运行链路得到 Run A → 修改运费计价代码 → 再次运行得到 Run B → 在「运行历史」子 Tab 勾选 Run A 为基准、Run B 为对比 → 点击「生成 Diff 对比」
- 预期输出：Diff 报告显示哪些步骤的 HTTP 状态码或通过状态发生了变化，哪些步骤是新增/删除的

#### Case 9：AI 影响分析——粘贴需求变更文本
- 输入：切换到「AI 影响分析」子 Tab → 在文本框输入「大件附加费由 5% 涨到 8%，影响下单和出库环节的运费计算」→ 点击「分析影响范围」
- 预期输出：返回受影响的 Flow 列表和 Step 列表，包含 S1「创建订单」和 S6「国内出库」，并给出影响原因

#### Case 10：版本标签——给 Run 打标记方便后续对比
- 输入：运行链路时在 version_label 里填 "v1.0.0" → 过段时间修改代码后再运行，version_label 填 "v1.1.0" → 在运行历史里可以看到标签
- 预期输出：运行历史列表显示版本标签，方便区分不同版本的运行结果

---

## 附录 A：3 套现成的企业模板，复制粘贴改几个字就能用

> 🎯 **怎么用？** 把模板里的整套文件复制到 `config/` 目录覆盖默认的，然后搜索「👈 改」改 3~5 个字段就完成了。

模板位置：`config/templates/` 下有 3 个文件夹：

- `ecommerce/` — 电商后端（推荐绝大多数公司先用这个）
- `internal-oa/` — 企业内部 OA / ERP 系统
- `open-platform/` — 开放平台 / 对外 API（API Key 模式）

每套模板里都有一个 `README.md` 告诉你改哪几个地方。

---

### 模板 1：电商后端（最常用）

位置：`config/templates/ecommerce/*`

适用场景：B2C 商城、外卖、O2O 等，有「登录→商品→下单→支付→订单」流程。

**典型配置点：**
- Bearer Token 登录模式
- 4 套环境（dev/test/staging/prod），prod 只读
- 分页接口字段断言（data.list / data.total）
- 订单状态枚举断言

---

### 模板 2：企业内部 OA / ERP

位置：`config/templates/internal-oa/*`

适用场景：公司里的审批系统、HR 系统、CRM、进销存。

**典型配置点：**
- Cookie / Session 模式（因为公司内网系统经常用 Session）
- 3 套环境（dev/test/prod）
- 通用响应结构 `{ code, msg, data }` 校验
- 权限校验：管理员和普通用户接口分开

---

### 模板 3：开放平台 / 对外 API

位置：`config/templates/open-platform/*`

适用场景：对外提供 API 给第三方开发者用的平台，比如支付开放平台、地图 API、短信 API。

**典型配置点：**
- API Key 模式（X-API-Key + X-App-Id 双 Header）
- 固定响应时间阈值 1 秒（对外 API 性能要求高）
- 限流/配额接口的字段断言

---

## 附录 B：踩坑问答

### 问 1：启动后生成的脚本一跑全是 401？

**人话原因**：脚本没登录，接口不给权限。

**解决**：回到 3.3 步，把 `config/auth.yaml` 的 `enabled` 改成 `true`，然后按你们公司鉴权方式配。配完后**重新生成脚本**，不要用旧的脚本。

---

### 问 2：Mock 模式（不填 Key）生成的脚本比较简单？

**原因**：演示模式只能按模板拼，不会理解需求语义。

**解决**：到 [DeepSeek 官网](https://platform.deepseek.com/) 注册个账号，送 500 万 Token（够用几十次）。把 Key 填到 `.env` 的 `DEEPSEEK_API_KEY=xxx`，然后重启服务，生成质量会有质的飞跃。

---

### 问 3：我想只测一部分接口，不想全 Swagger 都测？

3 种方法，选最懒的：

1. （最懒）用 Swagger JSON 编辑器把不需要的接口删掉，保留要测的路径
2. 用 CLI 的 `--extra-args` 只跑匹配的：`python cli.py execute --script xxx.py --extra-args "-k order"`（只跑函数名里有 order 的用例）
3. 在 `requirement_text` 里写一句「只生成订单模块的测试，忽略商品和用户模块」，LLM 会按你要求来

---

### 问 4：线上环境我就是想做只读冒烟，怎么确保不会真的下单？

**两步保护**：
1. `environments.yaml` 里 `prod` 环境写上 `read_only: true`
2. 跑的时候永远用 `-e prod`，CLI 会自动变成不执行的安全模式

---

### 问 5：LLM 调用花了多少钱？怎么看？

Web 模式下，打开：`http://localhost:8000/api/observability/stats`

会返回：
- 总共调了多少次
- 成功率多少（低于阈值会报警）
- 花了多少钱（按各提供方价格算的）
- 按 Agent / 按模型 / 按提供方 三个维度的明细

---

### 问 6：我还是看不懂某个字段是什么意思？

最简单的方法：**先不改配置，运行一次，看生成的脚本内容，再反过来理解配置是怎么影响生成脚本的。**

比如你改一下 `auth.yaml` 的 `token`，重新生成一个脚本，搜 `AUTH_HEADERS`，就看到这个配置的效果了。比看文档明白 10 倍。

---

> **最后一步**：如果你跟着这份文档一步步做，在接入你们公司时遇到任何问题，带着报错截图/报错信息过来，直接问就行。

---

## 浏览器要求

页面分析模式需要 Microsoft Edge 浏览器（版本 90+）。

首次使用前，请确保已安装 Edge：
- Windows 10/11 通常已预装
- 如未安装，请从 https://www.microsoft.com/edge 下载

工具使用 Playwright 控制 Edge，无需手动安装浏览器驱动。

---

## Word 报告格式说明

生成的 Word 测试报告包含以下内容：

### 封面信息
- 报告标题
- 项目名称
- 生成时间
- 测试类型
- 执行人

### 测试用例
每个用例包含：
- 用例编号（如 TC001）
- 用例标题
- 前置条件
- 测试步骤表格（步骤序号、操作、预期结果）
- 实际结果（通过显示绿色，失败显示红色）
- 操作截图（自动截取页面操作过程）

### 测试汇总
- 总用例数
- 通过数量
- 失败数量
- 通过率百分比
