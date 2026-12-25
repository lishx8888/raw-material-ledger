# 原料台账系统与生产项目联动可行性报告 / API 接入说明

- 适用系统：原料台账系统（当前版本 v0.1.0，包含批量导入、批量退料、领料单明细及导出、细粒度权限等功能）
- 文档日期：2026-12-23
- 读者对象：生产项目/ERP/MES 产品、后端开发、实施与测试人员

## 1. 结论摘要

**结论：当前原料台账系统已经具备可调用的 REST API，生产项目可以通过接口直接联动，不需要也不建议直接读写台账数据库。**

- 系统前端页面全部通过同一个后端 API 工作，接口前缀统一为 **/api**，覆盖认证、物料/供应商/员工主数据、入库与取样、领用与退料、库存查询、库存台账、有效期管理、批量导入和导出。
- 写操作已具备 **request_id 幂等**、**事务回滚**、**全量重放**、**版本审计**和**按物料加锁**能力，适合与生产系统做自动化对接。
- 核心联动路径“查询物料与库存 → 领用试算 → 创建领用 → 查询领用/退料进度 → 退料 → 查询台账”可直接用现有接口完成。
- 需要对接方接受的现有规则：
  - 领用按**物料名称组**统一选包，按 FIFO 自动选整包，**接口不能指定批号或包装**；
  - 实际领取量为整包合计，应退量 = 实领量 − 请领量；原料退料量不可手改，包材可在退料/更正时调整（整数且不高于理论退料数量）；
  - 领用/退料时间受业务时点与最晚时限约束，补录历史时间会按历史时点检查可用库存；
  - 目前只有拉取式接口（查询/导出），没有 Webhook 推送、没有专用 API Key/OAuth 客户端、没有 CORS 配置；
  - 系统内没有生产工单、产品名称、产品批号、BOM 行等业务字段，短期可用 request_id + remark 承载外部编号，长期建议扩展字段。
- 推荐架构：**生产项目后端作为集成客户端**，通过 HTTPS 反向代理调用台账系统 **/api**；生产系统保存外部业务单号与台账 request_id/单据 ID 的映射，台账系统保持库存数量和批次归属的唯一权威来源。

## 2. 系统定位与能力边界

### 2.1 台账系统负责的范围

| 领域 | 已提供能力 |
| --- | --- |
| 主数据 | 物料（原料/包材、内包材/外包材）、供应商与营业执照、员工、默认操作人、系统配置、用户与权限 |
| 入库与取样 | 入库单创建/更正/删除、取样登记与更正、期初库存初始化、批次与包装管理 |
| 领用 | 领用试算、领用单创建/更正/删除、整包 FIFO 选包、按批号拆分明细、领料单明细查询与 Excel 导出 |
| 退料 | 单笔退料、批量退料、退料更正（包材退料数量可改）、退料删除、待补录恢复 |
| 库存与台账 | 库存汇总、可领包装、批次/包装查询、台账流水、流水版本链、CSV 导出 |
| 有效期 | 临期列表、过期确认、过期流水 |
| 批量导入 | 入库/领用 Excel 模板下载、上传预览校验、整批确认入账（最多 200 行、5MB） |
| 审计 | 单据与流水版本链、更正前后值、操作人/录入人快照、请求标识 |

### 2.2 台账系统不负责的范围

- 不负责生产计划、BOM、产品配方、生产工单、产量、在制品、生产报工。
- 不负责采购订单、财务结算、应付账款、发票。
- 不负责质量检验的具体指标与放行流程（目前只有取样确认动作）。
- 不提供多仓库/多工厂维度、库位/货架管理。
- 不提供批号指定领用、库存预占/冻结（除待取样、过期、待补录外）。
- 不提供消息推送/Webhook/事件订阅，只能由调用方主动查询或导出。

## 3. 接入架构与部署现状

### 3.1 推荐调用链路

~~~text
生产项目前端/后端
        |
        v
生产项目后端（推荐作为集成适配层 / BFF）
        |
        | HTTPS + Bearer Token + JSON（服务端到服务端）
        v
台账访问入口：反向代理 /api -> 台账后端
        |
        v
台账后端 FastAPI（PostgreSQL，事务 + 重放 + 审计）
~~~

- **推荐由生产项目后端调用台账 API**，不要把台账账号密码或 JWT 放到生产项目浏览器端。
- 不建议直接连接台账数据库：库存余额、批次归属、包装余量均由后端业务规则重放计算，绕过 API 会破坏一致性和审计。

### 3.2 当前部署入口与端口

- Docker Compose 默认只把 frontend 的 80 端口映射到宿主机 **APP_PORT（默认 8080）**：
  - 网页入口：http://<服务器>:8080/
  - API 入口：http://<服务器>:8080/api/...
- frontend 的 nginx 负责把 **/api/** 反向代理到内部 backend:8000，并设置 proxy_read_timeout 120s、client_max_body_size 100m（实际导入接口自身限制 5MB）。
- 后端容器内部端口为 **8000**，默认不直接发布到宿主机；生产对接建议继续通过 8080 的 /api 反向代理访问，或由统一网关转发到 backend:8000。
- 交互式 OpenAPI 文档：本地开发后端提供 http://127.0.0.1:8000/docs 和 /openapi.json；生产 Compose 的 nginx 当前只代理 /api/，不代理 /docs 与 /openapi.json，因此生产环境请以本文档和代码为准，或由网关额外暴露文档路径。
- 生产部署建议在 8080 之前增加 HTTPS 证书与来源 IP 白名单；台账后端与数据库不要直接暴露到公网。

### 3.3 CORS 现状

- 后端 main.py 目前**没有配置 CORS 中间件**。
- 服务端到服务端调用（生产项目后端 → 台账 API）不受 CORS 影响。
- 如果从另一个域名的浏览器页面直接调用台账 API，浏览器会被同源策略拦截。解决办法：
  1. 推荐：由生产项目后端代理调用，浏览器只访问生产项目自身同源接口；
  2. 或通过 nginx 把台账 API 与生产页面做同源路径转发；
  3. 或在台账后端增加 CORS 白名单（属于二次开发，需要明确允许的来源域）。

## 4. 接入准备

### 4.1 专用集成账号与权限

建议由管理员在台账系统“系统设置 → 用户管理”创建一个专用集成账号，不要使用管理员账号，也不要多人共用。密码由管理员保管，不写入源代码或前端。

| 集成场景 | 建议权限 |
| --- | --- |
| 只读查询库存/台账 | view（如需导出 CSV 再增加 ledger.export） |
| 自动创建领用、查询领料单 | view + issue.create（需要导出领料单 Excel 时已满足 view 或 issue.create） |
| 自动创建领用并自动退料 | view + issue.create + return.create |
| 自动退料并允许更正退料 | 在上项基础上增加 return.edit |
| 自动入库/取样 | view + inbound.create + sample.create（需要更正时增加 inbound.edit / sample.edit） |
| 维护物料/供应商/员工主数据 | master.manage |
| 用户管理 / 系统配置 | user.manage / config.manage（通常不需要给集成账号） |

权限说明：

- view：查看物料、库存、单据、台账、导出领料单明细等只读接口。
- issue.create：创建领用单、批量导入领用（含模板下载/预览/确认）。
- return.create：单笔退料、批量退料。
- inbound.create / sample.create：创建入库、登记取样；批量导入入库对应 inbound.create。
- edit / delete 类权限独立控制，建议集成账号默认只给 create，人工纠错使用有 edit 权限的账号。
- 当前权限模型由角色模板（ADMIN、MASTER_DATA、WAREHOUSE、RECEIVER、RETURN_CLERK、SAMPLER、PRODUCTION、AUDITOR、VIEWER）加用户自定义权限组成。

### 4.2 认证方式

- 登录接口：**POST /api/auth/login**
- 请求格式：application/x-www-form-urlencoded
- 字段：username、password
- 返回：

~~~json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 28800
}
~~~

- 后续所有业务请求携带请求头：

~~~http
Authorization: Bearer <access_token>
~~~

- 默认有效期由环境变量 **JWT_ACCESS_TOKEN_EXPIRE_MINUTES** 控制，默认 480 分钟（8 小时），expires_in 单位为秒。
- 没有 refresh_token；收到 401 时重新登录获取新 token。token 绑定 JWT_SECRET_KEY，修改密钥或更换密钥重启后旧 token 会失效。
- 健康检查：GET /api/health（无需登录）。

### 4.3 请求基础约定

- Base URL 示例：http://<台账服务器>:8080/api
- JSON 请求/响应编码：UTF-8；除登录使用表单、导入/执照使用 multipart/form-data、导出返回二进制外，其余使用 application/json。
- 多数请求体使用严格模式（extra="forbid"），不要附带未定义字段，否则可能返回 422。
- 业务小数（重量/数量）在响应 JSON 中通常序列化为**字符串**，例如 "24.615"；请求可传字符串或数字，建议统一传字符串以避免精度问题。
- 原料数量保留最多 3 位小数；包材数量必须为整数（一条规则贯穿入库、期初、取样、领用、退料、更正）。
- 单位：原料按物料计量单位（默认 kg，可为 g 等自定义单位），包材统一 pc。
- 日期格式：YYYY-MM-DD。
- 时间格式：建议统一使用带时区的 ISO 8601，例如 2026-12-23T10:00:00+08:00；不带时区的时间按台账 APP_TIMEZONE（默认 Asia/Shanghai）解释。页面表单常用 YYYY-MM-DD HH:mm:ss，接口也接受。

### 4.4 错误返回与状态码

错误返回体：

- 业务错误/权限错误（FastAPI HTTPException）：{"detail": "说明文字"}
- 字段校验错误（422）：{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}

| 状态码 | 含义 | 处理建议 |
| --- | --- | --- |
| 200/201 | 成功 | 保存返回的 id、order_no、request_id 映射 |
| 400 | 业务规则校验失败（数量非法、时间越界、原料不可手改退料量、库存不足等） | 读取 detail 提示；不要盲目重试 |
| 401 | 未登录/令牌过期/账号停用 | 重新登录后重试原请求（保留同一 request_id） |
| 403 | 权限不足 | 检查集成账号权限配置 |
| 404 | 单据/物料/接口路径不存在 | 检查 ID 或路径 |
| 409 | 幂等冲突（同 request_id 不同内容）、历史时点库存不足、单据状态不允许等 | 读取 detail；同一请求重试请保持相同 request_id 与相同内容 |
| 422 | 请求字段格式错误、缺少必填字段、附带未定义字段 | 修正请求体 |
| 500 | 服务端异常 | 记录请求号，稍后重试或联系维护人员 |

### 4.5 幂等与重试约定

- 创建入库、取样、领用、退料、期初库存以及单据更正，都要求传 **request_id**（长度 1~100）。
- 同一个 request_id + 相同请求内容重复提交：返回已有结果，不会重复建单/重复扣库存。
- 同一个 request_id + 不同请求内容：返回 409 冲突。
- 建议 request_id 全局唯一、可读、可追溯，例如：
  - 领用：PROD-<生产工单号>-<行号>-ISSUE-<序号>
  - 退料：PROD-<生产工单号>-<行号>-RETURN-<序号>
  - 入库：RECV-<收货单号>-<行号>
  - 长度不超过 100 字符；同一逻辑动作重试必须复用原 request_id，不要重新生成。
- 批量导入使用 batch_id（1~50 位，仅字母、数字、点、下划线、短横线），确认接口按 batch_id + 行号生成幂等请求号。
- 批量退料每个明细行各自带 request_id，batch_id 作为批次标识；同一批次重试相同内容会返回 existing=true。
- 批量接口（批量导入、批量退料）为整批事务：任一行失败全部回滚，不会部分入账。
- 并发写入时后端会锁定相关物料行（PostgreSQL SELECT ... FOR UPDATE）并全量重放该物料流水，避免并发超领；不要让同一批业务并发调用相互冲突的写入接口。

### 4.6 分页与容量限制

- 列表接口通常支持 offset（从 0 开始）和 limit，默认 100，最大 200。
- 批量导入（入库/领用）：单次最多 200 行、文件最大 5MB，仅支持 .xlsx 与 .csv。
- 批量退料：items 最多 200 项。
- 领料单明细查询/导出：order_ids 最多 200 个；领取单号/明细按输入 order_ids 顺序返回。
- 台账 CSV 导出、供应商 ZIP 导出受当前筛选条件影响。

## 5. 全量接口索引

> 权限列中的“登录”表示任意有效账号即可；其余为权限码。接口均需 Authorization: Bearer 令牌（除健康检查和登录外）。

### 5.1 健康检查与认证

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| GET /api/health | 健康检查（含数据库连接检查） | 无需登录 |
| POST /api/auth/login | 用户名密码登录，获取 JWT | 无需登录 |
| GET /api/auth/me | 当前账号信息、角色与权限列表 | 登录 |

### 5.2 批量导入

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| GET /api/bulk-imports/templates/{operation} | 下载标准模板 xlsx；operation 为 inbound、issue、material、supplier、employee | 对应 create / master.manage 权限（见下） |
| POST /api/bulk-imports/{operation}/preview | 上传 .xlsx/.csv 预览校验与试算（不落库） | 同上 |
| POST /api/bulk-imports/{operation}/commit | 上传文件 + batch_id 确认整批入账 | 同上 |

批量导入 operation 与权限对应：inbound → inbound.create，issue → issue.create，material / supplier / employee → master.manage。单次最多 200 行、文件最大 5MB；批量导入为整批事务，任一行失败全部回滚。取样不使用批量导入，而是在取样管理页多选待取样单后调用 POST /api/inbounds/samples/batch。

### 5.3 主数据与系统管理

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| GET /api/materials | 查询物料（keyword、material_category、is_active、offset、limit） | view |
| POST /api/materials | 新建物料 | master.manage |
| PATCH /api/materials/{material_id} | 修改物料资料 | master.manage |
| DELETE /api/materials/{material_id} | 删除无业务记录的物料 | master.manage |
| GET /api/suppliers | 查询供应商（keyword、supplier_category、is_active） | view |
| POST /api/suppliers | 新建供应商 | master.manage |
| PATCH /api/suppliers/{supplier_id} | 修改供应商 | master.manage |
| DELETE /api/suppliers/{supplier_id} | 删除供应商 | master.manage |
| POST /api/suppliers/{supplier_id}/license | 上传营业执照附件 | master.manage |
| GET /api/suppliers/{supplier_id}/license | 下载营业执照附件 | view |
| DELETE /api/suppliers/{supplier_id}/license | 删除营业执照附件 | master.manage |
| GET /api/suppliers/export | 导出供应商清单 ZIP | master.manage |
| GET /api/employees | 查询员工（keyword、offset、limit） | view |
| POST /api/employees | 新建员工 | master.manage |
| PATCH /api/employees/{employee_id} | 修改员工 | master.manage |
| DELETE /api/employees/{employee_id} | 删除员工 | master.manage |
| GET /api/operation-defaults | 查看默认操作人设置 | view |
| GET /api/operation-defaults/effective | 按日期与操作类型解析生效默认操作人 | view |
| PUT /api/operation-defaults | 保存默认操作人设置 | master.manage |
| GET /api/configs | 查看系统配置 | view |
| PATCH /api/configs/{key} | 修改系统配置 | config.manage |
| GET /api/users | 查询用户 | user.manage |
| POST /api/users | 新建用户（角色、权限、关联员工） | user.manage |
| PATCH /api/users/{user_id} | 修改用户 | user.manage |
| POST /api/users/{user_id}/reset-password | 重置用户密码 | user.manage |

### 5.4 入库、取样、批次与期初

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| GET /api/inbounds | 查询入库单（status、material_id、lot_number、offset、limit） | view |
| POST /api/inbounds | 创建入库单 | inbound.create |
| GET /api/inbounds/{inbound_id} | 入库单详情（含包装明细） | view |
| PATCH /api/inbounds/{inbound_id} | 入库更正（需要 reason） | inbound.edit |
| DELETE /api/inbounds/{inbound_id} | 删除入库单及其流水（保留关联待补录） | inbound.delete |
| GET /api/inbounds/samples | 查询已取样记录 | view |
| GET /api/inbounds/samples/pending-reentry | 查询待补录取样记录 | view |
| POST /api/inbounds/{inbound_id}/sample | 登记取样（package_id、sample_weight、sampled_at 等） | sample.create |
| POST /api/inbounds/samples/batch | 批量取样（整批事务，items 最多 200 项） | sample.create |
| PATCH /api/inbounds/samples/{sample_id} | 更正取样 | sample.edit |
| DELETE /api/inbounds/samples/{sample_id} | 删除取样记录 | sample.delete |
| GET /api/lots | 查询批次 | view |
| GET /api/lots/{lot_id} | 批次详情 | view |
| DELETE /api/lots/{lot_id} | 删除孤立批次（无单据引用） | inbound.delete |
| POST /api/lots/{lot_id}/expire | 确认批次过期 | expire.process |
| POST /api/initial-stocks | 期初库存初始化（支持包装明细） | initial_stock.create |

### 5.5 领用、退料与领料单

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| POST /api/issues/preview | 领用试算（不落库），返回选包、实领量、应退量、缺口 | view |
| POST /api/issues | 创建领用单 | issue.create |
| GET /api/issues | 查询领用单（status、material_id、order_no、offset、limit） | view |
| GET /api/issues/{issue_id} | 领用单详情（含包装明细、退料单） | view |
| PATCH /api/issues/{issue_id} | 领用单更正（reason；业务时间/需求量/操作人） | issue.edit |
| DELETE /api/issues/{issue_id} | 删除领用单（关联退料转为待补录） | issue.delete |
| POST /api/issues/{issue_id}/return | 单笔退料 | return.create |
| POST /api/issues/picking-list | 领料单红字明细（按批号拆分，JSON） | view 或 issue.create |
| POST /api/issues/picking-list/export | 导出领料单明细 Excel（xlsx） | view 或 issue.create |
| GET /api/returns | 查询退料记录（pending_reentry、material_id、lot_number） | view |
| POST /api/returns/batch | 批量退料（整批事务） | return.create |
| PATCH /api/returns/{return_id} | 更正退料（时间、操作人；包材可改退料数量） | return.edit |
| DELETE /api/returns/{return_id} | 删除退料单（重新打开领用单） | return.delete |

### 5.6 库存、台账、有效期与看板

| 方法与路径 | 用途 | 权限 |
| --- | --- | --- |
| GET /api/stocks/summary | 库存汇总（material_id、group_by=material 或 name） | view |
| GET /api/stocks/issuable-packages | 当前可领用包装列表（已过滤待取样/过期/待补录） | view |
| GET /api/stocks/lots | 库存批次查询（material_id、lot_id、lot_number、status、material_name） | view |
| GET /api/stocks/packages | 库存包装查询（material_id、lot_id、lot_number、status、material_name） | view |
| GET /api/ledger | 库存台账流水查询（日期、物料、类型、批号、操作人、单号等） | view |
| GET /api/ledger/latest-material | 最近发生操作的物料（用于默认预览） | view |
| GET /api/ledger/transactions/{request_id}/versions | 按请求标识查看流水版本链 | view |
| GET /api/ledger/export | 导出台账 CSV | ledger.export |
| GET /api/expiry | 临期与过期待处理列表 | view |
| GET /api/dashboard | 工作台统计 | view |

## 6. 核心联动流程与调用示例

> 示例中的主机、账号、物料 ID、员工 ID 均为占位符，请按实际环境替换。示例仅展示调用格式，不包含真实凭据。

### 6.1 登录获取令牌

~~~bash
export LEDGER_BASE="http://<台账服务器>:8080/api"

curl -s -X POST "$LEDGER_BASE/auth/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=ledger_integration&password=<INTEGRATION_PASSWORD>"
~~~

返回：

~~~json
{
  "access_token": "<TOKEN>",
  "token_type": "bearer",
  "expires_in": 28800
}
~~~

后续请求示例：

~~~bash
export TOKEN="<access_token>"
curl -s "$LEDGER_BASE/auth/me" -H "Authorization: Bearer $TOKEN"
~~~

### 6.2 查询物料与当前库存

~~~bash
# 按名称/编码关键字查询启用物料，获取 material_id
curl -s "$LEDGER_BASE/materials?keyword=AES&is_active=true&limit=200" \
  -H "Authorization: Bearer $TOKEN"

# 按原料名称汇总库存
curl -s "$LEDGER_BASE/stocks/summary?group_by=name" \
  -H "Authorization: Bearer $TOKEN"

# 查看当前可领用包装（含批号、批次、有效期、规格、余量、开封状态、上次退料标记）
curl -s "$LEDGER_BASE/stocks/issuable-packages" \
  -H "Authorization: Bearer $TOKEN"
~~~

对接要点：

- 生产项目必须保存自己的物料编码与台账 material_id 的映射；也可以用 GET /api/materials 动态查询。
- /api/stocks/summary 返回的 available_weight、pending_sample_weight、issued_unreturned_weight、expired_weight、total_weight 均为字符串小数。
- /api/stocks/issuable-packages 是实时可领用口径（排除待取样、过期、待补录等），但最终能否领用仍以试算/过账时后端计算为准。

### 6.3 领用试算

请求：

~~~bash
curl -s -X POST "$LEDGER_BASE/issues/preview" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "material_id": 101,
    "requested_weight": "24.500",
    "issued_at": "2026-12-23T10:00:00+08:00"
  }'
~~~

返回主要字段：

~~~json
{
  "material": { "id": 101, "code": "AES", "name": "AES ESB70", "unit": "kg" },
  "requested_weight": "24.500",
  "total_available_weight": "100.000",
  "actual_weight": "24.615",
  "expected_return_weight": "0.115",
  "shortage_weight": "0.000",
  "can_issue": true,
  "packages": [
    {
      "sequence_no": 1,
      "lot_number": "K269064022",
      "lot_id": 52,
      "package_id": 301,
      "current_weight": "24.615",
      "issue_weight": "24.615",
      "material_code": "AES",
      "material_name": "AES ESB70"
    }
  ],
  "sample_adjustments": []
}
~~~

说明：

- 试算不落库、不占库存，可以用于生产项目提前校验是否足够。
- 系统按同一原料名称组统一选包，按以下顺序：上次退料同批次同包装优先 → 批次入库时间升序 → 同批次已开封优先；有效期只用于拦截过期批次。
- 因为按整包装领取，actual_weight 通常大于或等于 requested_weight，差额 expected_return_weight 即理论退料数量。
- can_issue=false 时 shortage_weight 为缺口数量，不要继续建单，应先补货/入库/取样或等待退料回库。

### 6.4 创建领用单

~~~bash
curl -s -X POST "$LEDGER_BASE/issues" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "request_id": "PROD-MO20261223-001-LINE01-ISSUE",
    "material_id": 101,
    "requested_weight": "24.500",
    "issued_at": "2026-12-23T10:00:00+08:00",
    "operator_employee_id": 5,
    "remark": "MO20261223-001 / 产品批号 DDSW261212001 / 制作组"
  }'
~~~

请求字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| request_id | 是 | 1~100 字符，幂等键；重试必须保持一致 |
| material_id | 是 | 台账物料 ID；同名多编码自动按名称组选包 |
| requested_weight | 是 | 生产需求量，字符串小数；包材必须整数 |
| issued_at | 否 | 领用业务时间；省略取服务端当前时间；不得晚于当前时间 |
| operator_employee_id | 否 | 实际领用员工 ID（来自 /api/employees，需在业务日期在职） |
| operator_name | 否 | 外来人员/手填操作人姓名；与 employee_id 不要同时传 |
| remark | 否 | 最长 500 字，可放生产工单、产品名称、产品批号等追溯信息 |
| restore_return_id | 否 | 仅用于待补录退料恢复，普通生产对接不要传 |

重要说明：

- 如果 operator_employee_id 与 operator_name 都不传，接口会以当前登录账号的姓名作为操作人（不会自动替换成默认操作人配置）。集成账号通常不是实际生产人员，**建议显式传入 operator_employee_id 或 operator_name**。
- 未传 issued_at 时按当前时间；如果补录过去时间，后端会按该历史时点检查可用库存，库存不足会返回 409“历史时点可用库存不足，缺口…kg”。生产系统应按实际业务时间顺序提交，不要随意倒填。
- 返回 IssueResponse 关键字段：
  - id、order_no：台账领用单 ID 与单号，请保存到生产系统；
  - status：ISSUED 表示已领用且存在应退量（待退料）；实际恰等于需求量时可能直接 CLOSED；
  - requested_weight / actual_weight / expected_return_weight / returned_weight；
  - packages[]：实际消耗的包装顺序、lot_number、material_code/name、weight（每包领用重量）；
  - return_order：若已退料则返回退料单信息。
- 注意：**当前接口不能指定领用批次或包装**，由系统按 FIFO 规则自动选包。如果生产项目必须指定批号，需要在业务规则和接口层扩展（见第 8 节）。

幂等重试：

- 超时或网络异常时，使用相同 request_id 和相同请求体重试，会返回同一张领用单，不会重复扣库存。
- 同一 request_id 改过数量/物料/时间再次提交会返回 409，请先查询生产侧映射或联系人工核对。

### 6.5 查询领用、领料单红字明细与导出

~~~bash
# 按状态/单号/物料查询领用单
curl -s "$LEDGER_BASE/issues?status=ISSUED&order_no=ISS&limit=200" \
  -H "Authorization: Bearer $TOKEN"

# 查询单张领用单详情（包含关联包装与退料单）
curl -s "$LEDGER_BASE/issues/12345" \
  -H "Authorization: Bearer $TOKEN"

# 按领用单 ID 获取领料单明细（按批号拆行）
curl -s -X POST "$LEDGER_BASE/issues/picking-list" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"order_ids":[12345,12346]}'

# 导出领料单明细 Excel
curl -s -X POST "$LEDGER_BASE/issues/picking-list/export" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"order_ids":[12345]}' \
  -o picking_list.xlsx
~~~

领料单明细字段：

| 字段 | 说明 |
| --- | --- |
| index | 顺序号 |
| issue_id / order_no | 领用单 ID / 单号（用于内部关联，前端结果表不显示单号） |
| material_name / material_code | 原料名称/编码 |
| lot_id / lot_number | 实际领用批次 |
| unit / is_packaging | 单位与是否包材 |
| requested_weight | 该批分摊的请领数量（按实际消耗分配到各批） |
| issued_weight | 该批领料数量 |
| return_weight | 该批退料数量（未退料时按理论退料量归属，已退料时按实际退料量；无退料的批次为 0） |

说明：

- 同一原料跨多个批次时按批号拆行；每行满足“该批实领 − 该批请领 = 该批退料”的原料平衡关系。
- picking-list 返回字段含 order_no 便于系统间关联，导出 Excel 列固定为：序号、原料名称、原料编码、批号、请领数量、该批领料数量、退料数量、单位（不含领用单号）。
- 领用单 ID 可通过创建领用接口的返回体或 GET /api/issues 查询获得。

### 6.6 退料（单笔、批量与更正）

#### 6.6.1 单笔退料

~~~bash
POST /api/issues/{issue_id}/return
Authorization: Bearer <TOKEN>
Content-Type: application/json

{
  "request_id": "PROD-MO20261223-001-LINE01-RETURN",
  "returned_at": "2026-12-24T13:00:00+08:00",
  "operator_employee_id": 5,
  "remark": "生产余料退回"
}
~~~

包材退料可追加（原料不可传）：

~~~json
{
  "request_id": "PROD-MO20261223-001-LINE02-RETURN",
  "returned_at": "2026-12-23T17:00:00+08:00",
  "return_weight": "7",
  "operator_employee_id": 5,
  "remark": "包材损耗 1 个，实退 7 个"
}
~~~

字段与规则：

| 字段 | 说明 |
| --- | --- |
| request_id | 必填，幂等键 |
| returned_at | 可选；省略时取服务端当前时间；不得早于原领用时间，且不得晚于 max(当前时间, 原领用时间+1天) |
| return_weight | 仅包材可传；必须为整数、大于 0、不得高于理论退料数量；省略或等于理论退料量时按理论退料量；低于理论退料量的差额作为损耗不入库 |
| operator_employee_id / operator_name | 退料操作人，可省略（默认当前集成账号）；建议显式传实际退料人 |
| remark | 可选，最长 500 字 |

- 原料退料数量由系统计算并锁定（等于理论退料量），传 return_weight 会返回 400“原料退料数量由系统计算，不可手改”。
- 退料成功后原领用单通常转为 CLOSED，返回体是整张 IssueResponse（含 return_order）。
- 默认退料时间规则（界面默认，不是 API 强制）：原料为原领用日期次日 13:00，内包材次日 17:00，外包材当天 17:00，可手动修改。

#### 6.6.2 批量退料

~~~bash
POST /api/returns/batch
Authorization: Bearer <TOKEN>
Content-Type: application/json

{
  "batch_id": "PROD-MO20261223-RETURN-BATCH-01",
  "operator_employee_id": 5,
  "remark": "生产退料",
  "items": [
    {
      "issue_id": 12345,
      "request_id": "PROD-MO20261223-001-LINE01-RETURN",
      "returned_at": "2026-12-24T13:00:00+08:00"
    },
    {
      "issue_id": 12346,
      "request_id": "PROD-MO20261223-001-LINE02-RETURN",
      "returned_at": "2026-12-23T17:00:00+08:00",
      "return_weight": "90"
    }
  ]
}
~~~

- batch_id：必填，1~50 位，仅允许字母、数字、点、下划线、短横线。
- items：1~200 项，每个 item 的 issue_id、request_id 必填；returned_at/return_weight 可选；同一 issue 不能重复出现。
- 所有行共享顶层 operator 与 remark。
- 整批事务：任一行失败全部回滚并返回 400（错误信息带行号），不会部分退料。
- 重复提交同一批相同内容：返回 existing=true，不重复生成退料单。

#### 6.6.3 更正退料（含包材数量更正）

~~~bash
PATCH /api/returns/{return_id}
Authorization: Bearer <TOKEN>
Content-Type: application/json

{
  "request_id": "CORRECT-RET-20261224-01",
  "reason": "退料数量录入错误",
  "return_weight": "88"
}
~~~

- 可改字段：returned_at、return_weight（仅包材）、operator_employee_id/operator_name，至少提供一项变更；reason 必填（1~500 字）。
- 包材 return_weight 必须为整数、大于 0、不得高于理论退料数量；保存后会重放该物料全部流水并更新库存、已退量、台账及旧版本审计；原料修改数量会被拒绝。
- 同一 request_id 表示同一次更正请求，重复提交相同内容返回已有结果；不同内容返回 409。
- 记录修改前后值到业务编辑日志，保留旧流水版本用于审计。

### 6.7 入库、取样、期初、过期与台账

- 入库创建（需 inbound.create）：

~~~bash
POST /api/inbounds
{
  "request_id": "RECV-20261223-001",
  "material_id": 101,
  "lot_number": "K269064022",
  "supplier": "供应商名称",
  "production_date": "2026-12-01",
  "expiry_date": "2027-12-01",
  "package_weight": "25.000",
  "package_count": 4,
  "received_at": "2026-12-23T09:00:00+08:00",
  "remark": "采购收货"
}
~~~

说明：原料新入库单通常为 PENDING_SAMPLE（待取样），完成取样后才可领用；包材取样为无损确认（不扣包装余量、不生成 SAMPLE 流水）。入库同时支持包装规格 + 包装数量或包装形态 + 实际重量两种口径（具体字段以 OpenAPI 为准）。

- 取样（需 sample.create，支持单笔或批量）：

~~~bash
POST /api/inbounds/{inbound_id}/sample
{
  "request_id": "SAMPLE-20261223-001",
  "package_id": 301,
  "sample_weight": "0.060",
  "sampled_at": "2026-12-23T09:10:00+08:00"
}

# 批量取样：待取样单多选后一次提交，整批事务，任一行失败全部回滚
POST /api/inbounds/samples/batch
{
  "batch_id": "SAMPLE-BATCH-20261223-01",
  "operator_employee_id": 5,
  "remark": "批量取样",
  "items": [
    {
      "inbound_id": 101,
      "request_id": "SAMPLE-BATCH-1-101",
      "package_id": 301,
      "sample_weight": "0.060",
      "sampled_at": "2026-12-23T09:10:00+08:00"
    }
  ]
}
~~~

- 期初库存（需 initial_stock.create）：POST /api/initial-stocks，支持一次传多个包装明细，用于上线初始化；期初批次直接生效，无需取样。
- 过期确认（需 expire.process）：POST /api/lots/{lot_id}/expire，传 request_id、expired_at、操作人、备注。
- 台账查询（需 view）：

~~~bash
GET /api/ledger?material_scope=RAW&date_from=2026-12-01&date_to=2026-12-31&limit=200
GET /api/ledger/export?material_scope=RAW&date_from=2026-12-01&date_to=2026-12-31
~~~

台账流水按批次分组，返回入库时间、入库数量、出库时间、出库数量、库存剩余、操作者、备注、批号等；CSV 导出需 ledger.export 权限，文件名包含类型与物料名称/编码。

### 6.8 批量导入接口

- 模板下载：GET /api/bulk-imports/templates/{operation}（operation=inbound 或 issue），返回 xlsx 二进制，文件名如“入库批量导入模板.xlsx”或“领用批量导入模板.xlsx”。
- 预览校验：POST /api/bulk-imports/{operation}/preview，multipart/form-data，字段 file（.xlsx 或 .csv，≤5MB、≤200 行）；预览逐行校验并试算，不落库。
- 确认入账：POST /api/bulk-imports/{operation}/commit，multipart/form-data，字段 file 与 batch_id；整批事务，任一行失败整批回滚；同一 batch_id 重复提交幂等。
- 对接建议：自动化系统优先直接调用创建接口；批量导入接口更适合人工填表或历史数据补录。若生产系统需要生成模板文件，可使用 GET templates 下载标准模板填充后再上传。

## 7. 关键业务规则与对接约束

1. **库存权威在台账系统**：库存余额只能由流水全量重放计算，任何库存变化都必须通过 API 完成；不要直接写库。
2. **整包领用与 FIFO**：领用按同名物料组选整包，按“上次退料同批次同包装优先 → 批次入库时间升序 → 同批次已开封优先”；有效期只用于拦截过期批次。不能通过接口指定批号/包装。
3. **数量口径**：
   - 原料最多 3 位小数；包材必须整数（入库规格/数量、期初、取样、领用、退料、更正）。
   - 实际领取量 = 所选整包合计；理论退料量 = 实际领取量 − 请领量。
   - 原料退料数量锁定为理论退料量；包材退料数量可调低（整数、>0、≤理论上限），差额作为损耗不入库。
4. **时间规则**：
   - 入库、领用业务时间不得晚于当前时间；领用省略取当前时间。
   - 退料时间不得早于原领用时间，不得晚于 max(当前时间, 原领用时间+1天)。
   - 补录历史领用会按历史时点库存重放校验，可能返回 409“历史时点可用库存不足，缺口…”。集成时请按业务时间顺序提交，或使用当前真实时间。
5. **待取样与过期**：新入库批次需取样确认后才可领用；过期批次禁止领用；到期日当天可领用，次日过期。退料后余料如已过期会生成过期流水。
6. **同名归集**：同名（忽略首尾空白和英文大小写）不同编码统一选包/统计/展示；物料编码唯一；已有批次/领退料的物料不可改名称。
7. **作废与更正**：已过账单据不覆盖原记录，更正保留版本链与前后值；删除有联动约束（删除领用会产生待补录退料，删除入库会产生待补录取样/领用/退料），生产对接应优先使用更正接口或人工审核，不要随意删除。
8. **作废/取消**：系统没有“撤销/反过账”接口；错单需通过 PATCH 更正或 DELETE 删除（均有权限与业务限制），删除后可能需要重新补录关联单据。生产项目应设计补偿流程而不是直接删除。
9. **批量事务**：所有批量接口整批原子性，失败即全回滚；批量导入确认后无法部分撤销。
10. **时区**：默认 Asia/Shanghai；请统一以带时区 ISO 8601 传递业务时间，避免跨时区/跨零点批次错位。

## 8. 现状差距与增强建议

### 8.1 可直接使用、无需改造的能力

- 生产项目后端通过 /api 登录、查询物料/库存/可领包装、试算并创建领用、查询领用与领料单明细、创建退料（单笔/批量）、更正退料、查询台账、导出台账/领料单。
- 通过专用集成账号 + 细粒度权限控制访问范围。
- 通过 request_id 幂等 + 整批事务实现可靠重试。
- 通过 HTTPS 反向代理与 IP 白名单实现基本安全接入。

### 8.2 当前缺口与影响

| 缺口 | 现状 | 对生产联动的影响 | 建议 |
| --- | --- | --- | --- |
| 无 CORS 配置 | main.py 未启用 CORS 中间件 | 浏览器跨域直连被拦截；服务端调用无影响 | 推荐生产后端代理；如浏览器直连需加 CORS 白名单 |
| 无 Webhook/事件推送 | 只有查询/导出接口 | 生产系统需轮询库存、领用状态或台账变化 | 短期轮询（如 30~60 秒）或生产动作驱动查询；后续增加 outbox/Webhook |
| 无专用 API Key/OAuth 客户端 | 只能用户名密码换 JWT，8 小时有效，无 refresh token | 集成账号需定期重登；账号权限绑人 | 短期使用专用账号 + 密码安全保管；长期增加服务账号/API Key/刷新令牌 |
| 无生产工单/BOM/产品批号字段 | 领用只有 material_id、request_id、remark 等 | 只能在 remark 写外部编号，无法按工单精确检索 | 短期用 request_id 前缀 + remark；长期给 issue/inbound 增加 external_order_no、product_batch 等字段及查询条件 |
| 不能指定领用批次/包装 | 固定 FIFO 自动选包 | 无法满足“指定某批号必须先进先出”以外的特殊追溯要求 | 需要评审业务规则后，新增指定包装/批次接口或预占接口（会改变 FIFO 规则） |
| 无库存预占/冻结 | 只有待取样/过期/待补录限制 | 并发生产计划可能同时看到同一库存，只有下单时校验 | 由生产项目串行排队，或后续增加 reservation 接口 |
| 无合并“领用+退料”原子接口 | 领用与退料是两个独立单据/请求 | 需要在生产系统中分两步调用并各自保证幂等 | 可继续分步调用；若要求同事务可扩展组合接口 |
| 单仓库/单台账实例 | 无多仓库、多工厂维度 | 多工厂需要分实例或扩展库存维度 | 当前按单实例单台账规划；多组织需另立项改造 |
| OpenAPI 文档未通过生产代理暴露 | nginx 只代理 /api/ | 生产对接无法直接打开 /docs | 本文档已覆盖接口；需要在线调试时可在内网访问 backend:8000 或扩展 nginx 路由 |

### 8.3 建议的分阶段落地

**第一阶段（不改台账业务代码即可对接）**

1. 台账系统创建专用集成账号并分配最小权限，设置强密码；
2. 在 8080 之前部署 HTTPS 与访问控制，生产项目后端配置台账 API 地址；
3. 生产项目建立外部业务与台账的映射表（生产工单号、行号、material_id、request_id、issue_id/order_no、return_id/order_no、同步状态、最后错误）；
4. 按“库存查询/试算 → 创建领用 → 回写单据 ID → 退料（如需要）→ 对账查询”实现闭环，所有写请求固定使用 request_id 幂等重试；
5. 每日/每班次用 GET /api/ledger 或导出文件对账库存数量与台账流水；
6. 先在生产项目测试环境使用台账验证库联调，覆盖成功、库存不足、重复请求、权限拒绝、退料超理论量等异常场景。

**第二阶段（如需更紧密联动再排期开发）**

1. 增加服务账号/API Key 或 OAuth2 客户端凭证 + 刷新令牌；
2. 增加生产工单、产品名称、产品批号、BOM 行、外部单号等字段及查询索引；
3. 增加事件订阅/Webhook（领用、退料、入库、过期、待补录变化）或变更时间增量接口；
4. 如业务确需指定批号/预占库存/领退合并，再单独评审规则并开发对应接口；
5. 增加 API 版本前缀（如 /api/v1）、OpenAPI 文档网关、限流与审计指标。

## 9. 对接验收清单

- [ ] 集成账号权限最小化，能登录且权限符合预期；无权限接口返回 403。
- [ ] 使用测试环境验证登录过期（401）后重新登录与同一 request_id 重试。
- [ ] 物料查询/库存汇总/可领包装与页面数据一致。
- [ ] 领用试算 can_issue、actual_weight、expected_return_weight 与页面一致。
- [ ] 创建领用后：生产系统保存 issue_id/order_no/request_id；台账列表和领料单明细一致。
- [ ] 重复提交相同 request_id 返回同一单据，不重复扣库存；修改内容重用 request_id 返回 409。
- [ ] 原料退料数量不可手改，包材可传 return_weight 且不超过理论退料数量；超限返回 400。
- [ ] 批量退料任一行失败时全部回滚，核对台账无新流水。
- [ ] 请求时间、批号、单位、小数位、备注长度（≤500）等边界符合约定。
- [ ] 每日对账能通过台账查询/导出核对领用、退料、结存数量。
- [ ] 异常场景（库存不足、待取样、过期、待补录）有明确提示与补偿流程。

## 10. 最终建议

**当前原料台账系统已经可以适配生产项目的联动调用**：直接以 REST API（/api）作为库存与领退料业务服务，生产项目后端负责编排、映射和补偿即可。现有权限、幂等、事务和台账重放机制足以支撑“按生产批次/工单领用原料、登记退料、核对库存”的核心联动。

如果生产项目要求“生产工单/产品批号结构化存储、指定批号领用、库存预占、事件实时推送、服务账号免密/自动续期”，这些属于当前系统尚未覆盖的能力，需要按第 8 节分阶段扩展。建议先完成第一阶段核心 API 对接，待业务跑通后再决定是否投入第二阶段改造。
