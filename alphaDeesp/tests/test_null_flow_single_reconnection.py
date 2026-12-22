"""Tests for ``single_reconnection_paths`` (default ``True``) in the null-flow path search.

The Dijkstra search keeps one path per (source, target) pair and an open line
costs a hop like any other. On the graph below it threads the pocket P - Q6 -
Q4 - H through the two open lines S-P and H-T (5 hops), while the in-service
corridor S - C - P closes the same loop through H-T alone, one hop further.
Reconnecting either open line alone completes no loop along the 5-hop path;
reconnecting H-T does close the loop S - C - P - Q6 - Q4 - H - T.

    S --open_SP-- P --PQ-- Q6 ==TQ1 / TQ_open== Q4 --QH-- H --open_HT-- T
     \\            /
      corr1 - C - corr2
"""

import networkx as nx

from alphaDeesp.tests.graphs_test_helpers import DetectEdgesHelperHost

OPEN_LINES = {"open_SP", "TQ_open", "open_HT"}
POCKET = [
    ("S", "P", "open_SP"), ("P", "Q6", "PQ"), ("Q6", "Q4", "TQ1"),
    ("Q6", "Q4", "TQ_open"), ("Q4", "H", "QH"), ("H", "T", "open_HT"),
]
CORRIDOR = [("S", "C", "corr1"), ("C", "P", "corr2")]


def _gray_component(lines):
    """Gray component as the search sees it: null-flow edges doubled both ways."""
    g = nx.MultiDiGraph()
    for u, v, name in lines:
        g.add_edge(u, v, color="gray", capacity=0., name=name)
        g.add_edge(v, u, color="gray", capacity=0., name=name)
    return g


def _kept_lines(lines, **kwargs):
    g_c = _gray_component(lines)
    edges_of_interest = {e for e in g_c.edges(keys=True) if g_c.edges[e]["name"] in OPEN_LINES}
    rec, _ = DetectEdgesHelperHost().detect_edges_to_keep(
        g_c, {"S"}, {"T"}, edges_of_interest, **kwargs)
    return {g_c.edges[e]["name"] for e in rec}


class TestSingleReconnectionPaths:

    def test_disabled_keeps_the_shortest_path_through_both_open_lines(self):
        kept = _kept_lines(POCKET + CORRIDOR, single_reconnection_paths=False)
        assert {"open_SP", "open_HT"} <= kept
        assert not kept & {"corr1", "corr2"}

    def test_path_rerouted_through_the_in_service_corridor_by_default(self):
        kept = _kept_lines(POCKET + CORRIDOR)
        assert kept == {"corr1", "corr2", "PQ", "TQ1", "TQ_open", "QH", "open_HT"}
        # open_SP only closes the local loop S - P - C: no longer kept.
        assert "open_SP" not in kept

    def test_genuine_pair_is_kept_as_is(self):
        # Without the corridor, both open lines are needed to close the loop.
        assert _kept_lines(POCKET) == _kept_lines(POCKET, single_reconnection_paths=False)

    def test_rerouted_path_must_fit_the_length_budget(self):
        long_corridor = [("S", "C1", "c1"), ("C1", "C2", "c2"),
                         ("C2", "C3", "c3"), ("C3", "P", "c4")]
        # Through the long corridor the path has 9 nodes, beyond the default 7.
        assert (_kept_lines(POCKET + long_corridor)
                == _kept_lines(POCKET + long_corridor, single_reconnection_paths=False))
        kept = _kept_lines(POCKET + long_corridor, max_null_flow_path_length=9)
        assert "open_SP" not in kept and {"c1", "c4", "open_HT"} <= kept

    def test_rerouting_follows_edge_directions(self):
        # A corridor line carrying a report keeps its flow direction (it is not
        # doubled): it cannot be walked against it, as in the Dijkstra search.
        g_c = _gray_component(POCKET + [("S", "C", "corr1")])
        g_c.add_edge("P", "C", color="gray", capacity=2., name="corr2")
        edges_of_interest = {e for e in g_c.edges(keys=True) if g_c.edges[e]["name"] in OPEN_LINES}
        rec, _ = DetectEdgesHelperHost().detect_edges_to_keep(
            g_c, {"S"}, {"T"}, edges_of_interest)
        assert "open_SP" in {g_c.edges[e]["name"] for e in rec}

    def test_no_change_when_no_path_crosses_two_open_lines(self):
        lines = [("S", "A", "sa"), ("A", "B", "open_AB"), ("B", "T", "bt")]
        g_c = _gray_component(lines)
        edges_of_interest = {e for e in g_c.edges(keys=True) if g_c.edges[e]["name"] == "open_AB"}
        host = DetectEdgesHelperHost()
        disabled = host.detect_edges_to_keep(
            g_c.copy(), {"S"}, {"T"}, edges_of_interest, single_reconnection_paths=False)
        assert host.detect_edges_to_keep(g_c.copy(), {"S"}, {"T"}, edges_of_interest) == disabled


class TestClosedLinePath:

    def test_shortest_path_over_lines_in_service(self):
        g = _gray_component(POCKET + CORRIDOR)
        find = DetectEdgesHelperHost._closed_line_path
        assert find(g, "S", "Q4", OPEN_LINES, set(), 7) == ["S", "C", "P", "Q6", "Q4"]
        # Q6 -> Q4 stays usable through TQ1 although TQ_open is open.
        assert find(g, "Q6", "Q4", OPEN_LINES, set(), 2) == ["Q6", "Q4"]

    def test_forbidden_nodes_and_node_budget(self):
        g = _gray_component(POCKET + CORRIDOR)
        find = DetectEdgesHelperHost._closed_line_path
        assert find(g, "S", "P", OPEN_LINES, {"C"}, 7) is None
        assert find(g, "S", "Q4", OPEN_LINES, set(), 4) is None
        assert find(g, "S", "S", OPEN_LINES, set(), 1) == ["S"]


def _loop_lines(lines, open_lines=OPEN_LINES, sources=("S",), targets=("T",)):
    g_c = _gray_component(lines)
    edges_of_interest = {e for e in g_c.edges(keys=True) if g_c.edges[e]["name"] in open_lines}
    loop_lines = {}
    DetectEdgesHelperHost().detect_edges_to_keep(
        g_c, set(sources), set(targets), edges_of_interest, loop_lines=loop_lines)
    return loop_lines


class TestReconnectionLoops:
    """``loop_lines``: every line of a kept path -> the open lines it was kept for."""

    def test_lines_of_the_rerouted_path_name_the_line_cutting_it(self):
        # TQ_open runs beside TQ1, in service: it does not cut the path.
        assert _loop_lines(POCKET + CORRIDOR) == {
            name: {"open_HT"}
            for name in ("corr1", "corr2", "PQ", "TQ1", "TQ_open", "QH", "open_HT")}

    def test_a_path_only_two_reconnections_close_names_both(self):
        assert _loop_lines(POCKET) == {
            name: {"open_SP", "open_HT"}
            for name in ("open_SP", "PQ", "TQ1", "TQ_open", "QH", "open_HT")}

    def test_a_line_on_two_paths_names_both_open_lines(self):
        lines = [("S", "M", "sm"), ("M", "T1", "open_1"), ("M", "T2", "open_2")]
        loop_lines = _loop_lines(lines, {"open_1", "open_2"}, targets=("T1", "T2"))
        assert loop_lines == {
            "sm": {"open_1", "open_2"}, "open_1": {"open_1"}, "open_2": {"open_2"}}

    def test_open_line_beside_a_line_in_service_names_itself(self):
        # Nothing cuts this path: it is kept for at_open, which it carries.
        lines = [("S", "A", "sa"), ("A", "T", "at"), ("A", "T", "at_open")]
        assert _loop_lines(lines, {"at_open"}) == {
            name: {"at_open"} for name in ("sa", "at", "at_open")}
