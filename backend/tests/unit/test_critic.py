from app.agent.pipeline import (
    citations_from_draft,
    cited_source_ids,
    critic_node,
    extract_numbers,
    is_supported,
    route_after_critic,
)


SOURCES = [
    {"id": "S1", "kind": "chunk", "chunk_id": 11, "score": 0.03,
     "text": "Total revenue was $142.6 million in 2024 compared to $98.4 million in 2023."},
    {"id": "S2", "kind": "chunk", "chunk_id": 12, "score": 0.02,
     "text": "Our net loss was $84,200 thousand in 2024."},
    {"id": "C1", "kind": "calc", "label": "revenue growth %", "value": 44.918699,
     "text": "revenue growth %: (142.6-98.4)/98.4*100 = 44.9187"},
]


def state(draft, repair_count=0, sources=SOURCES):
    return {"draft_response": draft, "sources": sources, "repair_count": repair_count, "query": "revenue growth"}


def test_grounded_answer_is_approved_with_high_confidence():
    draft = "Revenue grew from $98.4 million in 2023 to $142.6 million in 2024 [S1], an increase of 44.9% [C1]."
    out = critic_node(state(draft))
    assert out["critic_verdict"] == "approved"
    assert out["confidence_score"] == 1.0


def test_unit_conversion_and_rounding_are_accepted():
    # $84,200 thousand == $84.2 million; 44.918699 rounds to 45%
    draft = "The net loss was $84.2 million in 2024 [S2]. Revenue grew about 45% [C1]."
    assert critic_node(state(draft))["critic_verdict"] == "approved"


def test_invented_number_triggers_numerical_repair():
    out = critic_node(state("Revenue was $150.0 million in 2024 [S1]."))
    assert out["critic_verdict"] == "repair_numerical"
    assert out["repair_count"] == 1
    assert "150" in out["critic_feedback"]
    assert route_after_critic(out) == "planner"


def test_missing_citations_trigger_citation_repair():
    out = critic_node(state("Revenue was $142.6 million in 2024."))
    assert out["critic_verdict"] == "repair_citation"


def test_bogus_source_ids_trigger_citation_repair():
    out = critic_node(state("Revenue was $142.6 million in 2024 [S9]."))
    assert out["critic_verdict"] == "repair_citation"
    assert "S9" in out["critic_feedback"]


def test_after_max_repairs_approves_with_low_confidence():
    out = critic_node(state("Revenue was $999 million [S1].", repair_count=2))
    assert out["critic_verdict"] == "approved"
    assert out["confidence_score"] == 0.3
    assert route_after_critic(out) == "memory_write"


def test_years_and_small_counts_are_not_checked():
    draft = "In 2024 the company listed 3 main risks [S1]."
    assert critic_node(state(draft))["critic_verdict"] == "approved"


def test_no_sources_is_approved_as_not_found():
    out = critic_node(state("I couldn't find anything.", sources=[]))
    assert out["critic_verdict"] == "approved"
    assert out["confidence_score"] == 0.2


def test_citation_helpers():
    draft = "A [S1]. B [S2, C1]. C [S1][N1]."
    assert cited_source_ids(draft) == ["S1", "S2", "C1", "N1"]
    cits = citations_from_draft(draft, SOURCES)
    assert [c["chunk_id"] for c in cits] == [11, 12]  # only document chunks become citations


def test_number_extraction_ignores_citation_markers():
    assert extract_numbers("Revenue $1,234.5 [S12] and (56) and 7%") == [1234.5, 56.0, 7.0]
    assert is_supported(1.2345, [1234.5])  # thousands -> millions
    assert not is_supported(1300, [1234.5])


# ── Answer normalization (seen with real models: gpt-oss full-width cites, LaTeX maths) ──

from app.agent.pipeline import normalize_answer  # noqa: E402


def test_normalize_full_width_citations():
    out = normalize_answer("Revenue was $142.6 million【S1】 and grew【S1，C1】 per ［N2］.")
    assert out == "Revenue was $142.6 million[S1] and grew[S1, C1] per [N2]."
    assert cited_source_ids(out) == ["S1", "C1", "N2"]


def test_normalize_latex_to_plain_text():
    out = normalize_answer("\\[\n\\text{Growth} = \\frac{142.6 - 98.4}{98.4} \\times 100 \\approx 44.9\\%\n\\]")
    assert out.strip() == "Growth = (142.6 - 98.4) / (98.4) × 100 ≈ 44.9%"


def test_normalize_leaves_plain_answers_alone():
    text = "Revenue grew 44.9% [S1][C1].\n\n- Risk: concentration [S2]"
    assert normalize_answer(text) == text


# ── Shown working: arithmetic over supported numbers is accepted ──

from app.agent.pipeline import derived_numbers  # noqa: E402


def test_derived_numbers_accepts_shown_working():
    src = [142.6, 98.4]
    draft = "Growth = (142.6 - 98.4) / 98.4 × 100 = 44.9% and ($142.6 million − $98.4 million) = $44.2 million"
    derived = derived_numbers(draft, src)
    assert any(abs(x - 44.2) < 1e-9 for x in derived)
    assert any(abs(x - 44.9187) < 1e-3 for x in derived)


def test_derived_numbers_ignores_arithmetic_on_unsupported_operands():
    assert derived_numbers("(500 - 98.4) = 401.6", [98.4]) == []


def test_critic_approves_answer_that_shows_its_working():
    state = {
        "query": "What was revenue growth?",
        "sources": [{"id": "S1", "kind": "chunk", "text": "Revenue was $142.6 million in 2024 and $98.4 million in 2023."}],
        "draft_response": "Revenue rose from $98.4 million to $142.6 million [S1]. "
                          "Growth = (142.6 - 98.4) / 98.4 × 100 = 44.2 / 98.4 × 100 ≈ 44.9% [S1].",
        "repair_count": 0,
    }
    result = critic_node(state)
    assert result["critic_verdict"] == "approved"
    assert result["confidence_score"] >= 0.5
