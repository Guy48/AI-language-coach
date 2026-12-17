"""Choosing a topic without a model."""

from coach.agents.make import plan_by_rule


def test_choosing_a_topic_by_rule():
    topics = [
        {"key": key, "title": key, "level": level}
        for key, level in (("a", "A1"), ("b", "A1"), ("c", "B1"))
    ]

    def choose(level: str, recent: list[str], weak: list[str]) -> str:
        spots = [{"key": key, "title": key} for key in weak]
        return plan_by_rule({"level": level, "weak_grammar": spots}, topics, recent).focus

    assert choose("A1", recent=[], weak=[]) == "a"
    assert choose("A1", recent=["a"], weak=[]) == "b"
    assert choose("B1", recent=[], weak=[]) == "c"
    assert choose("A1", recent=["c"], weak=["c"]) == "c"


def test_without_topics_there_is_a_theme():
    plan = plan_by_rule({"level": "A1", "weak_grammar": []}, topics=[], recent=[])
    assert plan.focus == "a normal day"
