"""
模块 B：大模型决策模块 (LLM Engine)

职责：
1. 接收 Data Builder 组装的资产快照
2. 构建 System Prompt（包含硬编码交易规则）
3. 调用 DeepSeek API 获取结构化操作建议
4. 解析并返回 JSON
"""

import json
import logging
from typing import Optional

import httpx
from openai import OpenAI

from app.config import settings
from app.schemas.schemas import (
    PortfolioSnapshot,
    LotSnapshot,
    AIAdviceOut,
    HoldingAnalysis,
    BuyAdvice,
    SellAdvice,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System Prompt 模板
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_TEMPLATE = """你是一个极度保守且稳健的量化基金经理。请基于以下规则和当前市场信息，对持仓进行逐一分析后给出操作建议。

【规则】
1. 你只能在白名单中买入：{whitelist}
2. 你只能对【可操作批次】进行卖出（建议卖出比例 0% 到 100%）。
3. 单只 ETF 买入金额不超过可用现金的 60%。
4. 卖出时优先卖出盈利比例最高的批次。

【当前账户状态】
可用现金: {cash_balance} 元

{holdings_detail}

【过去24小时重要资讯】
{news_summary}

【分析要求】
你必须对每一只当前持仓的 ETF 逐一分析，格式如下：
  - 代码 XXX（名称）：该 ETF 对应的板块/主题是 XXX。资讯中与该板块直接相关的消息有：
    1. （引用具体资讯标题/内容）
    2. ...
    综合判断：利好/利空/中性，原因：XXX。
  - 如果某持仓在资讯中没有任何直接或间接提及，也要明确说明"未发现直接影响该板块的消息"。

【输出要求】
在逐只分析之后，给出操作建议。必须严格输出纯 JSON 格式，不要有任何 Markdown 标记：
{{
  "holding_analysis": [
    {{"code": "510300", "name": "沪深300ETF", "sector": "大盘蓝筹", "news_relevance": "高/中/低/无", "sentiment": "利好/利空/中性", "analysis": "针对该持仓的具体分析..."}}
  ],
  "buy_advices": [
    {{"code": "510300", "reason": "看好大盘后续上涨", "allocate_cash_ratio": 0.5}}
  ],
  "sell_advices": [
    {{"lot_id": 1, "code": "518880", "reason": "黄金处于高位，建议止盈", "sell_qty_ratio": 1.0}}
  ],
  "summary": "今日操作总体思路..."
}}"""


# ---------------------------------------------------------------------------
# 提示词构建
# ---------------------------------------------------------------------------

def _format_holdings_detail(
    profitable: list[LotSnapshot], locked: list[LotSnapshot]
) -> str:
    """将全部持仓格式化为 LLM 分析用的详细文本"""
    all_lots = profitable + locked
    if not all_lots:
        return "当前无任何持仓。"

    lines = ["【当前持仓明细（逐只分析对象）】"]
    for lot in all_lots:
        profit_str = (
            f"{lot.profit_rate:+.2f}%" if lot.profit_rate is not None else "N/A"
        )
        status = "🔓 可操作（盈利）" if not lot.is_locked else "🔒 被套锁死（不可卖出）"
        lines.append(
            f"  - 批次ID={lot.lot_id}, 代码={lot.etf_code}, 名称={lot.etf_name}, "
            f"买入价={lot.buy_price}, 现价={lot.current_price or 'N/A'}, "
            f"持仓量={lot.remaining_quantity}股, 盈亏={profit_str}, "
            f"状态={status}"
        )
    return "\n".join(lines)


def build_prompt(snapshot: PortfolioSnapshot, news_summary: str) -> str:
    """根据资产快照和资讯构建完整的 System Prompt"""
    whitelist_str = ", ".join(
        f"{etf['code']}({etf['name']})" for etf in settings.ETF_WHITELIST
    )
    return SYSTEM_PROMPT_TEMPLATE.format(
        whitelist=whitelist_str,
        cash_balance=snapshot.cash_balance,
        holdings_detail=_format_holdings_detail(
            snapshot.profitable_lots, snapshot.locked_lots
        ),
        news_summary=news_summary,
    )


# ---------------------------------------------------------------------------
# DeepSeek 调用
# ---------------------------------------------------------------------------

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        # 构建 httpx 客户端，支持可选代理
        http_kwargs = {}
        if settings.DEEPSEEK_PROXY:
            http_kwargs["proxy"] = settings.DEEPSEEK_PROXY
            logger.info(f"DeepSeek API 将通过代理连接: {settings.DEEPSEEK_PROXY}")

        _client = OpenAI(
            api_key=settings.DEEPSEEK_API_KEY,
            base_url=settings.DEEPSEEK_BASE_URL,
            http_client=httpx.Client(**http_kwargs),
        )
    return _client


def _repair_truncated_json(text: str) -> dict | None:
    """尝试修复被截断的 JSON，补全缺失的括号和引号。

    常见场景：LLM 的 max_tokens 不够，输出在中途截断。
    策略：从后往前扫描，逐个补全缺失的 }, ], " 使 JSON 可解析。
    """
    # 统计括号配对
    stack = []
    in_string = False
    escape_next = False
    for ch in text:
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append(ch)
        elif ch == "}":
            if stack and stack[-1] == "{":
                stack.pop()
        elif ch == "]":
            if stack and stack[-1] == "[":
                stack.pop()

    if not stack:
        return None  # 括号已配对，不是截断问题

    # 补全缺失的闭合符号
    closers = {"{": "}", "[": "]"}
    suffix_parts = []

    # 如果截断在字符串内部，先补引号
    if in_string:
        suffix_parts.append('"')

    # 逆序闭合所有未配对的括号
    for opener in reversed(stack):
        suffix_parts.append(closers[opener])

    repaired = text + "".join(suffix_parts)
    try:
        return json.loads(repaired)
    except json.JSONDecodeError:
        return None


def _parse_ai_response(raw_text: str) -> AIAdviceOut:
    """解析 DeepSeek 返回的 JSON 文本"""
    # 清理可能的 Markdown 代码块标记
    text = raw_text.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    # 第一遍：直接解析
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        # 第二遍：尝试修复截断的 JSON
        repaired = _repair_truncated_json(text)
        if repaired is not None:
            logger.warning(
                f"AI 返回 JSON 被截断，已自动修复。"
                f"原始长度={len(raw_text)}，截断点附近: ...{raw_text[-80:]}"
            )
            data = repaired
        else:
            # 修复失败，记录详细错误并返回降级结果
            logger.error(
                f"AI 返回 JSON 解析失败且无法修复: {e}\n"
                f"响应总长度={len(raw_text)} 字符\n"
                f"响应尾部(最后200字): ...{raw_text[-200:]}\n"
                f"响应头部(前200字): {raw_text[:200]}..."
            )
            return AIAdviceOut(
                holding_analysis=[],
                buy_advices=[],
                sell_advices=[],
                summary=(
                    f"AI 响应解析失败，请手动判断。"
                    f"可能原因：max_tokens 不足导致 JSON 截断。"
                    f"响应尾部: ...{raw_text[-150:]}"
                ),
            )

    # 安全解析各个字段（允许单条记录解析失败而不影响整体）
    holding_analysis = []
    for item in data.get("holding_analysis", []):
        try:
            holding_analysis.append(HoldingAnalysis(**item))
        except Exception as e:
            logger.warning(f"解析 holding_analysis 条目失败: {e}, 数据={item}")

    buy_advices = []
    for item in data.get("buy_advices", []):
        try:
            buy_advices.append(BuyAdvice(**item))
        except Exception as e:
            logger.warning(f"解析 buy_advices 条目失败: {e}, 数据={item}")

    sell_advices = []
    for item in data.get("sell_advices", []):
        try:
            sell_advices.append(SellAdvice(**item))
        except Exception as e:
            logger.warning(f"解析 sell_advices 条目失败: {e}, 数据={item}")

    return AIAdviceOut(
        holding_analysis=holding_analysis,
        buy_advices=buy_advices,
        sell_advices=sell_advices,
        summary=data.get("summary", "无"),
    )


def get_ai_advice(snapshot: PortfolioSnapshot, news_summary: str) -> AIAdviceOut:
    """
    主入口：调用 DeepSeek 获取操作建议。

    规则 3 & 4 已在 Data Builder 层面硬编码：
    - locked_lots 不会出现在「可操作批次」中
    - 只有 snapshot.profitable_lots 会作为可卖出选项提交给 AI
    - 现金余额用于判断是否有能力买入
    """
    prompt = build_prompt(snapshot, news_summary)

    # 规则 4 检查：空仓 & 无现金 → 直接返回观望
    if not snapshot.profitable_lots and snapshot.cash_balance <= 0:
        return AIAdviceOut(
            holding_analysis=[],
            buy_advices=[],
            sell_advices=[],
            summary="当前无可用现金且无盈利可卖出仓位，建议等待。",
        )

    # 规则 4 检查：无盈利批次 → 不提交卖出请求
    sell_block = ""
    if not snapshot.profitable_lots:
        sell_block = "\n【重要】当前没有任何盈利批次，禁止给出任何卖出建议！"

    try:
        client = _get_client()
        response = client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": prompt + sell_block},
                {"role": "user", "content": "请基于以上信息给出今日操作建议。"},
            ],
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=settings.LLM_MAX_TOKENS,
        )
        raw_text = response.choices[0].message.content or ""
        logger.info(
            f"DeepSeek 响应: 长度={len(raw_text)} 字符, "
            f"finish_reason={response.choices[0].finish_reason}, "
            f"usage={response.usage}"
        )
        logger.debug(f"DeepSeek 原始响应: {raw_text[:500]}...")
        # 如果因长度限制被截断，告警
        if response.choices[0].finish_reason == "length":
            logger.warning(
                f"⚠️ DeepSeek 响应因 max_tokens 不够被截断！"
                f"当前 LLM_MAX_TOKENS={settings.LLM_MAX_TOKENS}，"
                f"建议增大该值或精简 prompt。"
            )
        return _parse_ai_response(raw_text)

    except Exception as e:
        logger.error(f"调用 DeepSeek 失败: {e}")
        return AIAdviceOut(
            holding_analysis=[],
            buy_advices=[],
            sell_advices=[],
            summary=f"AI 服务暂时不可用: {str(e)[:100]}",
        )
