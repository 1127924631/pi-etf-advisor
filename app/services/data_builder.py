"""
模块 A：数据预处理模块 (Data Builder)

职责：
1. 从数据库读取账户余额与持仓批次
2. 获取各 ETF 的实时市价
3. 按「亏损死扛」规则，将批次分为盈利（可卖出）与锁死（不可卖出）
4. 获取最近 24 小时财经快讯
5. 组装完整的资产快照，供 LLM Engine 使用
"""

import logging
from decimal import Decimal

from sqlalchemy.orm import Session

from app.database.models import Account, TradeLot, LotStatus
from app.schemas.schemas import LotSnapshot, PortfolioSnapshot
from app.services.market_data import get_batch_prices, get_financial_news
from app.config import settings

logger = logging.getLogger(__name__)


def get_or_create_account(db: Session) -> Account:
    """获取第一个账户，如果不存在则创建"""
    account = db.query(Account).first()
    if account is None:
        account = Account(cash_balance=Decimal("100000"))
        db.add(account)
        db.commit()
        db.refresh(account)
        logger.info("已创建默认账户，初始资金 100,000 元")
    return account


def build_portfolio_snapshot(db: Session) -> PortfolioSnapshot:
    """
    构建当前资产全景快照。
    包含：现金余额 + 盈利/亏损批次分离 + 各 ETF 市价。
    """
    account = get_or_create_account(db)

    # 获取所有未清仓批次
    open_lots = (
        db.query(TradeLot)
        .filter(TradeLot.status == LotStatus.OPEN)
        .filter(TradeLot.remaining_quantity > 0)
        .all()
    )

    if not open_lots:
        return PortfolioSnapshot(
            cash_balance=account.cash_balance,
            profitable_lots=[],
            locked_lots=[],
            total_market_value=Decimal("0"),
        )

    # 批量获取实时价格
    codes = list({lot.etf_code for lot in open_lots})
    prices = get_batch_prices(codes)

    profitable: list[LotSnapshot] = []
    locked: list[LotSnapshot] = []
    total_mv = Decimal("0")

    for lot in open_lots:
        current_price = prices.get(lot.etf_code)
        current_price_dec = (
            Decimal(str(current_price)) if current_price else None
        )

        # 计算盈亏比例
        if current_price_dec and current_price_dec > 0:
            profit_rate = float(
                (current_price_dec - lot.buy_price) / lot.buy_price * 100
            )
        else:
            profit_rate = None

        # 规则 3：亏损死扛 — 市价 < 买入价 → 锁死
        is_locked = (
            current_price_dec is None
            or current_price_dec < lot.buy_price
        )

        snapshot = LotSnapshot(
            lot_id=lot.id,
            etf_code=lot.etf_code,
            etf_name=lot.etf_name,
            buy_price=lot.buy_price,
            remaining_quantity=lot.remaining_quantity,
            current_price=current_price_dec,
            profit_rate=round(profit_rate, 2) if profit_rate is not None else None,
            is_locked=is_locked,
        )

        if is_locked:
            locked.append(snapshot)
        else:
            profitable.append(snapshot)

        # 累计市值
        if current_price_dec:
            total_mv += current_price_dec * lot.remaining_quantity

    return PortfolioSnapshot(
        cash_balance=account.cash_balance,
        profitable_lots=profitable,
        locked_lots=locked,
        total_market_value=total_mv,
    )


def build_news_summary() -> str:
    """获取并格式化最近快讯，返回纯文本摘要（给 LLM 阅读）"""
    news_list = get_financial_news(limit=settings.NEWS_MAX_COUNT)
    if not news_list:
        return "（暂无最新资讯）"

    lines = []
    for i, item in enumerate(news_list, 1):
        title = item.get("title", "")
        content = item.get("content", "")
        source = item.get("source", "")
        text = f"{i}. [{source}] {title}"
        if content and content != title:
            # 截断过长的内容，保留前 150 字
            snippet = content[:150]
            if len(content) > 150:
                snippet += "..."
            text += f"\n   {snippet}"
        lines.append(text)

    return "\n".join(lines)
