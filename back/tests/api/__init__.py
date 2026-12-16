"""Package.

核心流程：
1. 包初始化（tests.api）
加载 API 测试包
pytest 收集 tests/api 下的测试模块前先导入本包，本文件仅声明包身份，不包含测试用例。

2. 测试发现（pytest collection）
组织 API 测试模块
pytest 依据 tests.api 包结构发现各接口测试文件，并加载 conftest 中的 client、认证头与种子数据夹具。

3. 用例执行入口（tests.api.test_*）
承接 API 测试
各接口测试模块共享本包命名空间，按 tests.api 路径导入执行，覆盖认证、业务、沙箱与安全等接口。"""
