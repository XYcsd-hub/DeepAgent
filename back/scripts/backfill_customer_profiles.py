"""为历史 customer 角色账号补建并绑定客户档案。

公开注册现在会自动创建客户档案；本脚本用于修复此前已注册但未绑定的账号。
幂等：已绑定档案的账号会被跳过。

用法：
    python scripts/backfill_customer_profiles.py --dry-run
    python scripts/backfill_customer_profiles.py

核心流程：
1. 参数解析（main / argparse）
解析命令行选项
读取 --dry-run 开关，决定只查询待补绑账号还是正式写入客户档案。

2. 执行补绑（run_backfill）
开启会话并调用服务
通过 session_scope 获取 PostgreSQL 会话，调用 CustomerService.backfill_account_profiles 查找未绑定档案的 customer 账号并补建绑定。

3. 幂等跳过（CustomerService.backfill_account_profiles）
避免重复创建
已存在绑定客户档案的账号会被跳过，只处理历史遗留的未绑定账号。

4. 结果输出（main）
打印补绑清单
无命中时输出提示并结束；有命中时逐条打印 user_id、username、email 及动作（待补绑/已补绑），dry-run 时提示去掉开关正式执行。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

from app.database.postgres.connection import session_scope  # noqa: E402
from app.services.customer_service import CustomerService  # noqa: E402


def run_backfill(*, dry_run: bool = False) -> list[dict[str, Any]]:
    """执行补绑并返回命中的账号列表；dry_run 时只查询不写库。"""
    with session_scope() as session:
        return CustomerService(session).backfill_account_profiles(dry_run=dry_run)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="为未绑定客户档案的 customer 角色账号补建档案"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="只列出待补绑账号，不写库"
    )
    args = parser.parse_args()

    results = run_backfill(dry_run=args.dry_run)
    if not results:
        print("[OK] 没有需要补绑的客户账号")
        return

    action = "待补绑" if args.dry_run else "已补绑"
    for item in results:
        print(
            f"[+] {action}: user_id={item['user_id']} "
            f"username={item['username']} email={item['email'] or '-'}"
        )
    print(f"[OK] 共 {len(results)} 个账号")
    if args.dry_run:
        print("    去掉 --dry-run 后正式执行")


if __name__ == "__main__":
    main()
