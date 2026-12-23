"""Unit tests for :mod:`alphaDeesp.core.graphs.null_flow` and for the
null-flow-line helpers on :class:`OverFlowGraph`."""

import os
import random
import subprocess
import sys

import networkx as nx
import pytest

from alphaDeesp.core.graphsAndPaths import (
    OverFlowGraph,
    add_double_edges_null_redispatch,
    remove_unused_added_double_edge,
)
from alphaDeesp.core.graphs.null_flow_graph import RECONNECTION_LOOPS_ATTR
from alphaDeesp.tests.graphs_test_helpers import (
    FakeOverFlowGraph,
    NullFlowHelperHost,
    make_linear_multidigraph,
)


# ──────────────────────────────────────────────────────────────────────
# add_double_edges_null_redispatch
# ──────────────────────────────────────────────────────────────────────

class TestAddDoubleEdgesNullRedispatch:

    def test_doubles_gray_zero_capacity(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="line_AB")
        edges_to_double, edges_added = add_double_edges_null_redispatch(g)

        assert "line_AB" in edges_to_double
        assert "line_AB" in edges_added
        assert g.has_edge("B", "A")

    def test_does_not_double_nonzero_capacity(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=5., name="line_AB")
        edges_to_double, _ = add_double_edges_null_redispatch(g)
        assert len(edges_to_double) == 0
        assert not g.has_edge("B", "A")

    def test_does_not_double_non_gray(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="blue", capacity=0., name="line_AB")
        edges_to_double, _ = add_double_edges_null_redispatch(g)
        assert len(edges_to_double) == 0

    def test_with_different_color_init(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="blue", capacity=0., name="line_AB")
        edges_to_double, _ = add_double_edges_null_redispatch(g, color_init="blue")
        assert "line_AB" in edges_to_double
        assert g.has_edge("B", "A")

    def test_preserves_edge_attributes(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="line_AB", style="dashed")
        _, edges_added = add_double_edges_null_redispatch(g)

        attrs = g.edges[edges_added["line_AB"]]
        assert attrs["name"] == "line_AB"
        assert attrs["color"] == "gray"
        assert attrs["capacity"] == 0.
        assert attrs["style"] == "dashed"

    def test_multiple_qualifying_edges(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="l1")
        g.add_edge("C", "D", color="gray", capacity=0., name="l2")
        g.add_edge("E", "F", color="gray", capacity=5., name="l3")  # not doubled
        edges_to_double, _ = add_double_edges_null_redispatch(g)
        assert len(edges_to_double) == 2
        assert "l1" in edges_to_double and "l2" in edges_to_double
        assert "l3" not in edges_to_double

    def test_only_no_dir_flag(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="l1", dir="none")
        g.add_edge("C", "D", color="gray", capacity=0., name="l2")  # no dir
        edges_to_double, _ = add_double_edges_null_redispatch(g, only_no_dir=True)
        assert "l1" in edges_to_double
        assert "l2" not in edges_to_double

    def test_empty_graph(self):
        edges_to_double, edges_added = add_double_edges_null_redispatch(nx.MultiDiGraph())
        assert len(edges_to_double) == 0
        assert len(edges_added) == 0

    def test_only_between_the_given_nodes(self):
        g = make_linear_multidigraph()
        edges_to_double, edges_added = add_double_edges_null_redispatch(g, nodes={1, 2, 3})
        assert edges_to_double == {"e1": (1, 2, 0), "e2": (2, 3, 0)}
        assert edges_added == {"e1": (2, 1, 0), "e2": (3, 2, 0)}
        assert not g.has_edge(4, 3)


# ──────────────────────────────────────────────────────────────────────
# remove_unused_added_double_edge
# ──────────────────────────────────────────────────────────────────────

class TestRemoveUnusedAddedDoubleEdge:

    def test_removes_unused_double_edges(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="l1")
        g.add_edge("C", "D", color="gray", capacity=0., name="l2")
        edges_to_double, edges_added = add_double_edges_null_redispatch(g)

        g = remove_unused_added_double_edge(g, set(), edges_to_double, edges_added)

        assert not g.has_edge("B", "A")
        assert not g.has_edge("D", "C")
        assert g.has_edge("A", "B")
        assert g.has_edge("C", "D")

    def test_keeps_recolored_double_edges(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="l1")
        edges_to_double, edges_added = add_double_edges_null_redispatch(g)

        added_edge = edges_added["l1"]
        g.edges[added_edge]["color"] = "blue"

        g = remove_unused_added_double_edge(g, {added_edge}, edges_to_double, edges_added)

        assert g.has_edge("B", "A")  # recoloured — kept
        assert not g.has_edge("A", "B")  # original gray replaced

    def test_empty_edges_to_keep(self):
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="gray", capacity=0., name="l1")
        edges_to_double, edges_added = add_double_edges_null_redispatch(g)
        initial = g.number_of_edges()

        g = remove_unused_added_double_edge(g, set(), edges_to_double, edges_added)
        assert g.number_of_edges() == initial - len(edges_to_double)


# ──────────────────────────────────────────────────────────────────────
# _setup_null_flow_styles
# ──────────────────────────────────────────────────────────────────────

class TestSetupNullFlowStyles:

    def test_sets_dotted_for_non_reconnectable(self):
        obj = FakeOverFlowGraph()
        obj.g.add_edge("A", "B", color="gray", capacity=0., name="nr_line", style="solid")
        obj.g.add_edge("C", "D", color="gray", capacity=0., name="re_line", style="solid")

        obj._setup_null_flow_styles = OverFlowGraph._setup_null_flow_styles.__get__(obj)
        obj._setup_null_flow_styles(["re_line"], ["nr_line"])

        edge_nr = ("A", "B", 0)
        assert obj.g.edges[edge_nr]["style"] == "dotted"
        assert obj.g.edges[edge_nr].get("dir") == "none"

        edge_re = ("C", "D", 0)
        assert obj.g.edges[edge_re]["style"] == "dashed"

    def test_returns_combined_lines(self):
        obj = FakeOverFlowGraph()
        obj.g.add_edge("A", "B", color="gray", capacity=0., name="line1")
        obj.g.add_edge("C", "D", color="gray", capacity=0., name="line2")

        obj._setup_null_flow_styles = OverFlowGraph._setup_null_flow_styles.__get__(obj)
        result = obj._setup_null_flow_styles(["line1"], ["line2"])

        assert "line1" in result
        assert "line2" in result


# ──────────────────────────────────────────────────────────────────────
# Null-flow helper methods used by add_relevant_null_flow_lines
# ──────────────────────────────────────────────────────────────────────

class TestNullFlowHelpers:

    def test_prepare_edge_sets_keeps_connex_lines(self):
        obj = NullFlowHelperHost()
        obj.g = nx.MultiDiGraph()
        obj.g.add_edge("A", "B", color="coral", capacity=1., name="coloured_line")
        obj.g.add_edge("B", "C", color="gray", capacity=0., name="connex_line")
        obj.g.add_edge("X", "Y", color="gray", capacity=0., name="far_line")

        sets = obj._prepare_null_flow_edge_sets(["connex_line", "far_line"], [])
        considered_names = {obj.g.edges[e]["name"]
                            for e in sets["edges_non_connected_lines_to_consider"]}
        assert "connex_line" in considered_names
        assert "far_line" not in considered_names

    def test_build_gray_components_drops_coloured_edges(self):
        obj = NullFlowHelperHost()
        obj.g = nx.MultiDiGraph()
        obj.g.add_edge("C", "B", color="coral", capacity=1., name="red")
        obj.g.add_edge("C", "D", color="gray", capacity=0., name="gray_line1")
        obj.g.add_edge("D", "E", color="gray", capacity=0., name="gray_line2")
        obj.g.add_edge("E", "F", color="gray", capacity=0., name="beyond")

        components = obj._build_gray_components([{"C", "D", "E"}, {"B"}])
        assert [{d["name"] for _, _, d in g_c.edges(data=True)} for g_c in components] == [
            {"gray_line1", "gray_line2"}, set()]
        # A copy: the search edits it, not the graph.
        components[0].edges["C", "D", 0]["color"] = "blue"
        assert obj.g.edges["C", "D", 0]["color"] == "gray"

    def test_structural_info_extracts_red_and_cpath_nodes(self):
        class _FakeCP:
            def n_amont(self):
                return ["A", "B"]

            def n_aval(self):
                return ["C"]

        class _FakeRedLoops:
            class Path:
                shape = (0,)  # empty

        class _FakeStructured:
            constrained_path = _FakeCP()
            red_loops = _FakeRedLoops()

        info = OverFlowGraph._structural_info_for_null_flow(_FakeStructured())
        assert info["node_red_paths"] == []
        assert info["node_amont_constrained_path"] == ["A", "B"]
        assert info["node_aval_constrained_path"] == ["C"]

    def test_apply_recoloring_paints_blue_for_blue_only(self):
        obj = NullFlowHelperHost()
        obj.g = nx.MultiDiGraph()
        obj.g.add_edge("A", "B", color="gray", capacity=0., name="l1")
        edge = ("A", "B", 0)
        obj._apply_null_flow_recoloring(
            target_path="blue_only",
            edges_to_keep={edge},
            edges_non_reconnectable=set(),
            edges_to_double={},
            edges_double_added={},
        )
        assert obj.g.edges[edge]["color"] == "blue"

    def test_apply_recoloring_blue_to_red_respects_sign(self):
        obj = NullFlowHelperHost()
        obj.g = nx.MultiDiGraph()
        obj.g.add_edge("A", "B", color="gray", capacity=-1., name="neg")
        obj.g.add_edge("C", "D", color="gray", capacity=1., name="pos")
        edge_neg = ("A", "B", 0)
        edge_pos = ("C", "D", 0)
        obj._apply_null_flow_recoloring(
            target_path="blue_to_red",
            edges_to_keep={edge_neg, edge_pos},
            edges_non_reconnectable=set(),
            edges_to_double={},
            edges_double_added={},
        )
        assert obj.g.edges[edge_neg]["color"] == "blue"
        assert obj.g.edges[edge_pos]["color"] == "coral"


# ──────────────────────────────────────────────────────────────────────
# Only the part of the graph the search can use is doubled and copied
# ──────────────────────────────────────────────────────────────────────

STRATEGIES = ("blue_amont_aval", "red_only", "blue_to_red", "blue_only")


def _meshed_graph(seed):
    """A meshed grid around a coloured patch, with open lines.

    Returns the graph, the structural info and the reconnectable /
    non-reconnectable open lines.
    """
    rng = random.Random(seed)
    width, height = rng.randint(6, 12), rng.randint(3, 8)
    nodes = [(x, y) for x in range(width) for y in range(height)]
    lines = [((x, y), (x + dx, y + dy)) for x, y in nodes for dx, dy in ((1, 0), (0, 1))
             if x + dx < width and y + dy < height and rng.random() < 0.9]
    lines += rng.sample(lines, len(lines) // 8)  # parallel lines
    patch = set(rng.sample(nodes, 8))
    g = nx.MultiDiGraph()
    open_lines = []
    for i, (a, b) in enumerate(lines):
        name, color, capacity = f"line_{i}", "gray", 0.
        if a in patch and b in patch or rng.random() < 0.03:
            color, capacity = rng.choice([("coral", 5.), ("blue", -5.), ("black", -9.)])
        elif rng.random() < 0.1:
            capacity = rng.choice([-0.5, 0.5])  # insignificant report, keeps its direction
        elif rng.random() < 0.2:
            open_lines.append(name)
        ends = (f"{a}", f"{b}") if rng.random() < 0.5 else (f"{b}", f"{a}")
        g.add_edge(*ends, name=name, color=color, capacity=capacity)
    ends = [node for node in map(str, sorted(patch)) if node in g]
    info = {"node_amont_constrained_path": ends[:3], "node_aval_constrained_path": ends[3:5],
            "node_red_paths": set(ends[5:])}
    return g, info, open_lines[::2], open_lines[1::2]


class _WholeComponentHost(NullFlowHelperHost):
    """Searches every node of the gray components, however far from the end nodes."""

    def _null_flow_search_areas(self, edges_to_consider, end_nodes, max_hops):
        return super()._null_flow_search_areas(edges_to_consider, end_nodes, None)


class TestSearchArea:

    @staticmethod
    def _run(host, g, info, reconnectable, non_reconnectable, **kwargs):
        host.g = g.copy()
        for target_path in STRATEGIES:
            host.add_relevant_null_flow_lines(
                None, reconnectable, non_reconnectable, target_path=target_path,
                _structural_info=info, **kwargs)
        return (list(host.g.edges(keys=True, data=True)),
                [list(host.g.in_edges(node, keys=True)) for node in host.g])

    @pytest.mark.parametrize("kwargs", [
        {}, {"single_reconnection_paths": False}, {"capacity_weighted": True},
        {"max_null_flow_path_length": 4}, {"max_null_flow_path_length": 10},
        {"depth_reconnectable_edges_search": 4, "max_null_flow_path_length": 5},
    ], ids=str)
    def test_same_graph_as_a_search_of_the_whole_components(self, kwargs):
        """Same edges, colours, tags and order, ties between equal paths included."""
        recoloured = 0
        for seed in range(25):
            g, *case = _meshed_graph(seed)
            found = self._run(NullFlowHelperHost(), g, *case, **kwargs)
            assert found == self._run(_WholeComponentHost(), g, *case, **kwargs), seed
            recoloured += [d["color"] for *_, d in found[0]] != [
                d["color"] for *_, d in g.edges(data=True)]
        assert recoloured >= 10  # the comparison is not between searches that find nothing

    def test_only_nodes_near_the_ends_of_a_component_with_an_open_line(self):
        obj = NullFlowHelperHost()
        obj.g.add_edge("A", "B", color="black", capacity=-50., name="overloaded")
        chain = ["A", "n1", "n2", "n3", "n4", "n5"]
        for i, (u, v) in enumerate(zip(chain, chain[1:])):
            obj.g.add_edge(u, v, color="gray", capacity=0., name=f"gray_{i}")
        obj.g.add_edge("B", "m1", color="gray", capacity=0., name="other_component")

        open_edge = {("n4", "n5", 0)}
        assert obj._null_flow_search_areas(open_edge, {"A", "B"}, 3) == [{"A", "n1", "n2", "n3"}]
        assert obj._null_flow_search_areas(open_edge, {"A", "B"}, None) == [set(chain)]
        assert obj._null_flow_search_areas(open_edge, {"B"}, 3) == []

    @pytest.mark.parametrize("weighted, kept_color", [(False, "coral"), (True, "gray")])
    def test_capacity_weighted_search_sees_the_whole_component(self, weighted, kept_color):
        """The detour is the lightest path from A to B, and too long to be
        kept: without its middle, far from both, the direct path would be."""
        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="black", capacity=-50., name="overloaded")
        g.add_edge("A", "M", color="gray", capacity=0., name="open")
        g.add_edge("M", "B", color="gray", capacity=0.5, name="direct")
        detour = ["M", *(f"p{i}" for i in range(8)), "B"]
        for i, (u, v) in enumerate(zip(detour, detour[1:])):
            g.add_edge(u, v, color="gray", capacity=0., name=f"detour_{i}")
        info = {"node_red_paths": [], "node_amont_constrained_path": ["A"],
                "node_aval_constrained_path": ["B"]}
        edges, _ = self._run(NullFlowHelperHost(), g, info, ["open"], [], capacity_weighted=weighted)
        assert {d["name"]: d["color"] for *_, d in edges}["open"] == kept_color

    @pytest.mark.parametrize("open_lines", [[], ["far"], ["on_the_coloured_graph"]], ids=str)
    def test_nothing_is_copied_when_no_open_line_touches_the_coloured_graph(self, open_lines):
        class NoCopyHost(NullFlowHelperHost):
            def _build_gray_components(self, areas):
                raise AssertionError("no path to search")

        g = nx.MultiDiGraph()
        g.add_edge("A", "B", color="black", capacity=-50., name="overloaded")
        g.add_edge("B", "C", color="coral", capacity=5., name="on_the_coloured_graph")
        g.add_edge("C", "D", color="gray", capacity=0., name="in_service")
        g.add_edge("D", "E", color="gray", capacity=0., name="far")
        info = {"node_red_paths": {"B", "C"}, "node_amont_constrained_path": ["A"],
                "node_aval_constrained_path": ["B"]}
        edges, _ = self._run(NoCopyHost(), g, info, open_lines, [], _skip_style_setup=True)
        assert edges == list(g.edges(keys=True, data=True))


# ──────────────────────────────────────────────────────────────────────
# Equally short paths: the same one is kept every time
# ──────────────────────────────────────────────────────────────────────

class TestEquallyShortPaths:
    """The path read first is kept, and each Python process reads a set of
    names in an order of its own: the ends must be read in a fixed one."""

    @staticmethod
    def _kept(lines, sources, targets):
        g_c = nx.MultiDiGraph()
        for u, v, name in lines:
            g_c.add_edge(u, v, color="gray", capacity=0., name=name)
        open_lines = {e for e in g_c.edges(keys=True) if g_c.edges[e]["name"] == "open"}
        kept, _ = NullFlowHelperHost().detect_edges_to_keep(g_c, sources, targets, open_lines)
        return {g_c.edges[e]["name"] for e in kept}

    @pytest.mark.parametrize("ends", [["A1", "A2"], ["A2", "A1"]], ids=" then ".join)
    def test_first_source_by_name(self, ends):
        lines = [("A2", "M", "line_2"), ("A1", "M", "line_1"), ("M", "B", "open")]
        assert self._kept(lines, ends, ["B"]) == {"line_1", "open"}

    @pytest.mark.parametrize("ends", [["A1", "A2"], ["A2", "A1"]], ids=" then ".join)
    def test_first_target_by_name(self, ends):
        lines = [("B", "M", "open"), ("M", "A2", "line_2"), ("M", "A1", "line_1")]
        assert self._kept(lines, ["B"], ends) == {"line_1", "open"}

    def test_same_graphs_in_every_process(self):
        script = ("from alphaDeesp.tests import test_null_flow as t\n"
                  "for seed in range(10):\n"
                  "    print(t.TestSearchArea._run(t.NullFlowHelperHost(), *t._meshed_graph(seed)))")
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        processes = [
            subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE,
                             env={**env, "PYTHONHASHSEED": hash_seed})
            for hash_seed in "123"]
        graphs = [process.communicate()[0] for process in processes]
        assert [process.returncode for process in processes] == [0, 0, 0]
        assert graphs[0] and graphs[1:] == graphs[:-1]


# ──────────────────────────────────────────────────────────────────────
# reconnection_loops: the open lines each null-flow line's loop needs
# ──────────────────────────────────────────────────────────────────────

class TestReconnectionLoopsTag:

    # Overloaded A -> B. Reconnecting open_DB turns the gray corridor
    # A - C = D - B into a loop around it; cd_open runs beside cd, in service.
    CORRIDOR = [("A", "C", "ac"), ("C", "D", "cd"), ("C", "D", "cd_open"), ("D", "B", "open_DB")]
    STRUCTURE = {"node_red_paths": [], "node_amont_constrained_path": ["A"],
                 "node_aval_constrained_path": ["B"]}

    def _host(self):
        obj = NullFlowHelperHost()
        obj.g.add_edge("A", "B", color="black", capacity=-50., name="overloaded")
        for u, v, name in self.CORRIDOR:
            obj.g.add_edge(u, v, color="gray", capacity=0., name=name)
        return obj

    @staticmethod
    def _tags(obj):
        return sorted((d["name"], d.get(RECONNECTION_LOOPS_ATTR)) for _, _, d in obj.g.edges(data=True))

    def test_lines_of_the_kept_path_are_tagged_once_doubled_edges_are_pruned(self):
        obj = self._host()
        obj.add_relevant_null_flow_lines(
            None, non_connected_lines=["open_DB", "cd_open"], target_path="blue_amont_aval",
            _structural_info=self.STRUCTURE)
        assert self._tags(obj) == [
            ("ac", "open_DB"), ("cd", "open_DB"), ("cd_open", "open_DB"),
            ("open_DB", "open_DB"), ("overloaded", None)]

    def test_non_reconnectable_path_is_not_tagged(self):
        obj = self._host()
        obj.add_relevant_null_flow_lines(
            None, non_connected_lines=["cd_open"], non_reconnectable_lines=["open_DB"],
            target_path="blue_amont_aval", _structural_info=self.STRUCTURE)
        assert all(tag is None for _, tag in self._tags(obj))

    def test_tag_adds_to_an_earlier_one(self):
        obj = NullFlowHelperHost()
        obj.g.add_edge("A", "B", color="coral", capacity=0., name="shared")
        obj.g.add_edge("B", "C", color="coral", capacity=0., name="open_1")
        obj._tag_reconnection_loops({"shared": {"open_1"}, "open_1": {"open_1"}})
        obj._tag_reconnection_loops({"shared": {"open_2"}})
        assert self._tags(obj) == [("open_1", "open_1"), ("shared", "open_1 open_2")]
