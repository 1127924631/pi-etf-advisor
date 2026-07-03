"""
市场数据服务 — 新浪财经实时行情 + RSS 聚合（资讯）。

行情获取策略（v3）：
  东方财富个股 API（push2.eastmoney.com/api/qt/stock/get）被阿里云 ECS IP 封禁
  → 切换为新浪财经 API（hq.sinajs.cn），一次请求批量获取所有 ETF 价格。
  阿里云 ECS 已验证可用。

资讯获取策略：
  同时抓取所有 RSS 源 → 按标题去重 → 取最近 N 条
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# ======================================================================
# 实时行情 — 新浪财经 API（hq.sinajs.cn）
# ======================================================================

# 新浪股票代码前缀：5/6 开头 → 沪市 sh，其余 → 深市 sz
def _to_sina_code(code: str) -> str:
    """510300 → sh510300, 159915 → sz159915"""
    if code.startswith(("5", "6")):
        return f"sh{code}"
    return f"sz{code}"


_SINA_QUOTE_URL = "https://hq.sinajs.cn/list="

# 新浪返回格式（逗号分隔）中"当前价"位于第 4 个字段（下标 3）
_SINA_PRICE_INDEX = 3


def get_realtime_price(etf_code: str) -> Optional[float]:
    """获取单只 ETF 的实时市价。"""
    result = get_batch_prices([etf_code])
    return result.get(etf_code)


def get_batch_prices(codes: list[str]) -> dict[str, Optional[float]]:
    """
    批量获取 ETF 实时市价 —— 通过新浪财经 API 一次请求全部获取。
    API: https://hq.sinajs.cn/list=sh510300,sz159915,...
    返回格式: var hq_str_sh510300="名称,今开,昨收,当前价,最高,最低,..."
    """
    if not codes:
        return {}

    sina_codes = [_to_sina_code(c) for c in codes]
    url = _SINA_QUOTE_URL + ",".join(sina_codes)
    headers = {"Referer": "https://finance.sina.com.cn/"}

    try:
        r = requests.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        # 新浪返回的是 GBK 编码
        r.encoding = "gbk"
        raw = r.text
    except Exception as e:
        logger.error(f"新浪行情 API 请求失败: {e}")
        return {code: None for code in codes}

    result: dict[str, Optional[float]] = {}
    for code in codes:
        sina_code = _to_sina_code(code)
        result[code] = _parse_sina_price(raw, sina_code)

    success = sum(1 for v in result.values() if v is not None)
    logger.info(f"批量行情（新浪）: {success}/{len(codes)} 成功")
    return result


def _parse_sina_price(raw: str, sina_code: str) -> Optional[float]:
    """从新浪原始响应中解析单只股票的当前价。"""
    # 构造搜索模式: var hq_str_sh510300="..."
    prefix = f'var hq_str_{sina_code}="'
    start = raw.find(prefix)
    if start == -1:
        logger.warning(f"新浪响应中未找到代码 {sina_code}")
        return None

    start += len(prefix)
    end = raw.find('"', start)
    if end == -1:
        logger.warning(f"新浪响应格式异常: {sina_code}")
        return None

    fields = raw[start:end].split(",")
    if len(fields) <= _SINA_PRICE_INDEX:
        logger.warning(f"新浪响应字段不足: {sina_code}")
        return None

    try:
        price = float(fields[_SINA_PRICE_INDEX])
        if price > 0:
            return price
        logger.warning(f"代码 {sina_code} 价格为 0，可能已停牌")
        return None
    except (ValueError, TypeError):
        logger.warning(f"代码 {sina_code} 价格解析失败: {fields[_SINA_PRICE_INDEX]}")
        return None


# ======================================================================
# 财经快讯 — RSS 聚合 + 去重
# ======================================================================

# 用于清理 HTML 标签的正则
_HTML_RE = re.compile(r"<[^>]+>")


def _clean_html(text: str) -> str:
    """去掉 HTML 标签，合并多余空白"""
    text = _HTML_RE.sub(" ", text)
    text = re.sub(r"&[a-z]+;", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_title(title: str) -> str:
    """
    标准化标题用于去重比较：
    - 去掉 HTML
    - 截断到 60 字符
    - 删除开头的【标签】
    """
    t = _clean_html(title)
    t = re.sub(r"^【[^】]*】", "", t).strip()
    return t[:60]


def _fetch_one_rss(url: str, name: str, timeout: int = 10) -> list[dict]:
    """抓取单个 RSS 源，返回标准化条目列表"""
    try:
        import feedparser
    except ImportError:
        logger.warning("feedparser 未安装")
        return []

    logger.info(f"[RSS] 抓取 {name}: {url}")
    try:
        feed = feedparser.parse(url)
    except Exception as e:
        logger.warning(f"[RSS] {name} 解析失败: {e}")
        return []

    if not feed.entries:
        logger.info(f"[RSS] {name} 无条目")
        return []

    items = []
    for entry in feed.entries:
        title = entry.get("title", "")
        # description 可能包含 HTML，做清理并限制长度
        raw_desc = entry.get("summary", entry.get("description", ""))
        desc = _clean_html(raw_desc)
        # 如果 description 过长（如 BigQuant 的论文全文），只取前 200 字
        if len(desc) > 500:
            desc = desc[:200] + "..."

        items.append({
            "title": _clean_html(title),
            "content": desc,
            "time": entry.get("published", ""),
            "source": name,
        })

    logger.info(f"[RSS] {name} ✅ 获取 {len(items)} 条")
    return items


def _fetch_rss_with_timeout(url: str, name: str, timeout: int = 10) -> list[dict]:
    """带超时保护的 RSS 抓取"""
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_fetch_one_rss, url, name, timeout)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout:
            logger.warning(f"[RSS] {name} 超时 ({timeout}s)，跳过")
            return []
        except Exception as e:
            logger.warning(f"[RSS] {name} 异常: {e}")
            return []


def get_financial_news(limit: int = 30) -> list[dict]:
    """
    聚合所有 RSS 源 → 去重 → 返回最近 N 条。

    去重策略：标题标准化后相同视为重复，保留先抓到的（权重高的源排前面）。
    完全不再使用 akshare 新闻接口。
    """
    from app.config import settings
    limit = limit or settings.NEWS_MAX_COUNT

    # ---- 并行抓取所有 RSS 源 ----
    all_items: list[dict] = []
    for source in settings.NEWS_RSS_URLS:
        items = _fetch_rss_with_timeout(source["url"], source["name"])
        all_items.extend(items)

    if not all_items:
        logger.warning("⚠️ 所有 RSS 源均无数据，AI 将在无新闻背景下分析")
        return []

    # ---- 去重（基于标准化标题） ----
    seen_titles: set[str] = set()
    deduped: list[dict] = []
    for item in all_items:
        key = _normalize_title(item["title"])
        if key and key not in seen_titles:
            seen_titles.add(key)
            deduped.append(item)

    dup_count = len(all_items) - len(deduped)
    logger.info(
        f"📡 RSS 聚合完成: {len(all_items)} 条 → 去重 {dup_count} 条 → 最终 {len(deduped)} 条"
    )

    return deduped[:limit]
