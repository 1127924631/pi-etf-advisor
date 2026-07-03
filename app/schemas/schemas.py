"""
Pydantic 请求/响应模型
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 账户
# ---------------------------------------------------------------------------

class AccountOut(BaseModel):
    id: int
    cash_balance: Decimal

    model_config = {"from_attributes": True}


class AccountUpdate(BaseModel):
    cash_balance: Decimal = Field(..., gt=0, description="新的现金余额")


# ---------------------------------------------------------------------------
# 交易批次
# ---------------------------------------------------------------------------

class TradeLotOut(BaseModel):
    id: int
    etf_code: str
    etf_name: str
    buy_price: Decimal
    original_quantity: int
    remaining_quantity: int
    buy_date: datetime
    status: str

    model_config = {"from_attributes": True}


class TradeLotCreate(BaseModel):
    etf_code: str = Field(..., min_length=1, max_length=16, examples=["510300"])
    etf_name: str = Field(..., min_length=1, max_length=64, examples=["沪深300ETF"])
    buy_price: float = Field(..., gt=0, examples=[3.850])
    quantity: int = Field(..., gt=0, description="买入数量（股）", examples=[1000])
    buy_date: Optional[datetime] = None


class TradeLotSell(BaseModel):
    lot_id: int = Field(..., gt=0, examples=[1])
    sell_quantity: int = Field(..., gt=0, description="卖出数量", examples=[500])
    sell_price: float = Field(..., gt=0, examples=[4.100])
    reason: Optional[str] = Field(None, description="卖出理由")


# ---------------------------------------------------------------------------
# 入账
# ---------------------------------------------------------------------------

class BookTradeIn(BaseModel):
    """用户在券商手动操作后，在系统中入账"""
    action_type: str = Field(..., pattern="^(BUY|SELL)$", examples=["BUY"])
    etf_code: str = Field(..., examples=["510300"])
    etf_name: Optional[str] = None
    price: float = Field(..., gt=0, examples=[3.850])
    quantity: int = Field(..., gt=0, examples=[1000])
    reason: Optional[str] = None


# ---------------------------------------------------------------------------
# 资产快照（Data Builder 输出）
# ---------------------------------------------------------------------------

class LotSnapshot(BaseModel):
    """单个批次的快照"""
    lot_id: int
    etf_code: str
    etf_name: str
    buy_price: Decimal
    remaining_quantity: int
    current_price: Optional[Decimal] = None
    profit_rate: Optional[float] = None       # 例如 5.2 表示 +5.2%
    is_locked: bool = True                     # 亏损锁死


class PortfolioSnapshot(BaseModel):
    """完整资产快照"""
    cash_balance: Decimal
    profitable_lots: list[LotSnapshot]   # 可卖出
    locked_lots: list[LotSnapshot]       # 被套
    total_market_value: Decimal


# ---------------------------------------------------------------------------
# AI 建议
# ---------------------------------------------------------------------------

class HoldingAnalysis(BaseModel):
    """单只持仓的资讯分析"""
    code: str
    name: str
    sector: str = ""                     # 所属板块/主题
    news_relevance: str = "无"           # 高/中/低/无
    sentiment: str = "中性"              # 利好/利空/中性
    analysis: str = ""                   # 具体分析文本


class BuyAdvice(BaseModel):
    code: str
    reason: str
    allocate_cash_ratio: float = Field(..., ge=0, le=1)


class SellAdvice(BaseModel):
    lot_id: int
    code: str
    reason: str
    sell_qty_ratio: float = Field(..., ge=0, le=1)


class AIAdviceOut(BaseModel):
    holding_analysis: list[HoldingAnalysis] = []
    buy_advices: list[BuyAdvice] = []
    sell_advices: list[SellAdvice] = []
    summary: str


# ---------------------------------------------------------------------------
# 操作日志
# ---------------------------------------------------------------------------

class ActionHistoryOut(BaseModel):
    id: int
    action_type: str
    etf_code: str
    price: Decimal
    quantity: int
    date: datetime
    reason: Optional[str]

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# 通用响应
# ---------------------------------------------------------------------------

class MessageResponse(BaseModel):
    message: str
