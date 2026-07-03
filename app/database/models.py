"""
SQLAlchemy 数据模型定义
三张核心表：Account, TradeLot, ActionHistory
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Column, Integer, String, Numeric, DateTime, Enum as SAEnum,
)
from sqlalchemy.orm import relationship

from app.database.database import Base

import enum


# ---------------------------------------------------------------------------
# 枚举类型
# ---------------------------------------------------------------------------

class LotStatus(str, enum.Enum):
    OPEN = "OPEN"        # 持仓中
    CLOSED = "CLOSED"    # 已清仓


class ActionType(str, enum.Enum):
    BUY = "BUY"          # 买入
    SELL = "SELL"        # 卖出


# ---------------------------------------------------------------------------
# 账户表
# ---------------------------------------------------------------------------

class Account(Base):
    __tablename__ = "account"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cash_balance = Column(
        Numeric(18, 4), nullable=False, default=Decimal("0"),
        comment="当前可用现金余额",
    )

    def __repr__(self):
        return f"<Account(id={self.id}, cash_balance={self.cash_balance})>"


# ---------------------------------------------------------------------------
# 持仓批次表（核心账本）
# ---------------------------------------------------------------------------

class TradeLot(Base):
    __tablename__ = "trade_lot"

    id = Column(Integer, primary_key=True, autoincrement=True, comment="批次流水号")
    etf_code = Column(String(16), nullable=False, comment="基金代码")
    etf_name = Column(String(64), nullable=False, comment="基金名称")
    buy_price = Column(Numeric(18, 4), nullable=False, comment="买入单价")
    original_quantity = Column(Integer, nullable=False, comment="初始买入数量（股）")
    remaining_quantity = Column(Integer, nullable=False, comment="剩余未卖出数量")
    buy_date = Column(
        DateTime, nullable=False, default=datetime.now, comment="买入时间"
    )
    status = Column(
        SAEnum(LotStatus), nullable=False, default=LotStatus.OPEN,
        comment="状态：OPEN=持仓中 / CLOSED=已清仓",
    )

    def __repr__(self):
        return (
            f"<TradeLot(id={self.id}, code={self.etf_code}, "
            f"qty={self.remaining_quantity}, status={self.status})>"
        )

    @property
    def is_closed(self) -> bool:
        return self.status == LotStatus.CLOSED

    @property
    def is_open(self) -> bool:
        return self.status == LotStatus.OPEN


# ---------------------------------------------------------------------------
# 操作日志表（复盘用）
# ---------------------------------------------------------------------------

class ActionHistory(Base):
    __tablename__ = "action_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    action_type = Column(
        SAEnum(ActionType), nullable=False, comment="操作类型：BUY/SELL"
    )
    etf_code = Column(String(16), nullable=False, comment="基金代码")
    price = Column(Numeric(18, 4), nullable=False, comment="成交价格")
    quantity = Column(Integer, nullable=False, comment="成交数量")
    date = Column(
        DateTime, nullable=False, default=datetime.now, comment="操作时间"
    )
    reason = Column(String(512), nullable=True, comment="AI 建议理由")

    def __repr__(self):
        return (
            f"<ActionHistory(id={self.id}, type={self.action_type}, "
            f"code={self.etf_code}, qty={self.quantity})>"
        )
