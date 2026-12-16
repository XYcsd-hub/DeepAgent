"""
core 包：全局基础能力。

序号	模块	核心作用
1	配置模块 config	管理数据库地址、JWT 密钥、Token 有效期、日志级别等配置
2	常量模块 constants	统一管理角色、状态、事件类型、生命周期等常量
3	错误码模块 error_codes	统一定义业务错误码
4	自定义异常模块 exceptions	定义项目统一的异常类型
5	异常处理模块 exception_handlers	捕获异常并转换成统一响应
6	日志模块 logging	统一日志格式、请求 ID 和敏感信息脱敏
7	中间件模块 middleware	处理请求追踪、耗时统计、访问日志和 CORS
8	RBAC 权限模块 rbac	定义角色、权限及默认权限分配
9	统一响应模块 response	统一成功、失败和分页响应格式
10	JWT 安全模块 security	密码散列、密码验证、JWT 生成与解析

工作流程：
1. 加载配置模块
读取 .env、JWT 密钥、数据库配置等

2. 初始化日志模块
配置日志输出、日志级别、请求 ID 过滤器

3. 注册中间件
CORS、请求追踪、访问日志、耗时统计

4. 注册全局异常处理器
注册 AppException、HTTPException 等处理器

5. 初始化业务基础数据
根据 RBAC 定义补齐角色、权限和关联数据

6. 应用启动完成
等待接收 HTTP 请求

核心流程：
1. 配置加载（Settings / get_settings）
读取运行配置
app.core.config 通过 pydantic-settings 读取环境变量与 back/.env，生成全局 settings 单例。

2. 日志初始化（setup_logging）
配置日志输出与脱敏
app.core.logging.setup_logging 设置控制台与滚动文件处理器，并挂载 RequestIdFilter 与 RedactingFormatter。

3. 中间件注册（register_middlewares）
请求追踪与跨域
app.core.middleware 注册 CORSMiddleware 与请求追踪中间件，为每个请求生成请求 ID、统计耗时并写入访问日志。

4. 异常转换（register_exception_handlers）
统一异常响应
app.core.exception_handler 注册业务异常、参数校验、HTTP 异常、数据库异常与兜底异常处理器，调用 app.core.response.fail 返回统一结构。

5. 权限与安全基础（rbac_catalog / security）
提供 RBAC 与认证能力
app.core.rbac_catalog 定义角色、权限及默认授权，app.core.security 提供密码散列与 JWT 签发解析。
"""
