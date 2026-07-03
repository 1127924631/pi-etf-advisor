"""
账户相关 API 路由
"""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import Account
from app.schemas.schemas import AccountOut, AccountUpdate, MessageResponse

router = APIRouter(prefix="/api/account", tags=["账户"])


@router.get("/", response_model=AccountOut)
def get_account(db: Session = Depends(get_db)):
    """获取当前账户信息（余额等）"""
    account = db.query(Account).first()
    if account is None:
        # 自动创建默认账户
        account = Account(cash_balance=Decimal("100000"))
        db.add(account)
        db.commit()
        db.refresh(account)
    return account


@router.put("/", response_model=AccountOut)
def update_account(data: AccountUpdate, db: Session = Depends(get_db)):
    """更新账户现金余额（用于手动调整）"""
    account = db.query(Account).first()
    if account is None:
        raise HTTPException(status_code=404, detail="账户不存在")
    account.cash_balance = data.cash_balance
    db.commit()
    db.refresh(account)
    return account
