# 智能客服与工单处理系统（Harness Deep Agent）

基于 **FastAPI + Deep Agent + Agent Harness** 的一站式智能客服与工单处理平台。系统把大模型 Agent 能力与真实客服业务（客户、订单、物流、退款、投诉、工单）打通，既提供面向客户的智能对话，也提供面向客服/主管/管理员的运营后台。

- 后端：FastAPI + SQLAlchemy + PostgreSQL + Redis + Milvus
- Agent：Supervisor / Planner / Executor / SubAgent / Reflection 多智能体编排
- Harness：Runtime、Lifecycle、Tool、Permission、Memory、Skill、Event、State 八大运行时能力
- 前端：Vue 3 + Vite + Pinia + Vue Router + Element Plus

> 默认使用 `mock` LLM 与离线 hash embedding，**不配置任何外部模型密钥也能完整跑通对话、工具调用、RAG 检索与工单流程**，适合本地演示和二次开发。

---

## 目录

- [核心能力](#核心能力)
- [技术栈](#技术栈)
- [系统架构](#系统架构)
- [目录结构](#目录结构)
- [快速开始](#快速开始)
- [配置说明](#配置说明)
- [核心流程](#核心流程)
- [数据模型](#数据模型)
- [API 概览](#api-概览)
- [前端页面](#前端页面)
- [测试与质量](#测试与质量)
- [部署](#部署)
- [安全与生产注意事项](#安全与生产注意事项)
- [已知说明](#已知说明)

---

## 核心能力

### 智能客服

- 多轮会话、会话列表、历史消息持久化
- 意图识别 → 任务规划 → 子 Agent 执行 → 反思校验 → 生成中文答复
- SSE 流式输出：思考过程、执行计划、工具调用、工具结果、最终答复实时推送
- 显式「转人工」或反思判定需要人工时，自动创建/更新工单
- 幂等键支持：相同请求在有效期内复用首次结果，避免重复退款/建单

### 业务闭环

- **客户**：资料、会员等级、积分、消费画像
- **订单**：查询、修改收货信息、取消订单
- **物流**：轨迹查询、异常识别、异常上报
- **退款**：资格判断、退款申请、进度查询、审批
- **投诉**：投诉分析、处理方案、投诉跟踪
- **工单**：创建、分配、转派、更新、升级、关闭、看板与 SLA
- **知识库**：文档上传/导入、分类、混合检索、检索测试
- **监控**：任务、工具调用、事件、异常、执行日志、性能指标

### Agent Harness

| 子系统 | 作用 |
|---|---|
| Runtime | Agent 运行封装、并发调度、超时控制、运行快照 |
| Lifecycle | 任务生命周期状态与钩子 |
| Tool Manager | 工具注册、加载、权限过滤、执行与结果封装（内置 24 个业务工具） |
| Permission Manager | 角色权限、访问策略、写操作审批与审批回放 |
| Memory Manager | 短期记忆、摘要记忆、长期记忆、客户画像（Redis / 内存降级） |
| Skill Manager | 基于 Markdown 的技能定义、匹配与执行（内置 5 个技能） |
| Event Manager | 事件总线、事件持久化、SSE 实时订阅 |
| State Manager | 任务状态、阶段推进、检查点保存与恢复 |

### Deep Agent

- **Supervisor**：意图识别、上下文组装、流程编排、最终答复、转人工
- **Planner**：根据技能与业务规则生成结构化执行计划
- **Executor**：按依赖调度子 Agent / 工具，记录执行追踪
- **SubAgents**：账号、知识、物流、订单、支付、工单 6 类专业子 Agent
- **Reflection**：结果校验、置信度评估、问题识别、有界重试（只重试只读步骤，避免重复写操作）

---

## 技术栈

### 后端

| 类别 | 选型 |
|---|---|
| Web 框架 | FastAPI、Uvicorn、Starlette |
| 数据访问 | SQLAlchemy 2.x、Alembic、psycopg 3 |
| 主数据库 | PostgreSQL 16 |
| 缓存 / 短期记忆 / 任务协调 | Redis 7 |
| 向量数据库 | Milvus 2.4（不可用时自动降级为进程内检索） |
| 认证 | JWT（PyJWT，Access + Refresh Token） |
| LLM | OpenAI 兼容接口 / Ollama / Mock |
| RAG | BM25 + 向量检索 + RRF 融合 + Reranker（可选） |
| 测试 | pytest、pytest-asyncio |
| 代码质量 | ruff |

### 前端

| 类别 | 选型 |
|---|---|
| 框架 | Vue 3（Composition API） |
| 构建 | Vite 7 |
| 状态管理 | Pinia |
| 路由 | Vue Router 4 |
| UI | Element Plus + Icons |
| HTTP | Axios |
| 流式通信 | fetch + ReadableStream 的 SSE 封装（支持 POST 与 Authorization 头） |

### 运行环境

- Python **3.12**（项目与 Dockerfile 的目标版本）
- Node.js **>= 20.19.0**
- PostgreSQL、Redis（完整功能所需；缺失时后端可降级启动）
- Milvus（可选，缺失时 RAG 使用内存向量检索）

---

## 系统架构

```text
┌─────────────────────────────────────────────────────────────┐
│                     Vue 3 前端（SPA）                        │
│  智能客服 / 客户 / 订单 / 物流 / 退款 / 投诉 / 工单 / 知识库   │
│  Agent 配置 / Harness 管理 / 权限审批 / 系统监控               │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP + SSE (/api/v1)
┌───────────────────────────▼─────────────────────────────────┐
│                        FastAPI 应用                          │
│  中间件（请求追踪）/ 统一响应 / 异常处理 / JWT 认证 / RBAC      │
│                                                             │
│  ┌─────────────── 业务服务层 ───────────────┐                 │
│  │ chat / customer / order / logistics /    │                 │
│  │ refund / complaint / ticket / knowledge  │                 │
│  │ agent / task / permission / monitor      │                 │
│  └───────────────────┬──────────────────────┘                 │
│                      │                                       │
│  ┌───────────────────▼──────────────────────┐                 │
│  │              Agent Harness                │                 │
│  │ Runtime · Lifecycle · Tool · Permission   │                 │
│  │ Memory · Skill · Event · State            │                 │
│  └───────────────────┬──────────────────────┘                 │
│                      │                                       │
│  ┌───────────────────▼──────────────────────┐                 │
│  │               Deep Agent                  │                 │
│  │ Supervisor → Planner → Executor           │                 │
│  │      ↑            ↓          ↓            │                 │
│  │  Reflection   SubAgents   24 Tools        │                 │
│  └───────────────────┬──────────────────────┘                 │
│                      │                                       │
│              LLM Provider + RAG                              │
└──────────┬───────────────┬───────────────┬───────────────────┘
           │               │               │
     PostgreSQL          Redis           Milvus
   （24 张业务表）   （记忆/缓存/任务）  （知识向量）
```

### 请求分层

```text
API Router → Service → Repository / Harness 子系统 → 数据库
                 ↓
           SupervisorAgent / AgentRunner
                 ↓
     Planner → Executor → SubAgent → Tool
                 ↓
            Reflection → Answer
```

---

## 目录结构

```text
Harness Deep Agent_code/
├── back/                          # 后端
│   ├── app/
│   │   ├── api/v1/                # REST API 路由（20 个模块）
│   │   ├── agents/                # Deep Agent：supervisor / planner / executor / subagents / reflection / context / prompts
│   │   ├── harness/               # Agent Harness 八大子系统
│   │   │   ├── runtime/           # 运行封装、调度、超时、执行上下文
│   │   │   ├── lifecycle/         # 生命周期
│   │   │   ├── tool_manager/      # 工具注册/加载/执行
│   │   │   ├── permission_manager/# 权限策略与审批
│   │   │   ├── memory_manager/    # 短期/摘要/长期/画像记忆
│   │   │   ├── skill_manager/     # 技能定义、注册、加载
│   │   │   ├── event_manager/     # 事件总线、持久化、SSE
│   │   │   └── state_manager/     # 状态与检查点
│   │   ├── core/                  # 配置、常量、安全、日志、异常、RBAC 目录
│   │   ├── database/
│   │   │   ├── postgres/          # 连接、ORM 模型、仓储
│   │   │   ├── redis/             # 缓存、任务、键规范
│   │   │   └── milvus/            # 向量集合管理与连接
│   │   ├── llm/                   # Provider 工厂（mock / openai / ollama / auto）
│   │   ├── rag/                   # 文档解析、切分、BM25、向量、RRF、重排、上下文
│   │   ├── monitor/               # 任务/工具/事件/日志/指标监控
│   │   ├── schemas/               # Pydantic 请求/响应模型
│   │   ├── services/              # 业务服务（聊天、订单、退款、工单、售后等）
│   │   ├── skills/builtin/        # 5 个内置 SKILL.md
│   │   ├── tools/                 # 24 个业务工具
│   │   ├── dependencies.py        # 数据库会话、当前用户、RBAC 校验
│   │   └── main.py                # FastAPI 入口
│   ├── migrations/                # Alembic 迁移（24 张表基线）
│   ├── scripts/                   # init_db.py、qa_benchmark.py
│   ├── tests/                     # unit / api / integration / agent
│   ├── data/                      # 知识文档、检查点等运行时数据
│   ├── docker/docker-compose.yml  # PostgreSQL / Redis / etcd / MinIO / Milvus / 后端
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── create_tables.py
│   └── .env.example               # 环境变量模板
├── front/                         # 前端
│   ├── src/
│   │   ├── api/                   # Axios 接口封装（20 个模块）
│   │   ├── components/            # 业务组件（chat / harness / ticket / order ...）
│   │   ├── composables/           # useChat / useAgentTask / useSSE / usePermission
│   │   ├── layouts/               # AuthLayout / MainLayout
│   │   ├── router/                # 路由表 + 路由守卫 + 角色访问控制
│   │   ├── stores/                # Pinia 状态
│   │   ├── utils/                 # 请求、鉴权、事件解析、格式化
│   │   ├── views/                 # 48 个页面
│   │   ├── App.vue
│   │   └── main.js
│   ├── public/
│   ├── vite.config.js             # 开发端口 5173，/api 代理到 8000
│   ├── package.json
│   └── .env.development / .env.production
└── README.md
```

---

## 快速开始

### 1. 启动基础设施（推荐 Docker）

```bash
cd back/docker
docker compose up -d postgres redis etcd minio milvus
```

对应端口：

| 服务 | 端口 |
|---|---|
| PostgreSQL | 5432 |
| Redis | 6379 |
| Milvus | 19530（监控 9091） |
| etcd | 2379（内部） |
| MinIO | 9000（控制台 9001） |

> 只启动 PostgreSQL + Redis 也能运行核心业务；Milvus 不可用时 RAG 自动降级为进程内向量检索。

### 2. 后端

```bash
cd back

# 创建虚拟环境（Windows）
python -m venv .venv
.venv\Scripts\activate

# 安装依赖（见下方依赖清单）
pip install fastapi "uvicorn[standard]" "sqlalchemy>=2" "psycopg[binary]" \
            pydantic pydantic-settings redis pymilvus alembic PyJWT httpx python-multipart

# 配置环境变量
copy .env.example .env        # Windows
# cp .env.example .env        # Linux / macOS

# 建表 + 写入 RBAC 种子与管理员
alembic upgrade head
python scripts/init_db.py --seed

# 启动服务
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

启动后：

- 服务信息：<http://127.0.0.1:8000/>
- Swagger 文档：<http://127.0.0.1:8000/docs>
- ReDoc：<http://127.0.0.1:8000/redoc>
- 健康检查：`GET /health/live`、`GET /health/ready`

默认管理员（来自 `.env.example`，**生产环境必须修改**）：

```text
用户名：admin
密码：admin123
```

开发依赖（可选）：

```bash
pip install pytest pytest-asyncio ruff
```

### 3. 前端

```bash
cd front
npm install
npm run dev
```

访问 <http://127.0.0.1:5173>。Vite 会把 `/api` 代理到 `http://127.0.0.1:8000`。

生产构建：

```bash
npm run build       # 输出到 front/dist
npm run preview     # 本地预览构建产物
```

### 4. 验证

```bash
# 后端测试（需要 PostgreSQL + Redis，使用独立测试库）
cd back
pytest

# 代码检查
ruff check app tests
```

---

## 配置说明

配置统一由 `back/app/core/config.py` 读取，来源为环境变量与 `back/.env`（大小写不敏感）。`.env` 已被 Git 忽略，请勿提交真实密钥。

### 关键配置项

| 变量 | 说明 | 默认值 |
|---|---|---|
| `APP_ENV` | `development` / `testing` / `production` | `development` |
| `DEBUG` | 调试模式 | `true` |
| `HOST` / `PORT` | 监听地址与端口 | `0.0.0.0` / `8000` |
| `API_V1_PREFIX` | API 前缀 | `/api/v1` |
| `SECRET_KEY` | JWT 签名密钥（生产需 ≥ 32 位） | 模板占位值 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access Token 有效期（分钟） | `1440` |
| `CORS_ORIGINS` | 允许跨域来源（逗号分隔） | `http://localhost:5173,...` |
| `ALLOW_DEMO_DATA` | 查不到数据时是否回退演示数据 | `false` |
| `PG_URL` | PostgreSQL 连接串（`postgresql://...`） | `postgresql://postgres:postgres@localhost:5432/harness_postgresql` |
| `POSTGRES_*` | PG 分项配置（`PG_URL` 为空时生效） | 见 `.env.example` |
| `AUTO_INIT_DB` | 启动时自动建表 | `false` |
| `TEST_DATABASE_URL` | 独立测试库；留空自动使用 `<主库名>_test` | 空 |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DATABASE` | Redis 连接 | `localhost` / `6379` / `0` |
| `TEST_REDIS_DATABASE` | 测试专用 Redis 库（禁止为 0） | `15` |
| `MILVUS_HOST` / `MILVUS_PORT` | Milvus 连接 | `localhost` / `19530` |
| `EMBEDDING_DIM` | 向量维度 | `1024` |
| `LLM_PROVIDER` | `mock` / `openai` / `ollama` / `auto` | `mock` |
| `LLM_NAME` / `LLM_KEY` / `LLM_URL` | OpenAI 兼容模型配置 | `deepseek-chat` / 空 / DeepSeek 地址 |
| `OLLAMA_MODEL` / `OLLAMA_BASE_URL` | 本地 Ollama 配置 | `qwen2.5:7b` / `http://localhost:11434` |
| `RAG_TOP_K` / `RAG_CANDIDATE_K` | 检索返回数 / 候选数 | `3` / `10` |
| `KNOWLEDGE_DIR` | 知识库数据目录 | `data/knowledge` |
| `MAX_CONCURRENT_TASKS` | 最大并发任务数 | `5` |
| `TASK_TIMEOUT_SECONDS` | 单任务超时 | `300` |
| `APPROVAL_TTL_SECONDS` | 审批有效期 | `3600` |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 初始化管理员 | `admin` / `admin123` |

### 生产环境强校验

当 `APP_ENV=production` 时，配置校验会强制要求：

- `DEBUG=false`
- `SECRET_KEY` 不是默认值且长度 ≥ 32
- `ADMIN_PASSWORD` 不是默认值
- `CORS_ORIGINS` 不含通配符 `*`
- `ALLOW_DEMO_DATA=false`

否则应用拒绝启动。

---

## 核心流程

### Agent 执行链路

```text
用户消息
  │
  ▼
1. Context 组装        系统提示词 + 记忆 + 最近历史 + 业务上下文
  │
  ▼
2. 意图识别            payment_refund / logistics / order / complaint_ticket / knowledge / general
  │
  ▼
3. 任务规划            技能匹配 + 规则/LLM 生成 Plan（步骤、依赖、子 Agent、工具）
  │
  ▼
4. 子 Agent 执行       Executor 按依赖调度，工具调用前做权限校验
  │                    ├─ 只读工具：直接执行
  │                    └─ 写工具：按策略触发审批
  ▼
5. 结果反思            Reflection 校验结果完整性、置信度、问题列表
  │                    └─ 需要补充时，仅重试失败且不含写工具的步骤（最多一次）
  ▼
6. 生成答复            LLM 可用时生成；mock/异常时按工具结果拼装专业客服回复
  │
  ▼
7. 转人工（可选）      显式「转人工」或 needs_human → 创建/更新工单
  │
  ▼
8. 记忆与状态落盘      短期/摘要/长期/画像记忆 + 任务状态 + 检查点 + 事件
  │
  ▼
SSE: thinking → plan → tool_call/tool_result → message → done
```

### SSE 事件

对话流式接口：`POST /api/v1/chat/stream`、`GET /api/v1/chat/stream`

```text
data: {"type":"thinking","data":{"stage":"start","message":"..."},"timestamp":"..."}
data: {"type":"plan","data":{"intent":"payment_refund","steps":[...]},...}
data: {"type":"tool_call","data":{"tool":"get_order","arguments":{...}},...}
data: {"type":"tool_result","data":{"tool":"get_order","success":true,"data":{...}},...}
data: {"type":"message","data":{"role":"assistant","content":"..."},...}
data: {"type":"done","data":{"answer":"...","intent":"...","tool_calls":[...]},...}
```

服务端每 15 秒发送 `: ping` 心跳，并设置 `X-Accel-Buffering: no` 以适配 Nginx。

### 内置工具（24 个）

| 领域 | 工具 |
|---|---|
| 客户 | `get_customer_info`、`update_customer_info`、`get_membership` |
| 订单 | `get_order`、`modify_order`、`cancel_order` |
| 物流 | `get_tracking_info`、`report_logistics_issue`、`analyze_logistics` |
| 退款 | `check_refund_eligibility`、`create_refund`、`query_refund`、`analyze_after_sales` |
| 投诉 | `analyze_complaint`、`generate_solution`、`create_complaint`、`get_complaint_tracking` |
| 工单 | `create_ticket`、`assign_ticket`、`update_ticket`、`close_ticket`、`escalate_ticket` |
| 知识 | `search_customer_policy`、`search_faq` |

每个工具通过 `@tool(...)` 注册，携带名称、描述、JSON Schema 参数、所需权限与风险等级。

### 内置技能（5 个）

`back/app/skills/builtin/*/SKILL.md`

- `order_investigation`：订单查询、改地址、取消
- `logistics_investigation`：物流轨迹、异常识别与上报
- `refund_processing`：退款资格、退款申请、进度跟踪
- `complaint_handling`：投诉分析、方案生成、工单升级
- `after_sales_analysis`：客户/订单/履约/售后多维综合分析

技能以 Markdown + YAML frontmatter 定义，支持关键词匹配与动态加载。

### RAG 检索链路

```text
文档上传/导入
  → 解析（txt / md / json / csv / docx）
  → 切分
  → BM25 索引 + 向量写入 Milvus
  → 查询：BM25 + 向量检索
  → RRF 融合
  → Reranker（可选，需配置模型路径）
  → ContextBuilder 组装上下文
```

- 默认 embedding 为**确定性 hash 向量**（1024 维，中英文友好），无需外部 embedding 服务
- Milvus 不可用时自动降级为进程内向量检索，并可从 `data/knowledge/documents.json` 重建索引
- 首次启动会写入内置政策/FAQ 文档，离线即可演示

### 记忆体系

| 类型 | 存储 | 用途 |
|---|---|---|
| 短期记忆 | Redis（窗口 6 条，1 小时过期） | 最近对话上下文 |
| 摘要记忆 | Redis | 会话摘要 |
| 长期记忆 | Redis / Milvus | 重要业务结果召回 |
| 客户画像 | Redis / 持久化 | 最近意图、偏好、画像更新 |

Redis 不可用时自动降级到进程内实现，不影响主流程。

### 权限与审批

5 个默认角色：

| 角色 | 说明 |
|---|---|
| `admin` | 系统管理员，全部权限 |
| `supervisor` | 客服主管，业务管理、工单分配、监控 |
| `agent` | 客服人员，处理咨询与售后业务 |
| `ticket_handler` | 工单处理人员 |
| `customer` | 客户，使用智能客服并查询自身数据 |

- 权限编码形如 `order:read`、`refund:create`、`ticket:assign`
- 后端按 `user_roles → role_permissions → permissions` 实时读取，角色调整立即生效
- 前端路由按角色补充 `meta.roles`，后端仍做最终数据范围校验
- 写操作可触发审批：`GET /api/v1/permissions/approvals`、`POST .../approve|reject`
- 客户数据隔离在查询层强制生效（如 `customer_id` 为硬性范围）

---

## 数据模型

PostgreSQL 共 **24 张规范表**（`EXPECTED_TABLE_COUNT = 24`）：

| 领域 | 表 |
|---|---|
| 身份与权限 | `users`、`roles`、`permissions`、`user_roles`、`role_permissions` |
| 客户 | `customers`、`customer_memberships` |
| 交易 | `orders`、`order_items`、`payments` |
| 物流 | `logistics` |
| 售后 | `refunds`、`complaints` |
| 工单 | `tickets`、`ticket_assignments`、`ticket_logs` |
| 会话 | `conversations`、`messages` |
| 知识库 | `knowledge_categories`、`knowledge_documents`、`knowledge_chunks` |
| Agent 运行 | `agent_runs`、`agent_events`、`tool_execution_logs` |

数据库初始化方式：

```bash
# 方式一：Alembic 基线迁移 + RBAC 种子（推荐）
alembic upgrade head
python scripts/init_db.py --seed

# 方式二：直接由 ORM 建表（会校验恰好 24 张表）
python create_tables.py
python scripts/init_db.py --seed

# 开发环境重建（危险，禁止生产使用）
python scripts/init_db.py --drop --yes
```

> 测试使用独立库 `<主库名>_test`，每次会话先重置 public schema 再执行迁移，不会触碰业务库。

---

## API 概览

所有业务接口统一前缀 `/api/v1`，响应结构为：

```json
{ "code": 0, "message": "success", "data": {} }
```

分页响应为 `{ "items": [], "total": 0, "page": 1, "page_size": 20 }`。

| 模块 | 前缀 | 主要内容 |
|---|---|---|
| 认证 | `/auth` | 注册、登录、刷新令牌、登出、当前用户 |
| 用户 | `/users` | 用户 CRUD、启用/禁用、重置密码 |
| 客户 | `/customers` | 客户列表/详情/更新/删除、历史、会员 |
| 订单 | `/orders` | 列表、详情、创建、更新、取消、确认收货、发货 |
| 物流 | `/logistics` | 列表、详情、按订单/运单查询、上报异常 |
| 退款 | `/refunds` | 列表、详情、创建、审批、处理 |
| 投诉 | `/complaints` | 列表、详情、创建、分析、方案、跟踪 |
| 工单 | `/tickets` | 列表、看板、详情、创建、分配、更新、升级、关闭 |
| 智能客服 | `/chat` | 会话管理、消息列表、补全、SSE 流式对话 |
| Agent 管理 | `/agents` | Agent CRUD、运行、状态、任务 |
| Harness | `/harness` | 总览、runtime/lifecycle/tools/permissions/memory/skills/events/state |
| 工具 | `/tools` | 工具列表、详情、执行 |
| 技能 | `/skills` | 列表、重载、匹配、详情 |
| 记忆 | `/memory` | 记忆列表、写入、召回、删除 |
| 知识库 | `/knowledge` | 文档列表/上传/文本导入/更新/删除、检索、统计 |
| 权限与审批 | `/permissions` | 角色、权限目录、审批列表、同意/拒绝 |
| 任务 | `/tasks` | 列表、创建、统计、详情、取消、事件 |
| 事件 | `/events` | 事件列表/详情、SSE 实时订阅 |
| 监控 | `/monitor` | 总览、任务、工具、事件、日志、指标、异常 |
| 健康检查 | `/health` | 综合健康、`/live`、`/ready` |

完整的参数、Schema 与响应示例见 Swagger：<http://127.0.0.1:8000/docs>。

### 认证方式

```http
Authorization: Bearer <access_token>
```

登录后返回 `access_token`、`refresh_token` 与用户信息（含角色/权限）。Access Token 默认 24 小时有效，Refresh Token 默认 7 天。

---

## 前端页面

前端共 **48 个页面**，按业务域分组：

| 分组 | 页面 |
|---|---|
| 认证 | 登录、注册 |
| 工作台 | 工作台 |
| 智能客服 | 客服对话、历史会话 |
| 客户 | 客户列表、客户详情、客户历史 |
| 订单 | 订单列表、订单详情 |
| 物流 | 物流列表、物流详情 |
| 退款 | 退款列表、退款详情、退款审批 |
| 投诉 | 投诉列表、投诉详情 |
| 工单 | 工单列表、工单看板、工单详情 |
| Agent | Agent 列表、详情、配置、任务 |
| Harness | 总览、Runtime、生命周期、工具、权限、记忆、技能、事件、状态 |
| 知识库 | 知识总览、文档管理、检索测试 |
| 权限 | 角色管理、权限配置、审批中心 |
| 监控 | 监控总览、任务监控、异常监控、事件追踪、执行日志、性能指标 |
| 用户 | 用户管理、个人中心 |
| 错误 | 403 |

### 前端约定

- 路由全部懒加载，`meta.title` / `meta.icon` 驱动侧边菜单与面包屑
- 路由守卫按 `meta.roles` 做页面级访问控制
- `src/api/request.js` 统一注入 Token、处理业务码与错误提示
- `src/composables/useSSE.js` 与 `eventParser.js` 负责流式事件解析
- 开发环境 `/api` 代理到 `http://127.0.0.1:8000`

---

## 测试与质量

```bash
cd back

# 全量测试（需要 PostgreSQL + Redis）
pytest

# 按层次运行
pytest tests/unit -q
pytest tests/api -q
pytest tests/integration -q
pytest tests/agent -q

# 代码规范
ruff check app tests

# QA 性能基线（使用测试库 + mock LLM）
python scripts/qa_benchmark.py
```

测试约定：

- 使用独立 PostgreSQL 测试库（默认 `<主库名>_test`，可用 `TEST_DATABASE_URL` 覆盖）
- 使用独立 Redis 15 号库，测试前会 `flushdb`，禁止与生产库相同
- 每次测试会话重置 public schema 并执行 `alembic upgrade head`
- 覆盖单元、API、集成、Agent 行为、权限、安全回归、幂等等场景

---

## 部署

### Docker Compose（本地/测试）

`back/docker/docker-compose.yml` 提供：

| 服务 | 说明 |
|---|---|
| `postgres` | PostgreSQL 16 |
| `redis` | Redis 7（AOF 持久化） |
| `etcd` + `minio` | Milvus 依赖 |
| `milvus` | Milvus 2.4 standalone |
| `backend` | 后端镜像，启动前执行 `alembic upgrade head` |

```bash
cd back/docker
docker compose up -d --build
```

后端容器暴露 `8000`，健康检查使用 `/health/live`。

> **注意**：`back/Dockerfile` 约定从 `requirements.txt` 安装依赖，但仓库当前未包含该文件。执行 Docker 构建前需要先生成 `back/requirements.txt`（依赖清单见「快速开始 → 后端」），否则镜像构建会失败。

### 前端生产部署

```bash
cd front
npm ci
npm run build
```

将 `front/dist` 交由 Nginx 等静态服务器托管，并把 `/api/v1` 反向代理到后端服务。SSE 需要关闭代理缓冲：

```nginx
location /api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_read_timeout 300s;
}
```

### 生产环境检查清单

- [ ] `APP_ENV=production`
- [ ] `DEBUG=false`
- [ ] 替换 `SECRET_KEY`（≥ 32 位随机值）
- [ ] 修改默认 `ADMIN_PASSWORD`
- [ ] `CORS_ORIGINS` 仅配置可信域名
- [ ] `ALLOW_DEMO_DATA=false`
- [ ] 使用 `alembic upgrade head` 管理数据库版本
- [ ] 配置真实 LLM（`LLM_PROVIDER=openai` 或 `ollama`）
- [ ] PostgreSQL / Redis / Milvus 使用独立凭据与持久化卷
- [ ] 配置日志收集与监控告警

---

## 安全与生产注意事项

- **JWT 认证**：Access / Refresh Token 分离，登出为客户端丢弃令牌的无状态实现
- **RBAC**：5 个角色、27 项权限编码，请求时实时读取角色与权限
- **数据隔离**：客户查询在 SQL 层强制 `customer_id` 范围，防止越权
- **审批机制**：写操作可按策略进入审批，支持同意/拒绝与审批回放
- **幂等控制**：对话写操作支持 `idempotency_key`，避免重复退款/建单
- **日志脱敏**：日志格式化器会对敏感字段做脱敏处理
- **请求追踪**：中间件为每个请求生成/透传 Trace ID
- **统一错误码**：`0` 成功，`4xxxx` / `5xxxx` 为 HTTP 状态码细分编码
- **生产强校验**：生产环境拒绝默认密钥、默认管理员密码、通配 CORS 与演示数据
- **依赖降级**：PostgreSQL / Redis / Milvus 不可用时关键路径尽量降级，但生产环境仍应保证依赖可用

---

## 已知说明

1. **默认 mock LLM**：`LLM_PROVIDER=mock` 时不调用外部模型，答复由工具结果与模板拼装，适合离线演示。接入真实模型请配置 `LLM_PROVIDER=openai|ollama` 及对应密钥。
2. **hash embedding 非语义模型**：当前 embedding 为确定性 hash 向量，保证离线可运行；生产建议替换 `EmbeddingService.embed_texts` 为真实向量模型。
3. **Milvus 可降级**：Milvus 不可用时自动使用进程内向量检索，重启后从 `documents.json` 重建索引。
4. **进程内单例**：Runtime、Harness 子系统、记忆管理器等为进程内单例；多副本部署时需引入分布式协调（当前适合单实例或按会话粘性部署）。
5. **缺少 `requirements.txt`**：Dockerfile 已约定该文件，但仓库未提供；使用 Docker 或 `pip install -r` 前需自行生成。
6. **运行时数据**：`back/data/`、`back/logs/` 为运行时目录，部分内容已被 Git 忽略。
7. **`.env` 不入库**：请以 `back/.env.example` 为模板创建本地 `.env`，不要提交真实密钥。

---

## 贡献与扩展

- 新增业务工具：在 `back/app/tools/<domain>/` 下用 `@tool(...)` 注册，并在 `app/tools/__init__.py` 导入
- 新增技能：在 `back/app/skills/builtin/<name>/SKILL.md` 编写 frontmatter 与流程说明
- 新增子 Agent：实现 `BaseSubAgent` 并在 `app/agents/subagents/__init__.py` 注册
- 新增 API：在 `app/api/v1/` 添加路由并在 `api_router` 中注册，同时补充 `schemas`、`services` 与测试
- 新增数据表：更新 ORM 模型、迁移脚本，并同步维护 `EXPECTED_TABLE_COUNT`
- 新增前端页面：在 `front/src/views/` 创建页面、在 `router/index.js` 注册路由，并在 `api/` 中添加接口封装
