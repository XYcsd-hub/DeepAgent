# 智能客服与工单处理系统（Harness Deep Agent）

基于 **FastAPI + Deep Agent + Agent Harness**
构建的一站式智能客服与工单处理平台。系统将大模型 Agent
能力与客户、订单、物流、退款、投诉、工单等客服业务结合，提供智能对话、业务处理和运营管理能力。

-   **后端**：FastAPI、SQLAlchemy、PostgreSQL、Redis、Milvus
-   **Agent**：Supervisor、Planner、Executor、SubAgent、Reflection
    多智能体协作
-   **Harness**：Runtime、Lifecycle、Tool、Permission、Memory、Skill、Event、State、Sandbox
    九大运行时子系统
-   **前端**：Vue 3、Vite、Pinia、Vue Router、Element Plus
-   **RAG**：BM25、向量检索、RRF 融合、可选 Reranker

> 默认使用 Mock LLM 和离线 Hash
> Embedding，不配置外部模型密钥也可以演示主要对话、工具调用、RAG
> 检索与工单流程。Hash Embedding
> 用于离线运行，不等同于真实语义向量模型。

------------------------------------------------------------------------

## 目录

-   [项目功能](#项目功能)
-   [技术架构](#技术架构)
-   [Agent Harness 设计](#agent-harness-设计)
-   [Deep Agent 工作流程](#deep-agent-工作流程)
-   [RAG 知识检索](#rag-知识检索)
-   [项目结构](#项目结构)
-   [快速开始](#快速开始)
-   [配置说明](#配置说明)
-   [测试](#测试)
-   [Docker 部署](#docker-部署)
-   [项目亮点](#项目亮点)
-   [已知限制](#已知限制)

------------------------------------------------------------------------

## 项目功能

### 智能客服

-   多轮对话、会话列表与历史消息持久化；请求未带 `conversation_id` 时自动创建会话
-   意图识别、任务规划、子 Agent 执行和结果反思
-   SSE 流式输出思考状态、执行计划、工具调用、工具结果和最终答复
-   支持用户主动转人工；需要人工处理时创建或更新工单
-   写操作支持幂等键，降低重复退款、重复建单等风险

### 客服业务闭环

  业务模块   核心能力
  ---------- ------------------------------------------------
  客户管理   客户资料、会员等级、积分与消费画像
  订单管理   订单查询、修改收货信息、取消订单
  物流管理   物流轨迹查询、异常识别与上报
  退款管理   退款资格判断、申请、进度查询与审批
  投诉管理   投诉分析、处理方案生成与跟踪
  工单管理   创建、分配、转派、更新、升级、关闭与 SLA 看板
  知识库     文档上传/导入、分类、混合检索与检索测试
  运营监控   任务、工具调用、事件、异常、执行日志与性能指标

### 管理与运营

系统还提供用户认证、RBAC 角色权限、写操作审批、Agent 管理、Harness
子系统管理、任务追踪和事件订阅等能力。

------------------------------------------------------------------------

## 技术架构

### 技术栈

  层次             技术
  ---------------- -----------------------------------------------------
  后端 Web         FastAPI、Uvicorn、Starlette
  数据访问         SQLAlchemy 2.x、Alembic、psycopg 3
  主数据库         PostgreSQL 16
  缓存与任务协调   Redis 7
  向量数据库       Milvus 2.4（不可用时可降级为进程内检索）
  Agent 模型接入   OpenAI 兼容接口、Ollama、Mock
  RAG              BM25、向量检索、RRF、可选 Reranker
  前端             Vue 3、Vite、Pinia、Vue Router、Element Plus、Axios
  测试与质量       pytest、pytest-asyncio、ruff

### 系统架构图

``` text
┌─────────────────────────────────────────────────────────────┐
│                       Vue 3 前端                             │
│ 智能客服 / 客户 / 订单 / 物流 / 退款 / 投诉 / 工单 / 知识库   │
│ Agent 管理 / Harness 管理 / 权限审批 / 系统监控               │
└──────────────────────────────┬──────────────────────────────┘
                               │ HTTP + SSE
┌──────────────────────────────▼──────────────────────────────┐
│                        FastAPI                               │
│       API Router / Service / Repository / JWT / RBAC          │
│                                                              │
│  ┌──────────────────── Agent Harness ────────────────────┐   │
│  │ Runtime · Lifecycle · Tool · Permission                │   │
│  │ Memory · Skill · Event · State                          │   │
│  └──────────────────────────┬─────────────────────────────┘   │
│                             │                                │
│  ┌──────────────────────────▼─────────────────────────────┐   │
│  │                    Deep Agent                           │   │
│  │ Supervisor → Planner → Executor → SubAgents             │   │
│  │                       ↑                                 │   │
│  │                  Reflection                              │   │
│  └──────────────────────────┬─────────────────────────────┘   │
│                             │                                │
│                     LLM Provider + RAG                       │
└───────────────┬──────────────────┬──────────────────────────┘
                │                  │
           PostgreSQL            Redis             Milvus
           业务数据             缓存/记忆          知识向量
```

------------------------------------------------------------------------

## Agent Harness 设计

Agent Harness 为 Agent
提供统一的运行时支撑，将运行控制、工具执行、权限、记忆、技能、事件、状态和沙箱管理拆分为九个子系统。

  ------------------------------------------------------------------------------------
  子系统                              主要职责
  ----------------------------------- ------------------------------------------------
  **Runtime**                         Agent 运行封装、并发调度、超时控制与运行快照

  **Lifecycle**                       管理任务生命周期状态与生命周期钩子

  **Tool Manager**                    工具注册、加载、权限过滤、执行与结果封装；内置
                                      24 个业务工具

  **Permission Manager**              角色权限、访问策略、写操作审批与审批回放

  **Memory Manager**                  短期记忆、摘要记忆、长期记忆和客户画像管理

  **Skill Manager**                   基于 Markdown 的技能定义、匹配与执行；内置 5
                                      个技能

  **Event Manager**                   事件总线、事件持久化与 SSE 实时订阅

  **State Manager**                   任务状态管理、阶段推进、检查点保存与恢复

  **Sandbox**                         一次性 Docker 容器中隔离执行 Python 代码；禁网、
                                      只读根文件系统、非 root，限制 CPU/内存/进程/超时
  ------------------------------------------------------------------------------------

这些子系统共同为 Agent 提供可管理、可追踪和可扩展的执行环境。

------------------------------------------------------------------------

## Deep Agent 工作流程

系统采用多智能体分工协作，将用户请求拆解为可执行任务，再由专业子 Agent
和工具完成业务操作。

``` text
用户消息
   │
   ▼
Context 组装
系统提示词 + 记忆 + 最近历史 + 业务上下文
   │
   ▼
Supervisor：意图识别与流程编排
   │
   ▼
Planner：生成结构化执行计划
   │
   ▼
Executor：按依赖调度子 Agent 与工具
   │
   ├── 只读工具：权限校验后执行
   └── 写操作工具：按策略触发审批
   │
   ▼
Reflection：检查结果完整性与置信度
   │
   ├── 需要补充：有限重试只读步骤
   └── 结果可用：进入答复阶段
   │
   ▼
生成答复 / 必要时转人工并创建工单
   │
   ▼
保存记忆、任务状态、检查点与事件
```

### Agent 角色

-   **Supervisor**：意图识别、上下文组装、流程编排、最终答复与转人工判断。
-   **Planner**：结合技能和业务规则生成结构化执行计划。
-   **Executor**：根据步骤依赖调度子 Agent 和工具，并记录执行过程。
-   **SubAgents**：账号、知识、物流、订单、支付、工单等专业子 Agent。
-   **Reflection**：校验执行结果、评估置信度、识别问题并进行有界重试。

### 实时事件

聊天接口通过 SSE 推送执行事件，主要包括：

`thinking` → `plan` → `tool_call` → `tool_result` → `message` → `done`

对话流式接口：`POST /api/v1/chat/stream`。

------------------------------------------------------------------------

## RAG 知识检索

知识库采用关键词检索与向量检索相结合的混合检索方案。

``` text
文档上传 / 导入
      ↓
文档解析与切分
      ↓
BM25 索引 + 向量写入 Milvus
      ↓
BM25 检索 + 向量检索
      ↓
RRF 融合排序
      ↓
Reranker（可选）
      ↓
ContextBuilder 组装上下文
      ↓
提供给 Agent 使用
```

-   支持 txt、md、json、csv、docx 文档解析。
-   默认使用确定性 Hash Embedding（1024 维），便于离线演示。
-   Milvus 不可用时可降级为进程内向量检索，并从
    `data/knowledge/documents.json` 重建索引。
-   首次启动会写入内置政策与 FAQ 文档。

------------------------------------------------------------------------

## 代码执行沙箱

沙箱子系统在一次性 Docker 容器中执行 Python 代码，提供两种安全档位：

| 档位 | 工具 | 能力 | 镜像 |
|------|------|------|------|
| 安全模式 | `python_execute` | 单段 Python、无文件、无网络 | `SANDBOX_IMAGE` |
| 工作区模式 | `python_workspace_exec`、`sandbox_file_write/read/list` | 会话工作区读写、pandas/matplotlib、产物下载 | `SANDBOX_WORKSPACE_IMAGE` |

共同隔离策略：容器按需创建、结束即销毁；默认禁网、根文件系统只读、非 root
（uid 65534）、丢弃全部 capabilities、`no-new-privileges`、独立 tmpfs，
并限制 CPU、内存、PID 数与执行时长。代码以 `python -I` 运行。

### 工作区模式（P1）

- 工作区按会话隔离：`data/sandboxes/{session_id}/`，读写挂载到容器
  `/workspace`；执行完文件保留在宿主机。
- 路径强制禁锢在工作区内，拒绝绝对路径、`..` 与符号链接逃逸。
- 配额：默认单工作区 100MB、单文件 20MB、文件数 1000；执行期间有配额
  看门狗，超限立即终止容器（`WORKSPACE_QUOTA_EXCEEDED`）。
- TTL 默认 7 天，访问刷新；`/sandbox/status` 会触发过期清理。
- **不挂载真实项目源码、`.env`、数据库目录**；仍默认禁网、无 Shell、无 pip。
- 执行工具标记为 `critical`：`admin` 直接执行，其它 staff 角色需人工审批；
  `customer` 无权限。

镜像需本地预置，**不会自动拉取**：

``` bash
# 安全模式（通常已在本地）
docker pull python:3.12.16-bookworm
# 工作区模式：预装 pandas/numpy/matplotlib/openpyxl
docker build -t harness-sandbox:p1 back/docker/sandbox
```

管理接口（`StaffUser`）：

  方法   路径                                             说明
  ------ ------------------------------------------------ ------------------------------------
  GET    `/api/v1/sandbox/status`                        运行状态、镜像与工作区配置
  GET    `/api/v1/sandbox/config`                        只读配置
  GET    `/api/v1/sandbox/executions`                    工作区执行记录
  GET    `/api/v1/sandbox/workspaces/{session_id}`       工作区概览
  GET    `/api/v1/sandbox/workspaces/{sid}/files`        文件列表
  POST   `/api/v1/sandbox/workspaces/{sid}/files`        上传文件（multipart）
  GET    `/api/v1/sandbox/workspaces/{sid}/files/download` 下载产物
  DELETE `/api/v1/sandbox/workspaces/{sid}/files`        删除文件
  DELETE `/api/v1/sandbox/workspaces/{sid}`              删除工作区

执行入口复用 `POST /api/v1/tools/{tool}/execute`，统一经过权限校验与高风险审批。

> 后端若运行在容器内，需挂载 `/var/run/docker.sock` 才能创建沙箱容器；
> 这是高敏感权限，生产环境建议改用独立执行服务或受限 socket 代理。

------------------------------------------------------------------------

## 项目结构

``` text
Harness Deep Agent_code/
├── back/
│   ├── app/
│   │   ├── api/v1/             # REST API 路由
│   │   ├── agents/             # Supervisor、Planner、Executor、SubAgents、Reflection
│   │   ├── harness/            # Harness 九大子系统（含 Sandbox）
│   │   ├── core/               # 配置、安全、日志、异常与 RBAC
│   │   ├── database/           # PostgreSQL、Redis、Milvus
│   │   ├── llm/                # Mock、OpenAI、Ollama 等模型接入
│   │   ├── rag/                # 文档处理、检索、融合、重排与上下文
│   │   ├── monitor/            # 任务、工具、事件与指标监控
│   │   ├── schemas/            # Pydantic 模型
│   │   ├── services/           # 业务服务
│   │   ├── skills/builtin/     # 内置技能
│   │   └── tools/              # 业务工具
│   ├── migrations/             # Alembic 迁移
│   ├── scripts/                # 初始化与 QA 脚本
│   ├── tests/                  # 单元、API、集成与 Agent 测试
│   ├── data/                   # 知识文档等运行数据
│   ├── docker/                 # Docker Compose
│   ├── Dockerfile
│   └── .env.example
├── front/
│   ├── src/
│   │   ├── api/                # 接口封装
│   │   ├── components/         # 业务组件
│   │   ├── composables/        # useChat、useSSE 等组合式逻辑
│   │   ├── layouts/            # 页面布局
│   │   ├── router/             # 路由与权限守卫
│   │   ├── stores/             # Pinia 状态
│   │   ├── utils/              # 请求、鉴权与事件处理
│   │   └── views/              # 页面
│   └── package.json
└── README.md
```

------------------------------------------------------------------------

## 快速开始

### 运行环境

-   Python **3.12**
-   Node.js **\>= 20.19.0**
-   PostgreSQL、Redis（完整业务功能所需）
-   Milvus（可选；不可用时 RAG 可使用进程内向量检索）

### 1. 启动基础设施

推荐使用 Docker 启动依赖服务：

``` bash
cd back/docker
docker compose up -d postgres redis etcd minio milvus
```

主要端口：

  服务         端口
  ------------ ------------------------
  PostgreSQL   5432
  Redis        6379
  Milvus       19530（监控端口 9091）
  etcd         2379（内部）
  MinIO        9000（控制台 9001）

只启动 PostgreSQL 和 Redis 也可以运行核心业务；Milvus 不可用时 RAG
会降级为进程内检索。

### 2. 配置并启动后端

``` bash
cd back

# 创建并激活虚拟环境（Windows）
python -m venv .venv
.venv\Scripts\activate

# 安装项目依赖
# 请根据项目依赖清单安装

# 创建本地配置文件
copy .env.example .env

# 初始化数据库与 RBAC 数据
alembic upgrade head
python scripts/init_db.py --seed

# 启动后端
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

后端地址：

-   服务入口：<http://127.0.0.1:8000/>
-   Swagger：<http://127.0.0.1:8000/docs>
-   ReDoc：<http://127.0.0.1:8000/redoc>

### 3. 启动前端

``` bash
cd front
npm install
npm run dev
```

访问：<http://127.0.0.1:5173>

开发环境下，Vite 将 `/api` 请求代理到 `http://127.0.0.1:8000`。

生产构建：

``` bash
npm run build
npm run preview
```

### 4. 默认演示账号

默认管理员配置来自 `back/.env.example`：

``` text
用户名：admin
密码：admin123
```

首次运行后请根据实际配置确认账号信息；生产环境必须修改默认密码。

------------------------------------------------------------------------

## 配置说明

配置由 `back/app/core/config.py` 读取，来源为环境变量和
`back/.env`。`.env` 已被 Git 忽略，请勿提交真实密钥。

常用配置：

  配置项                              作用
  ----------------------------------- ------------------------------------------------
  `APP_ENV`、`DEBUG`                  运行环境与调试模式
  `HOST`、`PORT`                      后端监听地址与端口
  `SECRET_KEY`                        JWT 签名密钥
  `CORS_ORIGINS`                      允许跨域访问的来源
  `PG_URL`                            PostgreSQL 连接串
  `REDIS_HOST`、`REDIS_PORT`          Redis 连接配置
  `MILVUS_HOST`、`MILVUS_PORT`        Milvus 连接配置
  `LLM_PROVIDER`                      模型提供方：`mock`、`openai`、`ollama`、`auto`
  `LLM_NAME`、`LLM_KEY`、`LLM_URL`    OpenAI 兼容模型配置
  `OLLAMA_MODEL`、`OLLAMA_BASE_URL`   Ollama 模型配置
  `RAG_TOP_K`、`RAG_CANDIDATE_K`      RAG 检索数量配置
  `KNOWLEDGE_DIR`                     知识库数据目录
  `SANDBOX_ENABLED`                   沙箱总开关
  `SANDBOX_IMAGE`                     沙箱镜像（需本地已存在）
  `SANDBOX_TIMEOUT_SECONDS`           默认执行超时
  `SANDBOX_MAX_TIMEOUT_SECONDS`       调用方可指定的超时上限
  `SANDBOX_MEMORY_MB`、`SANDBOX_CPUS` 内存与 CPU 限制
  `SANDBOX_MAX_CONCURRENCY`           并发容器上限
  `SANDBOX_NETWORK_ENABLED`           是否允许沙箱联网（默认关闭）
  `SANDBOX_WORKSPACE_IMAGE`           工作区镜像（默认 `harness-sandbox:p1`）
  `SANDBOX_WORKSPACE_DIR`             工作区根目录
  `SANDBOX_WORKSPACE_TTL_DAYS`        工作区过期天数
  `SANDBOX_WORKSPACE_MAX_BYTES`       单工作区容量上限
  `SANDBOX_WORKSPACE_MAX_FILE_BYTES`  单文件上限
  `SANDBOX_WORKSPACE_MAX_FILES`       单工作区文件数上限

完整配置项及默认值请查看 `back/.env.example`。

------------------------------------------------------------------------

## 测试

在后端目录执行：

``` bash
cd back

# 全量测试
pytest

# 分层测试
pytest tests/unit -q
pytest tests/api -q
pytest tests/integration -q
pytest tests/agent -q

# 代码规范检查
ruff check app tests

# QA 性能基线
python scripts/qa_benchmark.py
```

测试需要使用独立的 PostgreSQL 测试库和 Redis
测试库。请勿将测试配置指向生产数据库或生产 Redis。

------------------------------------------------------------------------

## Docker 部署

项目提供 `back/docker/docker-compose.yml`，包含
PostgreSQL、Redis、etcd、MinIO、Milvus 和后端服务。

``` bash
cd back/docker
docker compose up -d --build
```

后端容器使用 `8000` 端口，健康检查路径为 `/health/live`。

前端生产构建：

``` bash
cd front
npm ci
npm run build
```

将 `front/dist` 部署到 Nginx 等静态服务器，并将 `/api/v1`
反向代理到后端。使用 SSE 时需要关闭代理缓冲。

> **构建提示：** 当前项目 Dockerfile 约定从 `requirements.txt`
> 安装依赖，但原项目仓库未包含该文件。执行 Docker 构建前，需要先补充
> `back/requirements.txt`。

------------------------------------------------------------------------

## 项目亮点

1.  **Harness 模块化设计**：将
    Runtime、Lifecycle、Tool、Permission、Memory、Skill、Event、State
    拆分为独立子系统，为 Agent 提供统一运行支撑。
2.  **多智能体任务协作**：通过 Supervisor、Planner、Executor、SubAgent
    和 Reflection 实现任务理解、规划、执行与校验。
3.  **工具权限与审批机制**：区分只读和写操作，支持角色权限过滤及高风险操作审批。
4.  **多层记忆管理**：管理短期对话、会话摘要、长期信息和客户画像。
5.  **混合 RAG 检索**：结合 BM25、向量检索、RRF
    融合与可选重排，提高知识召回与排序能力。
6.  **可观测执行过程**：通过事件总线、SSE、任务状态和执行日志追踪 Agent
    运行过程。
7.  **客服业务闭环**：将客户、订单、物流、退款、投诉、工单和知识库能力接入
    Agent 工具体系。

------------------------------------------------------------------------

## 已知限制与注意事项

-   **默认 Mock LLM**：`LLM_PROVIDER=mock`
    不调用外部大模型，答复由工具结果和模板拼装。接入真实模型需配置
    `openai` 或 `ollama`。
-   **Hash Embedding**：默认 Embedding 是确定性 Hash
    向量，不具备真实语义模型的表达能力；实际应用建议替换为真实 Embedding
    模型。
-   **Milvus 降级**：Milvus
    不可用时使用进程内向量检索，进程重启后可从知识文档重建索引。
-   **单进程状态**：Runtime、Harness
    子系统和部分记忆管理器使用进程内单例；多副本部署需要进一步引入分布式协调。
-   **沙箱依赖 Docker**：Docker 不可用或镜像未预置时沙箱工具返回
    `SANDBOX_UNAVAILABLE` / `IMAGE_MISSING`；容器化后端需额外挂载
    `/var/run/docker.sock`。
-   **工作区沙箱 P1 边界**：支持文件读写、pandas/matplotlib 与产物下载，
    但**不支持 Shell、联网、pip 安装和项目源码挂载**；这些属于后续 P2/P3。
-   **Docker 依赖清单**：当前 Dockerfile 需要
    `requirements.txt`，构建前请确认该文件已准备好。
-   **生产安全**：生产环境应关闭 DEBUG、替换 JWT
    密钥和默认管理员密码、限制 CORS 来源，并使用独立凭据与持久化存储。
-   **环境配置**：不要将 `.env`、真实密钥、访问令牌或生产数据提交到 Git
    仓库。

------------------------------------------------------------------------

## 贡献与扩展

-   **新增工具**：在 `back/app/tools/`
    对应业务目录注册工具，并在工具初始化模块中完成导入。
-   **新增技能**：在 `back/app/skills/builtin/` 下编写 `SKILL.md`。
-   **新增子 Agent**：实现 `BaseSubAgent` 并注册到子 Agent 模块。
-   **新增 API**：添加路由，并配套更新 Schema、Service 与测试。
-   **新增数据表**：更新 ORM 模型和 Alembic 迁移。
-   **新增前端页面**：在 `front/src/views/` 创建页面，并配置路由和 API
    封装。

欢迎基于本项目进行学习、扩展与改进。
