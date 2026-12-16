"""Package.

核心流程：
1. 包初始化（tests.agent）
加载测试包
pytest 收集 tests/agent 下的测试模块前先导入本包，本文件仅声明包身份，不包含测试用例。

2. 测试发现（pytest collection）
定位 Agent 测试模块
pytest 依据包结构发现 test_*.py 文件，并加载其中引用到的 app.agents 等被测模块。

3. 用例执行入口（tests.agent.test_*）
承接 Agent 测试
各测试模块共享本包命名空间，执行时直接按 tests.agent 路径导入，验证 Agent 行为、接线与流程。"""
