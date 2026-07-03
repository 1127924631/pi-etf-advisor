"""
AI 建议 API 路由
"""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.schemas.schemas import AIAdviceOut, PortfolioSnapshot
from app.services.data_builder import build_portfolio_snapshot, build_news_summary
from app.services.llm_engine import get_ai_advice

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai", tags=["AI 建议"])


@router.get("/portfolio", response_model=PortfolioSnapshot)
def get_portfolio(db: Session = Depends(get_db)):
    """获取当前资产全景快照（盈利/亏损分离 + 市价）"""
    return build_portfolio_snapshot(db)


@router.get("/advice", response_model=AIAdviceOut)
def get_advice(db: Session = Depends(get_db)):
    """
    触发 AI 分析流程：
    1. 构建资产快照（Data Builder）
    2. 获取财经快讯
    3. 调用 DeepSeek 获取操作建议
    """
    logger.info("开始 AI 分析流程...")

    # Step 1: 资产快照
    snapshot = build_portfolio_snapshot(db)
    logger.info(
        f"资产快照: 现金={snapshot.cash_balance}, "
        f"盈利批次={len(snapshot.profitable_lots)}, "
        f"锁死批次={len(snapshot.locked_lots)}"
    )

    # Step 2: 资讯
    news = build_news_summary()
    logger.info(f"获取资讯: {len(news)} 字符")

    # Step 3: AI 决策
    advice = get_ai_advice(snapshot, news)
    logger.info(f"AI 建议: {advice.summary[:100]}")

    return advice
