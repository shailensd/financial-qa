import pytest

from app.agent.tools import get_available_tools, normalize_inputs, safe_eval, validate_tool_inputs


class TestSafeEval:
    @pytest.mark.parametrize("expr,expected", [
        ("1 + 2 * 3", 7.0),
        ("(142.6 - 98.4) / 98.4 * 100", (142.6 - 98.4) / 98.4 * 100),
        ("$1,234 + 766", 2000.0),
        ("50%", 0.5),
        ("avg(1, 2, 3)", 2.0),
        ("-3 ** 2", -9.0),
        ("round(2.345, 2)", 2.35),
    ])
    def test_arithmetic(self, expr, expected):
        assert safe_eval(expr) == pytest.approx(expected)

    def test_variables(self):
        assert safe_eval("revenue_2024 - revenue_2023", {"revenue_2024": 10.0, "revenue_2023": 4.0}) == 6.0

    @pytest.mark.parametrize("expr", [
        "__import__('os').system('echo hi')",
        "().__class__.__bases__[0].__subclasses__()",
        "open('/etc/passwd')",
        "[x for x in range(10)]",
        "lambda: 1",
        "a.b",
        "'abc' * 3",
        "2 ** 1000",
        "unknown_var + 1",
        "1 / 0",
    ])
    def test_rejects_unsafe_or_invalid(self, expr):
        with pytest.raises(ValueError):
            safe_eval(expr)


class TestInputs:
    def test_legacy_lookup_inputs_are_normalized(self):
        assert normalize_inputs("LOOKUP", {"entity": "Acme", "attribute": "revenue 2024"}) == {"query": "Acme revenue 2024"}

    def test_legacy_compare_inputs_are_normalized(self):
        out = normalize_inputs("COMPARE", {"entity1": "Acme", "period1": "2023", "entity2": "Acme", "period2": "2024"})
        assert out == {"topic": "", "a": "Acme 2023", "b": "Acme 2024"}

    def test_news_inputs_dropped(self):
        assert normalize_inputs("NEWS_SENTIMENT", {"company": "Acme"}) == {}

    def test_validation(self):
        validate_tool_inputs("LOOKUP", {"query": "revenue"})
        with pytest.raises(ValueError):
            validate_tool_inputs("LOOKUP", {"query": "  "})
        with pytest.raises(ValueError):
            validate_tool_inputs("LOOKUP", {"query": "x", "extra": 1})
        with pytest.raises(ValueError):
            validate_tool_inputs("NOPE", {})


class TestFiring:
    def test_lookup_always(self):
        assert get_available_tools("Who is the CEO?") == ["LOOKUP"]

    def test_calculate_on_numeric_questions(self):
        assert "CALCULATE" in get_available_tools("What was revenue growth?")

    def test_compare_on_two_periods_or_comparison_words(self):
        assert "COMPARE" in get_available_tools("Gross margin in 2023 and 2024")
        assert "COMPARE" in get_available_tools("Compare Acme versus Beta")

    def test_news_on_keywords_or_research_mode(self):
        assert "NEWS_SENTIMENT" in get_available_tools("What is the recent news?")
        assert "NEWS_SENTIMENT" in get_available_tools("Tell me about the company", mode="research")
        assert "NEWS_SENTIMENT" not in get_available_tools("Who is the CEO?")
