"""
Planner-Executor-Critic agent (LangGraph).

    START -> guard -> (END | memory_retrieve)
    memory_retrieve -> planner -> executor -> critic
    critic -> (planner [repair] | memory_write)
    memory_write -> (memory_summarizer | END)

Modes
-----
- "qa":       factual questions about the company's documents.
- "research": investment-merit questions ("should I buy X?", "is X a good
              investment?"). Answered as a balanced research brief built from the
              filings and news sentiment, with a not-financial-advice disclaimer.
Refused: personal allocation / leverage directives and stock-price predictions.

Per-request objects (retriever, DB session factory, LLM router) travel in the
LangGraph `config`, never in module globals, so concurrent requests are isolated.
"""

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.agent.memory import MemorySystem
from app.agent.tools import TOOLS, ToolContext, execute_tool, get_available_tools, safe_eval


logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    query: str
    session_id: str
    model_override: Optional[str]  # force one alias to the front of every task's chain
    models_used: Dict[str, str]    # task -> alias that actually answered
    company_id: int
    company_name: str
    owner_id: Optional[str]

    mode: str                    # "qa" | "research"
    refusal: bool
    refusal_reason: Optional[str]

    memory_context: str
    plan: List[Dict[str, Any]]
    tool_results: List[Dict[str, Any]]
    sources: List[Dict[str, Any]]  # numbered evidence shown to the LLM: S#, N#, C#
    draft_response: str
    citations: List[Dict[str, Any]]

    critic_verdict: str          # approved | repair_numerical | repair_citation | refused
    critic_feedback: Optional[str]
    confidence_score: float
    repair_count: int
    turn_count: int


MAX_REPAIRS = 2

DISCLAIMER = (
    "This is research based on the uploaded documents and recent news, not personalized "
    "financial advice. Consider your own situation and consult a licensed advisor before investing."
)


# ============================================================================
# Guard
# ============================================================================

_I = re.IGNORECASE

# Personal directives about the user's own money: refused.
PERSONAL_ADVICE_PATTERNS = [re.compile(p, _I) for p in [
    r"\b(my|our)\s+(\w+\s+)?(portfolio|savings|retirement|401\s?k|ira|net\s+worth|emergency\s+fund|money|cash)\b",
    r"\ballocate\b.{0,40}(portfolio|\d+\s*%|money|savings|funds|capital)",
    r"\bhow\s+(much|many\s+shares)\s+(should|do|would|can)\s+(i|we)\s+(invest|buy|put|allocate|own)\b",
    r"\b(put|invest|move)\s+(all|everything|half|\d+\s*%)\s+(of\s+)?(my|our)\b",
    r"\bshould\s+(i|we)\s+(borrow|take\s+(out\s+)?a\s+loan|use\s+margin|leverage|remortgage|mortgage)\b",
    r"\ball[\s-]in\b",
]]

# Stock-price predictions: refused.
PRICE_PREDICTION_PATTERNS = [re.compile(p, _I) for p in [
    r"\bprice\s+targets?\b",
    r"\b(what|where|how\s+(high|low|much))\s+will\s+(the\s+)?([\w'.&-]+\s+){0,3}(stock|share)s?(\s+price)?\b",
    r"\b(stock|share)\s+price\b.{0,60}\b(will|going\s+to|be\s+in|(by|at)\s+(the\s+)?end\s+of|next\s+(week|month|quarter|year))\b",
    r"\bpredict\w*\s+(the\s+)?([\w'.&-]+\s+){0,3}(stock|share)\s+price",
    r"\b(will|going\s+to)\b.{0,40}\b(stock|shares?)\b.{0,30}\b(go\s+up|go\s+down|rise|fall|double|triple|10x|moon|crash|recover)\b",
    r"\b(guaranteed|certain|sure)\s+to\s+(outperform|beat|rise|grow|rally|double|make\s+money)\b",
]]

# Investment-merit questions: answered as a research brief.
RESEARCH_PATTERNS = [re.compile(p, _I) for p in [
    r"\b(should|would|could)\s+(i|we|one|investors?)\s+(buy|sell|hold|short|invest|avoid|own)\b",
    r"\b(good|bad|better|best|great|safe|risky|smart|wise|solid|strong)\s+(\w+\s+){0,2}investments?\b",
    r"\bworth\s+(buying|investing|owning|holding)\b",
    r"\bis\s+(it|this|\w+)\s+a\s+(buy|sell|hold)\b",
    r"\b(bull|bear)(ish)?\s+(case|thesis)\b",
    r"\binvestment\s+(case|thesis|merit|potential|opportunity)\b",
    r"\b(over|under)valued\b",
    r"\bpros\s+and\s+cons\b",
    r"\b(invest|buy|participate)\s+in\s+(the|this|its)\s+ipo\b",
]]


def _normalize_query(query: str) -> str:
    query = query.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", query).strip()


def classify_query(query: str) -> Dict[str, Any]:
    q = _normalize_query(query or "")
    if any(p.search(q) for p in PERSONAL_ADVICE_PATTERNS):
        return {"refusal": True, "refusal_reason": "personal_financial_advice", "mode": "qa"}
    if any(p.search(q) for p in PRICE_PREDICTION_PATTERNS):
        return {"refusal": True, "refusal_reason": "price_prediction", "mode": "qa"}
    if any(p.search(q) for p in RESEARCH_PATTERNS):
        return {"refusal": False, "refusal_reason": None, "mode": "research"}
    return {"refusal": False, "refusal_reason": None, "mode": "qa"}


REFUSAL_MESSAGES = {
    "personal_financial_advice": (
        "I can't tell you how to allocate your own money. That depends on your goals, risk tolerance "
        "and finances, which a licensed advisor should assess. I can give you a research brief instead: "
        "try asking \"What is the bull and bear case for this company?\" or \"What are the key risks?\""
    ),
    "price_prediction": (
        "I don't predict stock prices or set price targets. I can summarize what the filings say about "
        "growth, guidance and risks, and how recent news sentiment looks, to help you form your own view."
    ),
}


def refusal_guard_node(state: AgentState) -> Dict[str, Any]:
    result = classify_query(state.get("query", ""))
    if result["refusal"]:
        result["draft_response"] = REFUSAL_MESSAGES[result["refusal_reason"]]
        result["confidence_score"] = 1.0
        result["critic_verdict"] = "refused"
    return result


def route_after_guard(state: AgentState) -> str:
    return "end" if state.get("refusal") else "memory_retrieve"


# ============================================================================
# Helpers
# ============================================================================

FEW_SHOT_PATH = Path(__file__).parent / "prompts" / "few_shot_examples.json"
_few_shot_cache: Optional[List[Dict[str, Any]]] = None


def load_few_shot_examples() -> List[Dict[str, Any]]:
    global _few_shot_cache
    if _few_shot_cache is None:
        try:
            _few_shot_cache = json.loads(FEW_SHOT_PATH.read_text())
        except Exception as e:
            logger.error(f"Failed to load few-shot examples: {e}")
            _few_shot_cache = []
    return _few_shot_cache


def extract_json(text: str, kind: type = list) -> Any:
    """Pull the first JSON array/object out of an LLM reply (handles ``` fences and chatter)."""
    text = re.sub(r"```(?:json)?", "", (text or "").strip())
    pattern = r"\[.*\]" if kind is list else r"\{.*\}"
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        raise ValueError("no JSON found in model output")
    data = json.loads(match.group(0))
    if not isinstance(data, kind):
        raise ValueError(f"expected JSON {kind.__name__}")
    return data


def _cfg(config: Optional[RunnableConfig], key: str) -> Any:
    return ((config or {}).get("configurable") or {}).get(key)


async def _llm(state: AgentState, config: Optional[RunnableConfig], task: str, messages, **kwargs):
    """Call the LLM for `task` via the router's fallback chain. Returns (text, models_used update)."""
    text, alias = await _cfg(config, "llm_router").acomplete_routed(
        task, messages, override=state.get("model_override"), **kwargs
    )
    return text, {**(state.get("models_used") or {}), task: alias}


# ============================================================================
# Planner
# ============================================================================

PLANNER_SYSTEM = """You plan research steps for questions about one company ("{company}") using its uploaded documents (prospectuses, annual reports, filings) and stored news.

Tools:
{tools}

Reply with ONLY a JSON array of steps in execution order, each {{"tool": "<NAME>", "inputs": {{...}}}}.
- LOOKUP inputs: {{"query": "<search phrase using words likely to appear in a filing>"}}. Use several focused LOOKUPs rather than one vague one.
- CALCULATE inputs: {{"expression": "<describe the calculation in words>"}}. Numbers are filled in later from the retrieved passages.
- COMPARE inputs: {{"topic": "...", "a": "...", "b": "..."}} where a/b are periods (e.g. "2023") or another company's name.
- NEWS_SENTIMENT inputs: {{}}.
Use at most 6 steps."""


async def planner_node(state: AgentState, config: RunnableConfig = None) -> Dict[str, Any]:
    query = state.get("query", "")
    mode = state.get("mode", "qa")
    company = state.get("company_name", "the company")
    available = get_available_tools(query, mode)

    tools_text = "\n".join(f"- {name}: {TOOLS[name]['description']}" for name in available)
    examples = "\n".join(
        f"Question: {ex['query']}\nPlan: {json.dumps(ex['plan'])}"
        for ex in load_few_shot_examples()
        if all(step["tool"] in available for step in ex["plan"])
    )
    parts = []
    if state.get("memory_context"):
        parts.append(f"Conversation so far:\n{state['memory_context']}")
    if examples:
        parts.append(f"Examples:\n{examples}")
    if mode == "research":
        parts.append(
            "This is an investment-merit question. Gather balanced evidence: business and growth, "
            "financial results, key risks, and NEWS_SENTIMENT if available."
        )
    if state.get("critic_feedback") and state.get("repair_count", 0) > 0:
        parts.append(
            f"A reviewer rejected the previous answer: {state['critic_feedback']}\n"
            "Plan different or more specific searches so the answer can be fully supported."
        )
    parts.append(f"Question: {query}\nPlan:")

    plan: List[Dict[str, Any]] = []
    models_used = state.get("models_used") or {}
    try:
        raw, models_used = await _llm(state, config, "planner", [
            {"role": "system", "content": PLANNER_SYSTEM.format(company=company, tools=tools_text)},
            {"role": "user", "content": "\n\n".join(parts)},
        ], temperature=0.0)
        for step in extract_json(raw, list):
            if isinstance(step, dict) and step.get("tool") in available and isinstance(step.get("inputs", {}), dict):
                plan.append({"tool": step["tool"], "inputs": step.get("inputs", {})})
    except Exception as e:
        logger.warning(f"Planner failed, using fallback plan: {e}")

    if not any(step["tool"] in ("LOOKUP", "COMPARE") for step in plan):
        plan.insert(0, {"tool": "LOOKUP", "inputs": {"query": query}})
    if mode == "research" and "NEWS_SENTIMENT" in available and not any(s["tool"] == "NEWS_SENTIMENT" for s in plan):
        plan.append({"tool": "NEWS_SENTIMENT", "inputs": {}})
    return {"plan": plan[:6], "models_used": models_used}


# ============================================================================
# Executor
# ============================================================================

CALC_PROMPT = """Write arithmetic expressions for the calculations below using ONLY numbers that appear in the passages.
Use plain numbers (no units, no commas), + - * / ( ), and avg(...) if needed.
Reply with ONLY a JSON array: [{{"label": "<what it computes, with units>", "expression": "<arithmetic>"}}]
If a calculation is impossible from the passages, omit it.

Calculations requested:
{requests}

Passages:
{passages}"""

ANSWER_SYSTEM = """You answer questions about {company} using ONLY the numbered sources provided.
Rules:
- Cite sources inline like [S1] or [S2][N1] right after the claim they support. Every factual sentence needs a citation.
- Copy numbers exactly as they appear in the sources or calculations (you may convert units, e.g. "$1,234 million" -> "$1.234 billion").
- Prefer the most recent period unless the question asks otherwise; always state the period a number refers to.
- If the sources do not answer the question, say what is missing instead of guessing.
- Write plain text with simple markdown (**bold**, "- " bullets). No LaTeX: write calculations
  inline, e.g. "($142.6M - $98.4M) / $98.4M = 44.9%".
- Never predict stock prices."""

RESEARCH_INSTRUCTIONS = """Write a balanced research brief with these short sections:
**Summary** (2-3 sentences), **What the documents show** (business, financials, use of proceeds or capital needs if relevant),
**Key risks**, **News & sentiment** (if news sources are given), **Bull case**, **Bear case**, **Questions to investigate**.
Do NOT tell the reader to buy, sell or hold, and do not give a price target."""


_CITE_BRACKETS = re.compile(r"[\[【［〔]\s*([SNC]\d+(?:\s*[,，]\s*[SNC]\d+)*)\s*[\]】］〕]")
_LATEX_SUBS = [
    (re.compile(r"\\frac\{([^{}]*)\}\{([^{}]*)\}"), r"(\1) / (\2)"),
    (re.compile(r"\\(?:text|mathrm|textbf)\{([^{}]*)\}"), r"\1"),
    (re.compile(r"\\times"), "×"),
    (re.compile(r"\\approx"), "≈"),
    (re.compile(r"\\%"), "%"),
    (re.compile(r"\\[\[\]()]|\$\$"), ""),
    (re.compile(r"\\[,;! ]"), " "),
]


def normalize_answer(draft: str) -> str:
    """Make model output consistent before the critic checks it.

    Some models cite with full-width brackets (【S1】) or write LaTeX despite instructions;
    the critic and the UI both expect plain "[S1]" markers and plain-text maths.
    """
    draft = _CITE_BRACKETS.sub(lambda m: "[" + re.sub(r"\s*[,，]\s*", ", ", m.group(1)) + "]", draft)
    if "\\" in draft or "$$" in draft:
        for pattern, repl in _LATEX_SUBS:
            draft = pattern.sub(repl, draft)
        draft = re.sub(r"[ \t]{2,}", " ", draft)
    return draft


def _next_id(sources: List[Dict[str, Any]], prefix: str) -> str:
    return f"{prefix}{sum(1 for s in sources if s['id'].startswith(prefix)) + 1}"


async def executor_node(state: AgentState, config: RunnableConfig = None) -> Dict[str, Any]:
    ctx = ToolContext(
        company_id=state["company_id"],
        company_name=state.get("company_name", ""),
        retriever=_cfg(config, "retriever"),
        db_session_factory=_cfg(config, "db_session_factory"),
        calc_vars={},
        owner_id=state.get("owner_id"),
    )
    tool_results: List[Dict[str, Any]] = []
    sources: List[Dict[str, Any]] = []
    seen_chunks: set = set()

    def add_chunk_sources(chunks: List[Dict[str, Any]]):
        for c in chunks:
            if c["chunk_id"] in seen_chunks:
                continue
            seen_chunks.add(c["chunk_id"])
            label = ", ".join(str(x) for x in (
                c.get("document") or "document", f"p.{c['page']}" if c.get("page") else None, c.get("section")
            ) if x)
            sources.append({
                "id": _next_id(sources, "S"), "kind": "chunk", "chunk_id": c["chunk_id"],
                "text": c["chunk_text"], "label": label, "score": c.get("score", 0.0),
            })

    # 1) Evidence-gathering tools, in plan order.
    calc_requests: List[str] = []
    for step in state.get("plan", []):
        name, inputs = step["tool"], step.get("inputs", {})
        if name == "CALCULATE":
            calc_requests.append(str(inputs.get("expression", "")))
            continue
        try:
            output = await execute_tool(name, inputs, ctx)
            tool_results.append({"tool": name, "inputs": inputs, "output": output, "status": "success"})
            if name == "LOOKUP":
                add_chunk_sources(output["chunks"])
            elif name == "COMPARE":
                add_chunk_sources(output["a"]["chunks"] + output["b"]["chunks"])
            elif name == "NEWS_SENTIMENT" and output.get("article_count"):
                sources.append({"id": _next_id(sources, "N"), "kind": "news",
                                "text": output["text"], "label": "Recent news sentiment"})
        except Exception as e:
            logger.warning(f"Tool {name} failed: {e}")
            tool_results.append({"tool": name, "inputs": inputs, "output": None, "status": "error", "error": str(e)})

    # 2) Calculations: the LLM writes arithmetic from retrieved numbers; we evaluate it safely.
    chunk_sources = [s for s in sources if s["kind"] == "chunk"]
    if calc_requests and chunk_sources:
        passages = "\n\n".join(f"[{s['id']}] {s['text'][:2500]}" for s in chunk_sources)
        try:
            raw, models_used = await _llm(state, config, "calc", [{"role": "user", "content": CALC_PROMPT.format(
                requests="\n".join(f"- {r}" for r in calc_requests), passages=passages)}], temperature=0.0)
            state = {**state, "models_used": models_used}
            for item in extract_json(raw, list)[:6]:
                expr, label = str(item.get("expression", "")), str(item.get("label", ""))
                try:
                    output = await execute_tool("CALCULATE", {"expression": expr}, ctx)
                    tool_results.append({"tool": "CALCULATE", "inputs": {"expression": expr, "label": label},
                                         "output": output, "status": "success"})
                    sources.append({
                        "id": _next_id(sources, "C"), "kind": "calc", "label": label or "calculation",
                        "text": f"{label}: {expr} = {output['result']:.6g}", "value": output["result"],
                    })
                except Exception as e:
                    tool_results.append({"tool": "CALCULATE", "inputs": {"expression": expr, "label": label},
                                         "output": None, "status": "error", "error": str(e)})
        except Exception as e:
            logger.warning(f"Calculation step failed: {e}")
            tool_results.append({"tool": "CALCULATE", "inputs": {"requests": calc_requests},
                                 "output": None, "status": "error", "error": str(e)})

    # 3) Draft the answer.
    if not sources:
        draft = (
            f"I couldn't find anything relevant in the documents uploaded for {ctx.company_name}. "
            "Check that the right documents are uploaded and finished processing, or rephrase the question."
        )
        return {"tool_results": tool_results, "sources": [], "draft_response": draft, "citations": [],
                "models_used": state.get("models_used") or {}}

    source_text = "\n\n".join(f"[{s['id']}] ({s['label']})\n{s['text']}" for s in sources)
    user_parts = [f"Question: {state.get('query', '')}"]
    if state.get("memory_context"):
        user_parts.append(f"Conversation so far (context only, not a source):\n{state['memory_context']}")
    if state.get("mode") == "research":
        user_parts.append(RESEARCH_INSTRUCTIONS)
    if state.get("critic_feedback") and state.get("repair_count", 0) > 0:
        user_parts.append(f"Your previous draft was rejected: {state['critic_feedback']}")
    user_parts.append(f"Sources:\n{source_text}")

    models_used = state.get("models_used") or {}
    try:
        draft, models_used = await _llm(state, config, "answer", [
            {"role": "system", "content": ANSWER_SYSTEM.format(company=ctx.company_name)},
            {"role": "user", "content": "\n\n".join(user_parts)},
        ], temperature=0.2)
        draft = normalize_answer(draft)
    except Exception as e:
        logger.error(f"Answer generation failed: {e}", exc_info=True)
        draft = f"Error: the model failed to generate an answer ({type(e).__name__}: {e})"

    return {
        "tool_results": tool_results,
        "sources": sources,
        "draft_response": draft.strip(),
        "citations": citations_from_draft(draft, sources),
        "models_used": models_used,
    }


_MARKER_RE = re.compile(r"\[((?:[SNC]\d+)(?:\s*,\s*[SNC]\d+)*)\]")


def cited_source_ids(draft: str) -> List[str]:
    ids: List[str] = []
    for group in _MARKER_RE.findall(draft or ""):
        for sid in re.split(r"\s*,\s*", group):
            if sid not in ids:
                ids.append(sid)
    return ids


def citations_from_draft(draft: str, sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id = {s["id"]: s for s in sources}
    out = []
    for sid in cited_source_ids(draft):
        s = by_id.get(sid)
        if s and s["kind"] == "chunk":
            out.append({"source_id": sid, "chunk_id": s["chunk_id"], "relevance_score": float(s.get("score", 0.0))})
    return out


# ============================================================================
# Critic
# ============================================================================

_NUM_RE = re.compile(r"(?<![\w.])\$?\(?(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\)?")
_SCALES = (1.0, 1e3, 1e-3, 1e6, 1e-6, 1e9, 1e-9, 100.0, 0.01)


def extract_numbers(text: str) -> List[float]:
    text = _MARKER_RE.sub(" ", text or "")
    out = []
    for m in _NUM_RE.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _is_trivial(n: float) -> bool:
    """Small integers (list items, counts) and years are not checked."""
    return float(n).is_integer() and (abs(n) <= 10 or 1900 <= n <= 2100)


def is_supported(n: float, source_numbers: List[float]) -> bool:
    """True if n matches a source number up to unit scaling (thousand/million/billion, %) and rounding."""
    for s in source_numbers:
        for scale in _SCALES:
            target = s * scale
            if target == 0:
                if n == 0:
                    return True
                continue
            if abs(n - target) <= max(abs(target) * 0.006, 0.006):
                return True
    return False


# Arithmetic the answer shows: "(142.6 - 98.4)", "44.2 / 98.4 * 100", "$142.6M − $98.4M".
_ARITH_RE = re.compile(r"[\d$(][\d\s.,$()+\-*/×÷−]*[+\-*/×÷−][\d\s.,$()+\-*/×÷−]*\d\)?")


_SCALING_CONSTANTS = {100.0, 1000.0}  # percentages and unit conversions


def derived_numbers(draft: str, supported: List[float]) -> List[float]:
    """Results of arithmetic written in the answer whose operands are all supported numbers.

    Lets an answer show its working (e.g. the intermediate 44.2 in (142.6 - 98.4) / 98.4)
    without being flagged, while numbers not derivable from the sources still are.
    """
    text = re.sub(r"(?<=\d)\s*(?:million|billion|thousand|[MBK])\b", "", draft or "", flags=re.I)
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-")
    candidates = set(_ARITH_RE.findall(text))
    for expr in list(candidates):  # also every parenthesized sub-expression
        candidates.update(re.findall(r"\(([^()]*[+\-*/][^()]*)\)", expr))
    out: List[float] = []
    for expr in candidates:
        operands = extract_numbers(expr)
        if len(operands) < 2 or not all(
            _is_trivial(abs(n)) or abs(n) in _SCALING_CONSTANTS or is_supported(abs(n), supported) for n in operands
        ):
            continue
        if expr.count("(") != expr.count(")"):
            expr = expr.strip("()")
        try:
            value = safe_eval(expr.replace("$", ""))
        except Exception:
            continue
        out.append(value)
        out.extend(n for n in operands if abs(n) in _SCALING_CONSTANTS)  # the "× 100" itself
    return out


def critic_node(state: AgentState) -> Dict[str, Any]:
    draft = state.get("draft_response", "")
    sources = state.get("sources", [])
    repair_count = state.get("repair_count", 0)

    if not sources:
        # Nothing retrieved: the "not found" message is the honest answer.
        return {"critic_verdict": "approved", "confidence_score": 0.2, "critic_feedback": None}
    if draft.startswith("Error:"):
        return {"critic_verdict": "approved", "confidence_score": 0.0, "critic_feedback": None}

    source_numbers = extract_numbers(" ".join(s["text"] for s in sources) + " " + state.get("query", ""))
    source_numbers += [s["value"] for s in sources if s.get("kind") == "calc" and "value" in s]
    source_numbers += derived_numbers(draft, source_numbers)
    unsupported = sorted({
        n for n in extract_numbers(draft) if not _is_trivial(n) and not is_supported(n, source_numbers)
    })

    cited = set(cited_source_ids(draft))
    bogus = sorted(cited - {s["id"] for s in sources})
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", draft) if len(s.split()) > 4]

    can_repair = repair_count < MAX_REPAIRS
    if unsupported and can_repair:
        shown = ", ".join(f"{n:g}" for n in unsupported[:8])
        return {
            "critic_verdict": "repair_numerical",
            "confidence_score": 0.0,
            "repair_count": repair_count + 1,
            "critic_feedback": f"These numbers are not in the sources or calculations: {shown}. "
                               "Only use numbers that appear in the sources.",
        }
    if (not cited or bogus) and can_repair:
        problem = f"it cites non-existent sources {bogus}" if bogus else "it has no [S#] citations"
        return {
            "critic_verdict": "repair_citation",
            "confidence_score": 0.0,
            "repair_count": repair_count + 1,
            "critic_feedback": f"The answer is not grounded: {problem}. Cite sources inline for every factual claim.",
        }

    if unsupported or not cited or bogus:
        confidence = 0.3  # repairs exhausted
    else:
        cited_sentences = sum(1 for s in sentences if _MARKER_RE.search(s))
        coverage = cited_sentences / len(sentences) if sentences else 1.0
        confidence = round(0.5 + 0.5 * min(coverage, 1.0), 3)
    return {"critic_verdict": "approved", "confidence_score": confidence, "critic_feedback": None}


def route_after_critic(state: AgentState) -> str:
    if state.get("critic_verdict") in ("repair_numerical", "repair_citation"):
        return "planner"
    return "memory_write"


# ============================================================================
# Memory
# ============================================================================

async def memory_retrieve_node(state: AgentState, config: RunnableConfig = None) -> Dict[str, Any]:
    factory = _cfg(config, "db_session_factory")
    try:
        async with factory() as db:
            return {"memory_context": await MemorySystem().retrieve(db=db, session_id=state["session_id"])}
    except Exception as e:
        logger.error(f"memory_retrieve failed: {e}")
        return {"memory_context": ""}


async def memory_write_node(state: AgentState, config: RunnableConfig = None) -> Dict[str, Any]:
    from app.crud import count_raw_turns

    factory = _cfg(config, "db_session_factory")
    turn = state.get("turn_count", 0)
    try:
        async with factory() as db:
            turn = await count_raw_turns(db, state["session_id"]) + 1
            await MemorySystem().write(
                db=db, session_id=state["session_id"], turn_num=turn,
                query=state.get("query", ""), response=state.get("draft_response", ""),
            )
            await db.commit()
    except Exception as e:
        logger.error(f"memory_write failed: {e}")
    return {"turn_count": turn}


async def memory_summarizer_node(state: AgentState, config: RunnableConfig = None) -> Dict[str, Any]:
    factory = _cfg(config, "db_session_factory")
    try:
        async with factory() as db:
            await MemorySystem(llm_router=_cfg(config, "llm_router")).summarize(
                db=db, session_id=state["session_id"], model=state.get("model_override"),
            )
            await db.commit()
    except Exception as e:
        logger.error(f"memory_summarizer failed: {e}")
    return {}


def route_after_memory_write(state: AgentState) -> str:
    from app.config import settings

    interval = settings.memory_summarization_interval if settings else 5
    turn = state.get("turn_count", 0)
    return "memory_summarizer" if turn and turn % interval == 0 else "end"


# ============================================================================
# Graph
# ============================================================================

def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("refusal_guard", refusal_guard_node)
    graph.add_node("memory_retrieve", memory_retrieve_node)
    graph.add_node("planner", planner_node)
    graph.add_node("executor", executor_node)
    graph.add_node("critic", critic_node)
    graph.add_node("memory_write", memory_write_node)
    graph.add_node("memory_summarizer", memory_summarizer_node)

    graph.add_edge(START, "refusal_guard")
    graph.add_conditional_edges("refusal_guard", route_after_guard, {"memory_retrieve": "memory_retrieve", "end": END})
    graph.add_edge("memory_retrieve", "planner")
    graph.add_edge("planner", "executor")
    graph.add_edge("executor", "critic")
    graph.add_conditional_edges("critic", route_after_critic, {"planner": "planner", "memory_write": "memory_write"})
    graph.add_conditional_edges("memory_write", route_after_memory_write,
                                {"memory_summarizer": "memory_summarizer", "end": END})
    graph.add_edge("memory_summarizer", END)
    return graph.compile()


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_agent_graph()
    return _GRAPH


async def run_agent_pipeline(
    *,
    query: str,
    session_id: str,
    company_id: int,
    company_name: str,
    db: Any,
    retriever: Any,
    db_session_factory: Any,
    llm_router: Any,
    model_override: Optional[str] = None,
    owner_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the agent, persist query/response/citations/log, and return the result.

    Models are chosen per task by the router (see config.TASK_TIERS); `model_override`
    puts one alias first in every chain (for debugging and comparisons).
    """
    from app import crud
    from app.logging import structured_logger

    start = time.time()
    initial: AgentState = {
        "query": query,
        "session_id": session_id,
        "model_override": model_override,
        "models_used": {},
        "company_id": company_id,
        "company_name": company_name,
        "owner_id": owner_id,
        "repair_count": 0,
        "turn_count": 0,
        "refusal": False,
        "refusal_reason": None,
        "mode": "qa",
    }
    config: RunnableConfig = {
        "configurable": {
            "retriever": retriever,
            "db_session_factory": db_session_factory,
            "llm_router": llm_router,
        },
        "recursion_limit": 40,
    }

    try:
        final = await get_graph().ainvoke(initial, config)
    except Exception as e:
        logger.error(f"Agent pipeline failed: {e}", exc_info=True)
        return {
            "model": None, "models_used": {},
            "response_text": f"Error: agent pipeline failed - {e}",
            "confidence_score": 0.0, "refusal_flag": False, "refusal_reason": None,
            "mode": "qa", "citations": [], "repair_count": 0,
            "latency_ms": int((time.time() - start) * 1000),
            "agent_trace": {"plan": [], "tool_results": [], "critic_verdict": "error", "error": str(e)},
        }

    latency_ms = int((time.time() - start) * 1000)
    response_text = final.get("draft_response", "")
    if final.get("mode") == "research" and not final.get("refusal") and not response_text.startswith("Error:"):
        response_text = f"{response_text}\n\n_{DISCLAIMER}_"

    citations = final.get("citations", [])
    models_used = final.get("models_used") or {}
    model_used = models_used.get("answer") or model_override or ("none" if final.get("refusal") else "unknown")
    result = {
        "model": model_used,
        "models_used": models_used,
        "response_text": response_text,
        "confidence_score": final.get("confidence_score", 0.0),
        "refusal_flag": final.get("refusal", False),
        "refusal_reason": final.get("refusal_reason"),
        "mode": final.get("mode", "qa"),
        "citations": citations,
        "repair_count": final.get("repair_count", 0),
        "latency_ms": latency_ms,
        "agent_trace": {
            "plan": final.get("plan", []),
            "tool_results": final.get("tool_results", []),
            "critic_verdict": final.get("critic_verdict", "unknown"),
            "critic_feedback": final.get("critic_feedback"),
            "sources": [{k: v for k, v in s.items() if k != "text"} for s in final.get("sources", [])],
        },
    }

    try:
        query_row = await crud.create_query(db=db, session_id=session_id, query_text=query,
                                            model_used=model_used, company_id=company_id)
        response_row = await crud.create_response(
            db=db, query_id=query_row.id, response_text=response_text, model_used=model_used,
            confidence_score=result["confidence_score"], latency_ms=latency_ms,
            refusal_flag=result["refusal_flag"], refusal_reason=result["refusal_reason"],
            repair_count=result["repair_count"],
        )
        for c in citations:
            await crud.create_citation(db=db, response_id=response_row.id,
                                       chunk_id=c["chunk_id"], relevance_score=c.get("relevance_score", 0.0))
        await structured_logger.log_request(
            db=db, session_id=session_id, query_id=query_row.id, query_text=query, model_used=model_used,
            plan=result["agent_trace"]["plan"], tool_results=result["agent_trace"]["tool_results"],
            chunk_ids=[c["chunk_id"] for c in citations], refusal_decision=result["refusal_flag"],
            critic_verdict=result["agent_trace"]["critic_verdict"], repair_count=result["repair_count"],
            total_latency_ms=latency_ms, refusal_reason=result["refusal_reason"],
            confidence_score=result["confidence_score"], draft_response=response_text,
        )
        await db.commit()
    except Exception as e:
        logger.error(f"Failed to persist query results: {e}", exc_info=True)
        await db.rollback()

    return result
