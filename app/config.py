"""
应用配置模块
所有配置项通过环境变量读取，方便在树莓派上部署。
支持从 .env 文件加载配置（优先级：环境变量 > .env > 默认值）。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# 自动加载项目根目录的 .env 文件
from dotenv import load_dotenv

_env_path = Path(__file__).resolve().parent.parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
else:
    load_dotenv()  # 默认在当前工作目录寻找 .env

# ---------------------------------------------------------------------------
# 代理绕行：防止 akshare / requests 库走 Windows 系统代理
#
# 必须在本模块 import 链的最顶端执行，早于任何 requests / urllib3 的首次导入。
# 策略：
#   1. NO_PROXY=*  →  urllib.request.proxy_bypass() 第一行就 return True
#   2. 清空 HTTP_PROXY / HTTPS_PROXY  →  防止 requests 从环境变量读代理
#   3. requests 会话级别设置 trust_env=False（见下方 _patch_requests）
#
# 注意：httpx（openai 用）不会自动读取 Windows 系统代理，无需处理。
# ---------------------------------------------------------------------------
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"
for _key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
    os.environ[_key] = ""

# ---------------------------------------------------------------------------
# 终极保险：monkey-patch urllib.request.getproxies，阻止它返回注册表代理
# requests → urllib3 → urllib.request.getproxies() → Windows 注册表
# 这个 patch 在 requests 导入之前执行，确保其内部调用也被覆盖
# ---------------------------------------------------------------------------
try:
    import urllib.request as _ur  # noqa: F401
    _ur.getproxies = lambda: {}
except ImportError:
    pass


@dataclass
class Settings:
    """全局应用配置"""

    # ---- 数据库 ----
    DATABASE_URL: str = os.getenv(
        "PI_ETF_DB_URL",
        "sqlite:///./pi_etf_advisor.db",
    )

    # ---- DeepSeek API ----
    DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "sk-your-key-here")
    DEEPSEEK_BASE_URL: str = os.getenv(
        "DEEPSEEK_BASE_URL",
        "https://api.deepseek.com/v1",
    )
    DEEPSEEK_MODEL: str = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    # DeepSeek API 专用代理（可选），例如 "http://127.0.0.1:10808"
    # 留空则不使用代理，直连访问
    DEEPSEEK_PROXY: Optional[str] = os.getenv("DEEPSEEK_PROXY", None)

    # ---- ETF 白名单 ----
    # 基于 RSS 快讯中高频出现的板块和主题配置
    # 可随时增删，格式：{"code": "基金代码", "name": "基金名称"}
    ETF_WHITELIST: list[dict] = field(default_factory=lambda: [
        {"code": "510300", "name": "沪深300ETF"},       # A股基准大盘
        {"code": "510050", "name": "上证50ETF"},         # 大盘蓝筹
        {"code": "159915", "name": "创业板ETF"},         # 成长/科技
        {"code": "518880", "name": "黄金ETF"},           # 避险资产（快讯高频出现）
        {"code": "512890", "name": "红利低波ETF"},       # 防御型高股息
        {"code": "512480", "name": "半导体ETF"},         # 科技主线（快讯高频板块）
        {"code": "511260", "name": "十年国债ETF"},       # 债券/利率敏感
    ])

    # ---- 资讯配置 ----
    # 最大获取条数（聚合去重后的上限）
    NEWS_MAX_COUNT: int = int(os.getenv("NEWS_MAX_COUNT", "30"))

    # RSS 订阅源列表（系统会聚合所有源并自动去重）
    # 当前保留的源均经过内容验证，对 A 股 ETF 交易有直接参考价值
    NEWS_RSS_URLS: list[dict] = field(default_factory=lambda: [
        {
            "url": "https://rss.schwisalieri.top/fx678/kx",
            "name": "汇通财经",
            "weight": 1.0,  # 核心源，权重最高
        },
        {
            "url": "https://rss.schwisalieri.top/jin10",
            "name": "金十数据",
            "weight": 0.8,  # 补充源，与 kx 有重叠，去重后保留独特内容
        },
    ])

    # ---- 服务端口 ----
    HOST: str = os.getenv("PI_ETF_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PI_ETF_PORT", "8000"))

    # ---- AI 温度参数 ----
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.3"))
    LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "8192"))


# 全局单例
settings = Settings()
