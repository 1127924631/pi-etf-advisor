"""
重置数据库 —— 删除所有历史数据，恢复初始状态。
运行后重启应用即可自动创建新库（含 100,000 初始资金）。
"""
import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
_DB_PATH = _PROJECT_ROOT / "pi_etf_advisor.db"

if __name__ == "__main__":
    if not _DB_PATH.exists():
        print(f"数据库文件不存在: {_DB_PATH}")
        print("无需清理，重启应用后将自动创建新库。")
        sys.exit(0)

    # 确认
    print(f"即将删除: {_DB_PATH}")
    print("此操作将清除所有账户余额、持仓批次、操作日志。")
    confirm = input("确认删除？[y/N] ").strip().lower()
    if confirm not in ("y", "yes"):
        print("已取消。")
        sys.exit(0)

    _DB_PATH.unlink()
    print("数据库已删除。重启应用后将自动创建新库（初始资金 100,000 元）。")
