"""
交易 / 批次管理 API 路由
"""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import (
    Account, TradeLot, ActionHistory, LotStatus, ActionType,
)
from app.schemas.schemas import (
    TradeLotOut, TradeLotCreate, TradeLotSell,
    BookTradeIn, ActionHistoryOut, MessageResponse,
)

router = APIRouter(prefix="/api/trade", tags=["交易"])


# ---------------------------------------------------------------------------
# 批次 CRUD
# ---------------------------------------------------------------------------

@router.get("/lots", response_model=list[TradeLotOut])
def list_lots(
    status: str | None = Query(None, pattern="^(OPEN|CLOSED)$"),
    db: Session = Depends(get_db),
):
    """获取所有持仓批次，可按状态过滤"""
    q = db.query(TradeLot)
    if status:
        q = q.filter(TradeLot.status == status)
    return q.order_by(TradeLot.buy_date.desc()).all()


@router.post("/lots", response_model=TradeLotOut)
def create_lot(data: TradeLotCreate, db: Session = Depends(get_db)):
    """录入新的买入批次（开仓）"""
    buy_price = Decimal(str(data.buy_price))
    lot = TradeLot(
        etf_code=data.etf_code,
        etf_name=data.etf_name,
        buy_price=buy_price,
        original_quantity=data.quantity,
        remaining_quantity=data.quantity,
        buy_date=data.buy_date or datetime.now(),
        status=LotStatus.OPEN,
    )
    db.add(lot)

    # 同步扣除现金余额
    account = db.query(Account).first()
    if account:
        cost = buy_price * data.quantity
        if account.cash_balance < cost:
            raise HTTPException(status_code=400, detail="现金余额不足")
        account.cash_balance -= cost

    # 记录操作日志
    log = ActionHistory(
        action_type=ActionType.BUY,
        etf_code=data.etf_code,
        price=buy_price,
        quantity=data.quantity,
        reason="手动录入买入",
    )
    db.add(log)
    db.commit()
    db.refresh(lot)
    return lot


@router.post("/lots/sell", response_model=MessageResponse)
def sell_lot(data: TradeLotSell, db: Session = Depends(get_db)):
    """卖出一部分持仓（入账平仓）"""
    lot = db.query(TradeLot).filter(TradeLot.id == data.lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    if lot.status == LotStatus.CLOSED:
        raise HTTPException(status_code=400, detail="该批次已清仓")
    if data.sell_quantity > lot.remaining_quantity:
        raise HTTPException(status_code=400, detail="卖出数量超过持仓数量")

    lot.remaining_quantity -= data.sell_quantity
    if lot.remaining_quantity == 0:
        lot.status = LotStatus.CLOSED

    sell_price = Decimal(str(data.sell_price))

    # 增加现金余额
    account = db.query(Account).first()
    if account:
        account.cash_balance += sell_price * data.sell_quantity

    # 记录操作日志
    log = ActionHistory(
        action_type=ActionType.SELL,
        etf_code=lot.etf_code,
        price=sell_price,
        quantity=data.sell_quantity,
        reason=data.reason or "手动卖出",
    )
    db.add(log)
    db.commit()
    return MessageResponse(message="卖出入账成功")


# ---------------------------------------------------------------------------
# 通用入账接口（用户在券商操作后手动记录）
# ---------------------------------------------------------------------------

@router.post("/book", response_model=MessageResponse)
def book_trade(data: BookTradeIn, db: Session = Depends(get_db)):
    """
    用户在手机券商手动操作后，在 Web 页面点击"入账"。
    同时更新批次表、账户余额和操作日志。
    """
    account = db.query(Account).first()
    if not account:
        raise HTTPException(status_code=500, detail="账户未初始化")

    price = Decimal(str(data.price))

    if data.action_type == "BUY":
        # 买入入账：新建批次 + 扣减现金
        cost = price * data.quantity
        if account.cash_balance < cost:
            raise HTTPException(status_code=400, detail="现金余额不足")

        lot = TradeLot(
            etf_code=data.etf_code,
            etf_name=data.etf_name or data.etf_code,
            buy_price=price,
            original_quantity=data.quantity,
            remaining_quantity=data.quantity,
            buy_date=datetime.now(),
            status=LotStatus.OPEN,
        )
        db.add(lot)
        account.cash_balance -= cost

    elif data.action_type == "SELL":
        # 卖出入账：减少持仓 + 增加现金
        # 按 FIFO 原则找到对应代码的未清仓批次
        lot = (
            db.query(TradeLot)
            .filter(
                TradeLot.etf_code == data.etf_code,
                TradeLot.status == LotStatus.OPEN,
                TradeLot.remaining_quantity > 0,
            )
            .order_by(TradeLot.buy_date.asc())
            .first()
        )
        if not lot:
            raise HTTPException(
                status_code=400,
                detail=f"没有找到 {data.etf_code} 的未清仓批次",
            )

        if data.quantity > lot.remaining_quantity:
            raise HTTPException(status_code=400, detail="卖出数量超过持仓数量")

        lot.remaining_quantity -= data.quantity
        if lot.remaining_quantity == 0:
            lot.status = LotStatus.CLOSED

        account.cash_balance += price * data.quantity

    # 操作日志
    log = ActionHistory(
        action_type=ActionType(data.action_type),
        etf_code=data.etf_code,
        price=price,
        quantity=data.quantity,
        reason=data.reason or "手机券商操作入账",
    )
    db.add(log)
    db.commit()

    return MessageResponse(message=f"{data.action_type} 入账成功")


# ---------------------------------------------------------------------------
# ETF 白名单（供前端下拉框使用）
# ---------------------------------------------------------------------------

@router.get("/whitelist")
def get_whitelist():
    """返回 ETF 白名单列表，供前端下拉框使用"""
    from app.config import settings
    return settings.ETF_WHITELIST


# ---------------------------------------------------------------------------
# 操作历史
# ---------------------------------------------------------------------------

@router.get("/history", response_model=list[ActionHistoryOut])
def list_history(
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """获取操作历史记录"""
    return (
        db.query(ActionHistory)
        .order_by(ActionHistory.date.desc())
        .limit(limit)
        .all()
    )
