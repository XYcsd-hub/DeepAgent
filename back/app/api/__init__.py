"""API 层：按版本组织 HTTP 接口路由与请求处理入口。

核心流程：
1. 路由分层（app.api）
按版本划分 API 包
API 层位于应用顶层，按版本号划分子包（当前为 v1），集中承载 HTTP 接口定义。

2. v1 路由聚合（api_router）
统一注册业务路由
由 v1/__init__.py 导入各业务模块 router 并挂载到全局 api_router，供 main.py 以 /api/v1 前缀引入。

3. 请求处理入口（router）
分发 HTTP 请求
各业务模块 router 定义具体路由，由 FastAPI 依赖注入完成鉴权、数据库会话与参数校验后调用服务层并返回统一响应。
"""
