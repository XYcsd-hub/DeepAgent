"""Package。

核心流程：
1. 包导入（tests.integration）
标识集成测试包
pytest 收集 tests/integration 目录下的测试模块时，会先导入该包作为父命名空间。

2. 模块初始化（__init__.py）
保持包结构轻量
该文件仅包含模块文档字符串，不注册任何插件、夹具或初始化逻辑。

3. 测试发现（pytest.collect）
支持递归收集用例
pytest 依托该包识别 tests/integration 下的全部测试文件并执行数据库、Redis、工具等相关集成测试。
"""
