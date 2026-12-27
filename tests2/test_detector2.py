import pytest

from agentsan2.detector import findings
from agentsan2.rules import judge


def s(i, agent, t, r=(), w=(), links=(), **kw):
    return {"id": i, "agent": agent, "op": i, "start": t, "reads": list(r), "writes": list(w), "links": list(links), "version_links": [], **kw}


def kinds(spans):
    return [p["finding"] for p in findings(spans)]


def test_plain_conflicts_are_races_and_messages_remove_them():
    assert kinds([s("a", "P", 1, w="x"), s("b", "Q", 2, r="x")]) == ["race"]
    assert kinds([s("a", "P", 1, w="x"), s("b", "Q", 2, r="x", links=["a"])]) == []
    assert kinds([s("a", "P", 1, r="x"), s("b", "Q", 2, r="x")]) == []


def test_required_order_is_transitive():
    assert kinds([s("a", "P", 1, w="x"), s("m", "Q", 2, links=["a"]), s("b", "R", 3, w="x", links=["m"])]) == []


def test_a_version_link_is_not_an_order():
    a, b = s("a", "P", 1, w="x", checked=True), s("b", "Q", 2, w="x", checked=True, version_links=["a"])
    assert kinds([a, b]) == ["order"]


def test_a_read_is_protected_only_by_a_later_checked_write_to_the_same_resource():
    w = s("w", "Q", 1, w="x", checked=True)
    assert set(kinds([w, s("r", "P", 2, r="x"), s("w2", "P", 3, w="x", checked=True)])) == {"order"}
    assert kinds([w, s("r", "P", 2, r="x"), s("w2", "P", 3, w="y", checked=True)]) == ["race"]


def test_two_atomic_appends_do_not_conflict_but_a_reader_does():
    assert kinds([s("a", "P", 1, w="x", atomic=True), s("b", "Q", 2, w="x", atomic=True)]) == []
    assert kinds([s("a", "P", 1, w="x", atomic=True), s("b", "Q", 2, r="x")]) == ["race"]


@pytest.mark.parametrize("kind,n", [("limit", 1), ("exclusive", 1), ("precedes", 1), ("complete", 0)])
def test_rules_decide_whether_order_matters(kind, n):
    f = findings([s("a", "P", 1, w="x", checked=True), s("b", "Q", 2, w="x", checked=True)])
    assert len(judge(f, [{"id": "r", "kind": kind, "resources": ["x"]}])) == n
    assert judge(f, []) == []
