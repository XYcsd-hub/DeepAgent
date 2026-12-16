"""Package.

核心流程：
1. 测试包标识（tests）
声明测试包
本文件将 tests 目录标记为 Python 包，便于 pytest 与导入工具发现测试模块。

2. 夹具统一入口（tests.conftest）
集中加载全局夹具
测试运行前由 pytest 自动加载同目录 conftest.py 中定义的环境准备与业务夹具。

3. 测试模块发现
执行用例收集
pytest 在 tests 包内收集 test_*.py 用例，并复用 conftest 提供的客户端与认证夹具。
"""
