import pytest

from agentsan.detector import key, races


def s(i, agent, t, r=(), w=(), links=(), sync=None):
    return {"id": i, "agent": agent, "op": i, "start": t, "reads": list(r), "writes": list(w), "links": list(links), "sync": sync}


def test_same_agent_is_ordered():
    assert races([s("a", "P", 1, w="x"), s("b", "P", 2, w="x")]) == []


@pytest.mark.parametrize("r1,w1,r2,w2,kind", [("", "x", "", "x", "WW"), ("x", "", "", "x", "RW"), ("", "x", "x", "", "WR")])
def test_unordered_conflicts_are_reported(r1, w1, r2, w2, kind):
    got = races([s("a", "P", 1, r1, w1), s("b", "Q", 2, r2, w2)])
    assert [(p["kind"], p["first"], p["second"]) for p in got] == [(kind, "P/a#1", "Q/b#1")]


def test_read_read_and_different_resources_are_fine():
    assert races([s("a", "P", 1, r="x"), s("b", "Q", 2, r="x")]) == []
    assert races([s("a", "P", 1, w="x"), s("b", "Q", 2, w="y")]) == []


def test_message_link_removes_the_report():
    assert races([s("a", "P", 1, w="x"), s("b", "Q", 2, w="x", links=["a"])]) == []


def test_link_to_a_later_event_covers_earlier_ones_but_not_the_reverse():
    a, a2 = s("a", "P", 1, w="x"), s("a2", "P", 2)
    assert races([a, a2, s("b", "Q", 3, w="x", links=["a2"])]) == []
    assert len(races([s("a0", "P", 1), s("a", "P", 2, w="x"), s("b", "Q", 3, w="x", links=["a0"])])) == 1


def test_transitive_order_across_three_agents():
    assert races([s("a", "P", 1, w="x"), s("m", "Q", 2, links=["a"]), s("b", "R", 3, w="x", links=["m"])]) == []


def test_optimistic_reads_are_not_reported():
    assert races([s("a", "P", 1, r="x", sync="optimistic"), s("b", "Q", 2, w="x")]) == []


def test_occurrences_are_numbered_per_agent():
    k = key([s("w", "P", 1), {**s("w", "P", 2), "id": "w2"}, {**s("w", "Q", 3), "id": "w3"}])
    assert sorted(k.values()) == ["P/w#1", "P/w#2", "Q/w#1"]
