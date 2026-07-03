"""
Pi-ETF-Advisor — FastAPI 主入口
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pathlib import Path

from app.config import settings
from app.database.database import init_db
from app.routers import account, trade, ai

# ---------------------------------------------------------------------------
# 日志配置
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 生命周期
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动 / 关闭时的回调"""
    logger.info("正在初始化数据库...")
    init_db()
    logger.info("数据库初始化完成")
    logger.info(f"ETF 白名单: {[e['code'] for e in settings.ETF_WHITELIST]}")
    yield
    logger.info("应用已关闭")


# ---------------------------------------------------------------------------
# FastAPI 实例
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Pi-ETF-Advisor",
    description="树莓派影子账本 + AI 策略智囊",
    version="0.1.0",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# API 路由注册
# ---------------------------------------------------------------------------

app.include_router(account.router)
app.include_router(trade.router)
app.include_router(ai.router)


# ---------------------------------------------------------------------------
# 根路由：健康检查
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "Pi-ETF-Advisor"}


# ---------------------------------------------------------------------------
# 前端静态页面
# ---------------------------------------------------------------------------

static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
def serve_frontend():
    """返回 Vue3 单页面前端"""
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "前端页面尚未部署，请访问 /docs 查看 API 文档"}


# ---------------------------------------------------------------------------
# 直接启动（开发用）
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    logger.info(f"启动服务: http://{settings.HOST}:{settings.PORT}")
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,  # 开发模式热重载
    )
