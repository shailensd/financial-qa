"""
Agent tool registry: LOOKUP, CALCULATE, COMPARE, NEWS_SENTIMENT.

All retrieval is scoped to a company the user has created. Tool outputs are
plain JSON so they can be logged, shown in the Agent Trace and checked by the Critic.
"""

import ast
import logging
import operator
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from app import crud
from app.ml.hybrid_retrieval import HybridRetriever, ScoredChunk


logger = logging.getLogger(__name__)

LOOKUP_TOP_K = 3

TOOLS: Dict[str, Dict[str, Any]] = {
    "LOOKUP": {
        "description": "Search the company's uploaded documents for passages about a topic.",
        "input_schema": {"query": str},
        "firing_condition": "always available",
    },
    "CALCULATE": {
        "description": "Evaluate arithmetic on numbers taken from earlier tool results.",
        "input_schema": {"expression": str},
        "firing_condition": "query involves numbers (growth, margin, ratio, totals, ...)",
        "numeric_keywords": [
            "revenue", "margin", "ratio", "growth", "percent", "%", "dollar", "million", "billion",
            "eps", "ebitda", "income", "loss", "cash", "debt", "valuation", "multiple", "total",
            "average", "change", "increase", "decrease", "difference", "calculate", "how much",
            "burn", "dilution", "proceeds", "shares", "price",
        ],
    },
    "COMPARE": {
        "description": "Retrieve passages for two periods or two companies side by side.",
        "input_schema": {"topic": str, "a": str, "b": str},
        "firing_condition": "query compares two periods or two companies",
    },
    "NEWS_SENTIMENT": {
        "description": "Recent news headlines and sentiment for the company.",
        "input_schema": {},
        "firing_condition": "query is about news, sentiment, outlook or investment merit",
        "keywords": [
            "news", "sentiment", "headline", "press", "media", "recent", "lately", "outlook",
            "market", "investor", "invest", "investment", "buy", "sell", "hold", "worth",
            "bull", "bear", "risk", "opinion", "perception", "reputation", "momentum",
        ],
    },
}

_COMPARE_RE = re.compile(r"\b(compare|comparison|versus|vs\.?|relative to|compared|difference between|than)\b", re.I)
_YEAR_RE = re.compile(r"\b(?:fy\s*)?(?:19|20)\d{2}\b|\bq[1-4]\b", re.I)


@dataclass
class ToolContext:
    """Everything a tool needs that isn't in its inputs."""
    company_id: int
    company_name: str
    retriever: HybridRetriever
    db_session_factory: Callable
    calc_vars: Dict[str, float]
    owner_id: Optional[str] = None  # COMPARE only resolves companies that belong to this user


# ----------------------------------------------------------------------------
# Validation and firing restrictions
# ----------------------------------------------------------------------------

def normalize_inputs(tool_name: str, inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Accept common LLM variations (e.g. legacy entity/attribute) and coerce to schema."""
    inputs = dict(inputs or {})
    if tool_name == "NEWS_SENTIMENT":
        return {}
    if tool_name == "LOOKUP" and "query" not in inputs:
        parts = [str(inputs.get(k, "")) for k in ("entity", "attribute", "topic") if inputs.get(k)]
        inputs = {"query": " ".join(parts)}
    if tool_name == "COMPARE" and "topic" not in inputs and "entity1" in inputs:
        inputs = {
            "topic": str(inputs.get("attribute") or inputs.get("metric") or ""),
            "a": f"{inputs.get('entity1', '')} {inputs.get('period1', '')}".strip(),
            "b": f"{inputs.get('entity2', '')} {inputs.get('period2', '')}".strip(),
        }
    return inputs


def validate_tool_inputs(tool_name: str, inputs: Dict[str, Any]) -> None:
    if tool_name not in TOOLS:
        raise ValueError(f"Unknown tool: {tool_name}")
    schema = TOOLS[tool_name]["input_schema"]
    missing = set(schema) - set(inputs)
    if missing:
        raise ValueError(f"Missing required fields for {tool_name}: {missing}")
    unexpected = set(inputs) - set(schema)
    if unexpected:
        raise ValueError(f"Unexpected fields for {tool_name}: {unexpected}")
    for name, typ in schema.items():
        if not isinstance(inputs[name], typ):
            raise ValueError(f"Field '{name}' for {tool_name} must be {typ.__name__}")
        if typ is str and not inputs[name].strip():
            raise ValueError(f"Field '{name}' for {tool_name} must not be empty")


def get_available_tools(query: str, mode: str = "qa") -> List[str]:
    q = query.lower()
    tools = ["LOOKUP"]
    if any(k in q for k in TOOLS["CALCULATE"]["numeric_keywords"]) or re.search(r"\d", q):
        tools.append("CALCULATE")
    if _COMPARE_RE.search(query) or len(set(m.lower() for m in _YEAR_RE.findall(query))) >= 2:
        tools.append("COMPARE")
    if mode == "research" or any(re.search(rf"\b{re.escape(k)}", q) for k in TOOLS["NEWS_SENTIMENT"]["keywords"]):
        tools.append("NEWS_SENTIMENT")
    return tools


# ----------------------------------------------------------------------------
# CALCULATE: safe arithmetic (no eval)
# ----------------------------------------------------------------------------

_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"abs": abs, "round": round, "min": min, "max": max, "sum": lambda *a: sum(a), "avg": lambda *a: sum(a) / len(a)}


def safe_eval(expression: str, variables: Optional[Dict[str, float]] = None) -> float:
    """Evaluate +,-,*,/,**,%, parentheses, numbers, known variables and a few functions."""
    variables = variables or {}
    cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", expression.replace("$", ""))
    cleaned = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", cleaned)
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Invalid expression: {expression}") from e

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in variables:
                return variables[node.id]
            raise ValueError(f"Unknown variable '{node.id}'")
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("Exponent too large")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError(f"Unsupported syntax in expression: {ast.dump(node)[:80]}")

    try:
        return float(ev(tree))
    except ZeroDivisionError as e:
        raise ValueError("Division by zero") from e


# ----------------------------------------------------------------------------
# Tool implementations
# ----------------------------------------------------------------------------

def _chunk_payload(c: ScoredChunk) -> Dict[str, Any]:
    return {
        "chunk_id": c.chunk_id,
        "chunk_text": c.chunk_text,
        "section": c.section_label,
        "page": c.page_number,
        "document": c.document_title,
        "score": round(c.score, 4),
    }


async def _lookup(inputs: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    chunks = await ctx.retriever.retrieve(inputs["query"], ctx.company_id, top_k=LOOKUP_TOP_K)
    if not chunks:
        raise ValueError(f"No passages found in {ctx.company_name}'s documents for: {inputs['query']}")
    return {"chunks": [_chunk_payload(c) for c in chunks]}


async def _resolve_company(name: str, ctx: ToolContext) -> tuple[int, str, str]:
    """
    If `name` starts with another known company's name, search that company;
    otherwise treat `name` as a period/qualifier of the current company.
    Returns (company_id, company_name, remaining_qualifier).
    """
    async with ctx.db_session_factory() as db:
        companies = await crud.list_companies(db, owner_id=ctx.owner_id)
    lowered = name.lower()
    for company, _total, _ready in sorted(companies, key=lambda r: -len(r[0].name)):
        for alias in filter(None, [company.name, company.ticker]):
            if lowered.startswith(alias.lower()):
                return company.id, company.name, name[len(alias):].strip()
    return ctx.company_id, ctx.company_name, name


async def _compare(inputs: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    sides = {}
    for key in ("a", "b"):
        company_id, company_name, qualifier = await _resolve_company(inputs[key], ctx)
        query = f"{inputs['topic']} {qualifier}".strip()
        chunks = await ctx.retriever.retrieve(query, company_id, top_k=2)
        sides[key] = {
            "label": inputs[key],
            "company": company_name,
            "chunks": [_chunk_payload(c) for c in chunks],
        }
    if not sides["a"]["chunks"] and not sides["b"]["chunks"]:
        raise ValueError(f"No passages found for comparison on '{inputs['topic']}'")
    return {"topic": inputs["topic"], "a": sides["a"], "b": sides["b"]}


async def _calculate(inputs: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    result = safe_eval(inputs["expression"], ctx.calc_vars)
    return {"expression": inputs["expression"], "result": result}


async def _news_sentiment(inputs: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    from app.models import Company
    from app.services.news import aggregate_sentiment, format_sentiment_for_agent

    async with ctx.db_session_factory() as db:
        company = await db.get(Company, ctx.company_id)
        articles = await crud.list_news(db, ctx.company_id, limit=25)
        snap = aggregate_sentiment(articles)
        return {
            "text": format_sentiment_for_agent(company, articles),
            "score": snap.score,
            "label": snap.label,
            "article_count": snap.article_count,
            "refreshed_at": company.news_refreshed_at.isoformat() if company.news_refreshed_at else None,
        }


_DISPATCH = {
    "LOOKUP": _lookup,
    "COMPARE": _compare,
    "CALCULATE": _calculate,
    "NEWS_SENTIMENT": _news_sentiment,
}


async def execute_tool(tool_name: str, inputs: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    inputs = normalize_inputs(tool_name, inputs)
    validate_tool_inputs(tool_name, inputs)
    return await _DISPATCH[tool_name](inputs, ctx)
