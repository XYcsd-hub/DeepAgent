"""初始化与维护脚本包。

核心流程：
1. 脚本包加载（scripts）
注册命名空间
导入 scripts 包时加载本文件，将 scripts 目录作为可导入的包命名空间。

2. 脚本按需执行
独立命令行入口
各脚本通过 python scripts/<name>.py 直接运行，自身负责路径注入与环境变量加载。

3. 共享初始化能力（scripts.init_db）
提供建表与种子函数
scripts.init_db 暴露的 init_schema、seed_rbac 等函数可供测试夹具与其他脚本复用。
"""
