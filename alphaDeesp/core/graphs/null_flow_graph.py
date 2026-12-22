"""NullFlowGraphMixin: null-flow redispatch handling for OverFlowGraph.

Extracted from ``alphaDeesp/core/graphs/overflow_graph.py`` to keep per-file
LOC and average cyclomatic complexity within A-grade bounds.

The mixin assumes the concrete class provides:
    self.g               — the overflow MultiDiGraph
    self.float_precision — format string (e.g. "%.2f")
"""

import logging
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import networkx as nx

from alphaDeesp.core.graphs.graph_utils import (
    find_multidigraph_edges_by_name,
    nodepath_to_edgepath,
)
from alphaDeesp.core.graphs.null_flow import (
    add_double_edges_null_redispatch,
    remove_unused_added_double_edge,
)

logger = logging.getLogger(__name__)

# Edge attribute naming, on each line of a kept reconnectable null-flow path,
# the open line(s) the path was kept for, space-separated and sorted: those
# cutting it, whose reconnection makes it a loop (see _map_loop_lines). The
# path carries no report until then, so it is drawn at the penwidth floor; the
# interactive viewer highlights a whole loop from this attribute when one of
# its lines is clicked.
RECONNECTION_LOOPS_ATTR = "reconnection_loops"


class NullFlowGraphMixin:
    """Null-flow redispatch helpers; mixed into OverFlowGraph."""

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------

    def _setup_null_flow_styles(
        self,
        non_connected_lines: List[Any],
        non_reconnectable_lines: List[Any],
    ) -> List[Any]:
        """Set dotted/dashed styles; return union of both line lists."""
        union_lines = list(set(non_connected_lines) | set(non_reconnectable_lines))

        edge_names = nx.get_edge_attributes(self.g, 'name')
        non_reconnectable_set = set(non_reconnectable_lines)
        non_connected_edges = {e for e, n in edge_names.items() if n in union_lines}
        non_reconnectable_edges = {e for e, n in edge_names.items() if n in non_reconnectable_set}
        reconnectable_edges = non_connected_edges - non_reconnectable_edges

        nx.set_edge_attributes(self.g, {e: {"style": "dotted"} for e in non_reconnectable_edges})
        nx.set_edge_attributes(self.g, {e: {"style": "dashed"} for e in reconnectable_edges})
        nx.set_edge_attributes(self.g, {e: "none" for e in non_reconnectable_edges}, "dir")
        return union_lines

    def add_relevant_null_flow_lines_all_paths(
        self,
        structured_graph: Any,
        non_connected_lines: List[Any],
        non_reconnectable_lines: List[Any] = [],
        capacity_weighted: bool = False,
        single_reconnection_paths: bool = True,
    ) -> None:
        """Apply null-flow logic for all four target-path strategies.

        ``capacity_weighted`` selects the null-flow path-search routing weight —
        see :meth:`_compute_sssp_paths` (issue #1). ``False`` (default) is the
        "bless" mode: hop-cost-only routing, bit-identical to the historical
        behaviour. ``True`` is the capacity-weighted "fix" mode; downstream
        callers (e.g. the recommender) opt into it here.

        ``single_reconnection_paths`` (default ``True``) re-routes a path
        crossing several open lines through one of them at a time when lines in
        service allow it — see :meth:`_reroute_multi_open_paths`. ``False``
        keeps the historical paths.
        """
        non_connected_lines = self._setup_null_flow_styles(non_connected_lines, non_reconnectable_lines)

        structural_info = self._structural_info_for_null_flow(structured_graph)

        for target_path in ["blue_amont_aval", "red_only", "blue_to_red", "blue_only"]:
            self.add_relevant_null_flow_lines(
                structured_graph, non_connected_lines, non_reconnectable_lines,
                target_path=target_path,
                _skip_style_setup=True,
                _structural_info=structural_info,
                capacity_weighted=capacity_weighted,
                single_reconnection_paths=single_reconnection_paths)

    def add_relevant_null_flow_lines(
        self,
        structured_graph: Any,
        non_connected_lines: List[Any],
        non_reconnectable_lines: List[Any] = [],
        target_path: str = "blue_to_red",
        depth_reconnectable_edges_search: int = 2,
        max_null_flow_path_length: int = 7,
        _skip_style_setup: bool = False,
        _structural_info: Optional[Dict[str, Any]] = None,
        capacity_weighted: bool = False,
        single_reconnection_paths: bool = True,
    ) -> None:
        """Make null-flow edges bidirectional and recolour relevant ones.

        ``capacity_weighted`` is forwarded to the path search — see
        :meth:`_compute_sssp_paths` (issue #1 "bless or fix").
        ``single_reconnection_paths`` is forwarded to :meth:`detect_edges_to_keep`.
        The lines of each kept reconnectable path are tagged with the open
        lines that close it — see :meth:`_tag_reconnection_loops`.
        """
        if not _skip_style_setup:
            non_connected_lines = self._setup_null_flow_styles(
                non_connected_lines, non_reconnectable_lines)

        sets = self._prepare_null_flow_edge_sets(non_connected_lines, non_reconnectable_lines)

        edges_to_double, edges_double_added = add_double_edges_null_redispatch(self.g)

        edge_names = nx.get_edge_attributes(self.g, 'name')
        edges_non_connected_lines = {
            edge for edge, n in edge_names.items() if n in sets["non_connected_lines_set"]
        }
        edges_non_reconnectable_lines = {
            edge for edge, n in edge_names.items() if n in sets["non_reconnectable_lines_set"]
        }

        gray_components = self._build_gray_components()

        structural_info = _structural_info or self._structural_info_for_null_flow(structured_graph)

        loop_lines: Dict[str, Set[str]] = {}
        edges_to_keep, edges_non_reconnectable = self._detect_edges_for_target_path(
            gray_components, target_path, structural_info,
            sets["edges_non_connected_lines_to_consider"],
            edges_non_connected_lines,
            edges_non_reconnectable_lines,
            depth_reconnectable_edges_search,
            max_null_flow_path_length,
            capacity_weighted,
            single_reconnection_paths,
            loop_lines,
        )

        self._apply_null_flow_recoloring(
            target_path, edges_to_keep, edges_non_reconnectable,
            edges_to_double, edges_double_added,
        )
        self._tag_reconnection_loops(loop_lines)

    def _tag_reconnection_loops(self, loop_lines: Dict[str, Set[str]]) -> None:
        """Stamp ``RECONNECTION_LOOPS_ATTR`` on the lines of the kept reconnectable paths.

        ``loop_lines`` maps a line name to the open lines whose reconnection
        closes a loop through it. The stamp goes by name: the doubled
        null-flow edges are pruned by now, and a line may remain in either
        direction. It adds to the stamp of an earlier call, as each
        target-path strategy tags the paths it keeps.
        """
        stamps = {}
        for u, v, key, data in self.g.edges(keys=True, data=True):
            lines = loop_lines.get(data.get("name"))
            if lines:
                known = data.get(RECONNECTION_LOOPS_ATTR, "").split()
                stamps[(u, v, key)] = " ".join(sorted(lines.union(known)))
        nx.set_edge_attributes(self.g, stamps, RECONNECTION_LOOPS_ATTR)

    # ------------------------------------------------------------------
    # Preparation helpers
    # ------------------------------------------------------------------

    def _prepare_null_flow_edge_sets(
        self,
        non_connected_lines: List[Any],
        non_reconnectable_lines: List[Any],
    ) -> Dict[str, Any]:
        """Compute the input edge sets used by add_relevant_null_flow_lines."""
        non_connected_lines_set = set(non_connected_lines)
        non_reconnectable_lines_set = set(non_reconnectable_lines)
        edge_names = nx.get_edge_attributes(self.g, 'name')
        edge_colors = nx.get_edge_attributes(self.g, 'color')

        nodes_coloured = set()
        for edge, color in edge_colors.items():
            if color != "gray":
                nodes_coloured.add(edge[0])
                nodes_coloured.add(edge[1])

        edge_connex_names = set()
        for edge, color in edge_colors.items():
            if color == "gray" and (edge[0] in nodes_coloured or edge[1] in nodes_coloured):
                name = edge_names.get(edge)
                if name:
                    edge_connex_names.add(name)

        non_connected_lines_to_consider = non_connected_lines_set & edge_connex_names
        edges_non_connected_lines_to_consider = {
            edge for edge, n in edge_names.items() if n in non_connected_lines_to_consider
        }

        return {
            "non_connected_lines_set": non_connected_lines_set,
            "non_reconnectable_lines_set": non_reconnectable_lines_set,
            "edges_non_connected_lines_to_consider": edges_non_connected_lines_to_consider,
        }

    def _build_gray_components(self) -> List[Any]:
        """Return sorted weakly-connected components of gray-only edges as mutable copies."""
        _EXCLUDED_COLORS = frozenset({"coral", "blue", "black"})
        g_only_gray = nx.MultiDiGraph()
        for u, v, k, data in self.g.edges(keys=True, data=True):
            if data.get("color") not in _EXCLUDED_COLORS:
                g_only_gray.add_edge(u, v, key=k, **data)
        g_only_gray.remove_nodes_from(list(nx.isolates(g_only_gray)))

        return [
            g_only_gray.subgraph(c).copy()
            for c in sorted(
                nx.weakly_connected_components(g_only_gray), key=len, reverse=False)
        ]

    @staticmethod
    def _structural_info_for_null_flow(structured_graph: Any) -> Dict[str, Any]:
        """Extract red/amont/aval node sets once per call."""
        node_red_paths: Any = []
        if structured_graph.red_loops.Path.shape[0] != 0:
            node_red_paths = set(structured_graph.g_only_red_components.nodes)
        return {
            "node_red_paths": node_red_paths,
            "node_amont_constrained_path": structured_graph.constrained_path.n_amont(),
            "node_aval_constrained_path": structured_graph.constrained_path.n_aval(),
        }

    # ------------------------------------------------------------------
    # Per-strategy edge detection
    # ------------------------------------------------------------------

    def _detect_edges_for_target_path(
        self,
        gray_components: List[Any],
        target_path: str,
        structural_info: Dict[str, Any],
        edges_non_connected_lines_to_consider: Set[Any],
        edges_non_connected_lines: Set[Any],
        edges_non_reconnectable_lines: Set[Any],
        depth_reconnectable_edges_search: int,
        max_null_flow_path_length: int,
        capacity_weighted: bool = False,
        single_reconnection_paths: bool = True,
        loop_lines: Optional[Dict[str, Set[str]]] = None,
    ) -> Tuple[Set[Any], Set[Any]]:
        """Per-component dispatch to detect_edges_to_keep for the chosen strategy."""
        node_red_paths = structural_info["node_red_paths"]
        node_amont = structural_info["node_amont_constrained_path"]
        node_aval = structural_info["node_aval_constrained_path"]

        edges_to_keep: Set[Any] = set()
        edges_non_reconnectable: Set[Any] = set()

        def _run(g_c: Any, sources: Any, targets: Any) -> None:
            keep, non_rec = self.detect_edges_to_keep(
                g_c, sources, targets,
                edges_non_connected_lines, edges_non_reconnectable_lines,
                depth_edges_search=depth_reconnectable_edges_search,
                max_null_flow_path_length=max_null_flow_path_length,
                capacity_weighted=capacity_weighted,
                single_reconnection_paths=single_reconnection_paths,
                loop_lines=loop_lines)
            edges_to_keep.update(keep)
            edges_non_reconnectable.update(non_rec)

        for g_c in gray_components:
            if not edges_non_connected_lines_to_consider.intersection(set(g_c.edges)):
                continue
            if target_path == "blue_only":
                self._run_blue_only(g_c, node_amont, node_aval, _run)
            elif target_path == "blue_amont_aval":
                self._run_blue_amont_aval(g_c, node_amont, node_aval, _run)
            elif target_path == "red_only":
                self._run_red_only(g_c, node_red_paths, _run)
            elif target_path == "blue_to_red":
                self._run_blue_to_red(g_c, node_amont, node_aval, node_red_paths, _run)

        return edges_to_keep, edges_non_reconnectable

    @staticmethod
    def _run_blue_only(g_c: Any, node_amont: Any, node_aval: Any, _run: Any) -> None:
        edges_to_remove = [
            e for e, c in nx.get_edge_attributes(g_c, "capacity").items() if c > 0.
        ]
        g_c.remove_edges_from(edges_to_remove)
        _run(g_c, set(g_c).intersection(node_amont), set(g_c).intersection(node_amont))
        _run(g_c, set(g_c).intersection(node_aval), set(g_c).intersection(node_aval))

    @staticmethod
    def _run_blue_amont_aval(g_c: Any, node_amont: Any, node_aval: Any, _run: Any) -> None:
        _run(g_c, set(g_c).intersection(node_amont), set(g_c).intersection(node_aval))

    @staticmethod
    def _run_red_only(g_c: Any, node_red_paths: Any, _run: Any) -> None:
        edges_to_remove = [
            e for e, c in nx.get_edge_attributes(g_c, "capacity").items() if c < 0.
        ]
        g_c.remove_edges_from(edges_to_remove)
        intersect_red = set(g_c).intersection(node_red_paths)
        _run(g_c, intersect_red, intersect_red)

    @staticmethod
    def _run_blue_to_red(
        g_c: Any, node_amont: Any, node_aval: Any, node_red_paths: Any, _run: Any
    ) -> None:
        intersect_amont = set(g_c).intersection(node_amont)
        intersect_aval = set(g_c).intersection(node_aval)
        intersect_red = set(g_c).intersection(node_red_paths)
        if intersect_amont:
            _run(g_c, intersect_amont, intersect_red)
        if intersect_aval:
            _run(g_c, intersect_red, intersect_aval)
        if intersect_amont and intersect_aval:
            _run(g_c, intersect_amont, intersect_aval)

    def _apply_null_flow_recoloring(
        self,
        target_path: str,
        edges_to_keep: Set[Any],
        edges_non_reconnectable: Set[Any],
        edges_to_double: Dict[Any, Any],
        edges_double_added: Dict[Any, Any],
    ) -> None:
        """Paint detected edges and roll back unused doubled edges."""
        if target_path == "blue_only":
            edge_attributes = {edge: {"color": "blue"} for edge in edges_to_keep}
        elif target_path == "blue_to_red":
            current_weights = nx.get_edge_attributes(self.g, 'capacity')
            edge_attributes = {edge: {"color": "coral"} for edge in edges_to_keep}
            edge_attributes.update({
                edge: {"color": "blue"}
                for edge in edges_to_keep
                if current_weights[edge] < 0
            })
        else:
            edge_attributes = {edge: {"color": "coral"} for edge in edges_to_keep}

        edge_attributes.update({
            edge: {"color": "dimgray"}
            for edge in edges_non_reconnectable
            if self.g.edges[edge]["color"] == "gray"
        })

        nx.set_edge_attributes(self.g, edge_attributes)

        doubled_edges = set(edges_to_double.values()) | set(edges_double_added.values())
        edge_dirs = {edge: "none" for edge in edges_to_keep.intersection(doubled_edges)}
        nx.set_edge_attributes(self.g, edge_dirs, "dir")

        self.g = remove_unused_added_double_edge(
            self.g, edges_to_keep, edges_to_double, edges_double_added)

    # ------------------------------------------------------------------
    # detect_edges_to_keep and helpers
    # ------------------------------------------------------------------

    def detect_edges_to_keep(
        self,
        g_c: nx.MultiDiGraph,
        source_nodes: Iterable[Any],
        target_nodes: Iterable[Any],
        edges_of_interest: Set[Any],
        non_reconnectable_edges: List[Any] = [],
        depth_edges_search: int = 2,
        max_null_flow_path_length: int = 7,
        capacity_weighted: bool = False,
        single_reconnection_paths: bool = True,
        loop_lines: Optional[Dict[str, Set[str]]] = None,
    ) -> Tuple[Set[Any], Set[Any]]:
        """Detect edges of interest on short paths between source and target nodes.

        ``single_reconnection_paths`` (default ``True``) re-routes the paths
        that cross several open lines before they are classified — see
        :meth:`_reroute_multi_open_paths`. ``loop_lines``, when given, is
        filled with the lines of each kept reconnectable path — see
        :meth:`_classify_paths_by_reconnectability`.
        """
        prepared = self._prepare_detect_edges_inputs(
            g_c, source_nodes, target_nodes, edges_of_interest,
            non_reconnectable_edges, depth_edges_search)
        if prepared is None:
            return set(), set()

        sssp_paths_cache = self._compute_sssp_paths(
            g_c, prepared, edges_of_interest, capacity_weighted=capacity_weighted)
        paths_of_interest = self._collect_paths_of_interest(
            g_c, prepared, sssp_paths_cache, max_null_flow_path_length)
        if single_reconnection_paths:
            paths_of_interest = self._reroute_multi_open_paths(
                g_c, prepared, paths_of_interest, max_null_flow_path_length)
        return self._classify_paths_by_reconnectability(
            prepared, paths_of_interest, g_c, loop_lines)

    def _prepare_detect_edges_inputs(
        self,
        g_c: nx.MultiDiGraph,
        source_nodes: Iterable[Any],
        target_nodes: Iterable[Any],
        edges_of_interest: Set[Any],
        non_reconnectable_edges: List[Any],
        depth_edges_search: int,
    ) -> Optional[Dict[str, Any]]:
        """Build edge + node bookkeeping for detect_edges_to_keep; None on early exit."""
        edge_result = self._preprocess_gc_edges(g_c, edges_of_interest, non_reconnectable_edges)
        if edge_result is None:
            return None
        gc_edge_names, interest_in_gc, edge_names_of_interest, non_reconnectable_names = edge_result

        node_result = self._preprocess_gc_nodes(
            g_c, source_nodes, target_nodes, interest_in_gc, edge_names_of_interest, depth_edges_search)
        if node_result is None:
            return None
        source_in_gc, target_in_gc, node_has_interest, bfs_cache, targets_with_bfs, any_target_has_interest = node_result

        return {
            "g_c_edge_names_dict": gc_edge_names,
            "edges_of_interest_in_gc": interest_in_gc,
            "edge_names_of_interest": edge_names_of_interest,
            "non_reconnectable_edges_names": non_reconnectable_names,
            "source_nodes_in_gc": source_in_gc,
            "target_nodes_in_gc": target_in_gc,
            "node_has_incident_interest": node_has_interest,
            "bfs_cache": bfs_cache,
            "targets_with_bfs": targets_with_bfs,
            "any_target_has_interest": any_target_has_interest,
        }

    @staticmethod
    def _preprocess_gc_edges(
        g_c: nx.MultiDiGraph,
        edges_of_interest: Set[Any],
        non_reconnectable_edges: List[Any],
    ) -> Optional[Tuple[Any, ...]]:
        """Filter edges to those in g_c, flip negative capacities. None if nothing found."""
        gc_edge_names = nx.get_edge_attributes(g_c, "name")
        interest_in_gc = edges_of_interest & set(gc_edge_names.keys())
        if not interest_in_gc:
            return None

        edge_names_of_interest = {gc_edge_names[e] for e in interest_in_gc}
        non_reconnectable_names = {
            gc_edge_names[e] for e in non_reconnectable_edges if e in gc_edge_names
        }

        neg_caps = {
            e: {"capacity": -c}
            for e, c in nx.get_edge_attributes(g_c, "capacity").items()
            if c < 0
        }
        if neg_caps:
            nx.set_edge_attributes(g_c, neg_caps)

        return gc_edge_names, interest_in_gc, edge_names_of_interest, non_reconnectable_names

    @staticmethod
    def _preprocess_gc_nodes(
        g_c: nx.MultiDiGraph,
        source_nodes: Iterable[Any],
        target_nodes: Iterable[Any],
        interest_in_gc: Set[Any],
        edge_names_of_interest: Set[str],
        depth: int,
    ) -> Optional[Tuple[Any, ...]]:
        """Filter source/target nodes, build incident-interest map and BFS cache. None on early exit."""
        source_in_gc = [s for s in source_nodes if s in g_c]
        target_in_gc = [t for t in target_nodes if t in g_c]
        if not source_in_gc or not target_in_gc:
            return None

        unique_nodes = set(source_in_gc) | set(target_in_gc)
        node_has_interest = {
            n: bool(
                (set(g_c.out_edges(n, keys=True)) | set(g_c.in_edges(n, keys=True)))
                & interest_in_gc
            )
            for n in unique_nodes
        }
        if not any(node_has_interest.values()):
            return None

        bfs_cache = {
            n: find_multidigraph_edges_by_name(
                g_c, n, edge_names_of_interest, depth=depth, name_attr="name")
            for n in unique_nodes
        }
        targets_with_bfs = frozenset(t for t in target_in_gc if bfs_cache[t])
        any_target_has_interest = any(node_has_interest[t] for t in target_in_gc)

        return source_in_gc, target_in_gc, node_has_interest, bfs_cache, targets_with_bfs, any_target_has_interest

    def _compute_sssp_paths(
        self,
        g_c: nx.MultiDiGraph,
        prepared: Dict[str, Any],
        edges_of_interest: Set[Any],
        capacity_weighted: bool = False,
    ) -> Dict[Any, Any]:
        """Single-source Dijkstra per source over a *precomputed* edge weight.

        The routing weight is materialised once as an edge attribute and Dijkstra
        is run with a **string** weight instead of a per-edge-relaxation Python
        callable — the callable is networkx's slowest weight mode and this search
        is the dominant non-load-flow cost of the overflow-graph build at national
        scale (see issue #1).

        Two weighting modes (issue #1, "bless or fix"):

        * ``capacity_weighted=False`` (**default — "Option A", bless**): reproduces
          the historical *effective* behaviour on the overflow ``MultiDiGraph``.
          networkx hands a callable weight the ``{key: attr}`` parallel-edge view,
          so the old ``attr.get("capacity", 0)`` silently read ``0`` and the
          ``(u, v)`` promoted test never matched the ``(u, v, key)`` set — routing
          was a *uniform hop cost*. We keep exactly that (weight ≡ hop cost) but
          make it explicit and fast. Output is bit-identical to the pre-refactor
          code.
        * ``capacity_weighted=True`` (**"Option B", fix**): capacity-weighted
          routing as originally intended — the minimum capacity across parallel
          edges dominates (``capacity * HUGE + hop``), with correct multigraph
          promoted matching (``(u, v)`` or the exact ``(u, v, key)``). **This
          changes routing** and should be validated on reference cases; callers
          opt in via ``add_relevant_null_flow_lines[_all_paths](...,
          capacity_weighted=True)``.
        """
        HUGE_MULTIPLIER = 1_000_000_000
        NORMAL_HOP_COST = 100
        PROMOTED_HOP_COST = 33
        WEIGHT_ATTR = "_nf_weight"

        promoted_edges = set(edges_of_interest)                        # (u, v, key) tuples
        promoted_pairs = {(e[0], e[1]) for e in promoted_edges}        # (u, v) pairs

        # One O(E) pass: materialise the routing weight on every edge so Dijkstra
        # can use a fast string weight (min over parallel edges for a multigraph).
        weights: Dict[Any, float] = {}
        for u, v, key, data in g_c.edges(keys=True, data=True):
            if capacity_weighted:
                capacity = data.get("capacity", 0)
                if capacity < 0:
                    raise ValueError("Negative weights not allowed.")
                promoted = (u, v) in promoted_pairs or (u, v, key) in promoted_edges
                base = capacity * HUGE_MULTIPLIER
            else:
                # Bless: capacity ignored (as the old callable did on a multigraph)
                # and the historical 2-tuple-vs-3-tuple promoted test, which never
                # engaged — i.e. a uniform hop weight. Bit-identical to before.
                promoted = (u, v) in promoted_edges
                base = 0
            weights[(u, v, key)] = base + (PROMOTED_HOP_COST if promoted else NORMAL_HOP_COST)
        nx.set_edge_attributes(g_c, weights, WEIGHT_ATTR)

        bfs_cache = prepared["bfs_cache"]
        targets_with_bfs = prepared["targets_with_bfs"]
        node_has_incident_interest = prepared["node_has_incident_interest"]
        any_target_has_interest = prepared["any_target_has_interest"]

        sssp_paths_cache: Dict[Any, Any] = {}
        for source_node in set(prepared["source_nodes_in_gc"]):
            if not node_has_incident_interest[source_node] and not any_target_has_interest:
                continue
            if not bfs_cache[source_node] and not targets_with_bfs:
                continue
            try:
                sssp_paths_cache[source_node] = nx.single_source_dijkstra_path(
                    g_c, source_node, weight=WEIGHT_ATTR)
            except (nx.NetworkXException, ValueError) as exc:
                # Expected failure modes: source absent from the component
                # (NetworkXException) or a negative capacity reaching the
                # incentivised weight fn (ValueError). Anything else is a real
                # bug and is left to propagate rather than silently masked.
                logger.warning(
                    "single_source_dijkstra_path failed at node %s: %s; "
                    "treating as no reachable paths.", source_node, exc)
                sssp_paths_cache[source_node] = {}
        return sssp_paths_cache

    def _collect_paths_of_interest(
        self,
        g_c: nx.MultiDiGraph,
        prepared: Dict[str, Any],
        sssp_paths_cache: Dict[Any, Any],
        max_null_flow_path_length: int,
    ) -> List[Any]:
        """Materialise (source, target) paths that traverse at least one edge of interest."""
        source_nodes_in_gc = prepared["source_nodes_in_gc"]
        target_nodes_in_gc = prepared["target_nodes_in_gc"]
        bfs_cache = prepared["bfs_cache"]
        targets_with_bfs = prepared["targets_with_bfs"]
        node_has_incident_interest = prepared["node_has_incident_interest"]
        edges_of_interest_in_gc = prepared["edges_of_interest_in_gc"]

        paths_of_interest = []
        for source_node in source_nodes_in_gc:
            if source_node not in sssp_paths_cache:
                continue
            source_paths = sssp_paths_cache[source_node]
            source_has_bfs = bool(bfs_cache[source_node])
            source_has_interest = node_has_incident_interest[source_node]

            for target_node in target_nodes_in_gc:
                if source_node == target_node:
                    continue
                if not source_has_interest and not node_has_incident_interest[target_node]:
                    continue
                if not source_has_bfs and target_node not in targets_with_bfs:
                    continue
                path_nodes = source_paths.get(target_node)
                if not path_nodes or len(path_nodes) > max_null_flow_path_length:
                    continue
                path = nodepath_to_edgepath(g_c, path_nodes, with_keys=True)
                if any(edge in edges_of_interest_in_gc for edge in path):
                    paths_of_interest.append(path)

        paths_of_interest.sort(key=len)
        return paths_of_interest

    def _reroute_multi_open_paths(
        self,
        g_c: nx.MultiDiGraph,
        prepared: Dict[str, Any],
        paths_of_interest: List[Any],
        max_null_flow_path_length: int,
    ) -> List[Any]:
        """Re-route the paths cut by several open lines through one at a time.

        The search keeps one path per (source, target) pair and an open line
        costs a hop like any other, so a path can cross two open lines where
        lines in service close the same loop around one of them a hop further.
        Reconnecting either line alone then completes no loop along that path,
        and the in-service detour stays out of the coloured graph. For each
        reconnectable open line cutting such a path, the shortest path between
        the same source and target through that line and lines in service only
        (at most ``max_null_flow_path_length`` nodes) replaces it. A path none
        of whose lines can be re-routed is kept: its open lines only close a
        loop together.

        Paths are then ordered by the number of open lines cutting them, then
        by length, so that the greedy dedupe of
        :meth:`_classify_paths_by_reconnectability` gives each line to a
        single-reconnection path first. An open line is one passed as
        non-connected or non-reconnectable; it does not cut a path where a line
        in service runs between the same two nodes.
        """
        gc_edge_names = prepared["g_c_edge_names_dict"]
        open_names = self._open_line_names(prepared)

        def cutting_lines(path: List[Any]) -> Set[str]:
            return self._cutting_lines(g_c, gc_edge_names, open_names, path)

        rerouted: List[Any] = []
        n_multi_open = n_rerouted = 0
        for path in paths_of_interest:
            cut = cutting_lines(path)
            if len(cut) <= 1:
                rerouted.append(path)
                continue
            n_multi_open += 1
            single_paths = []
            for edge in path:
                if edge not in prepared["edges_of_interest_in_gc"] or gc_edge_names[edge] not in cut:
                    continue
                nodes = self._single_reconnection_path(
                    g_c, path[0][0], path[-1][1], edge, open_names, max_null_flow_path_length)
                if nodes is not None:
                    single_paths.append(nodepath_to_edgepath(g_c, nodes, with_keys=True))
            n_rerouted += len(single_paths)
            rerouted.extend(single_paths or [path])

        if n_multi_open:
            logger.debug(
                "Null-flow paths cut by several open lines: %d, single-reconnection "
                "paths found for them: %d.", n_multi_open, n_rerouted)
        rerouted.sort(key=lambda path: (len(cutting_lines(path)), len(path)))
        return rerouted

    @staticmethod
    def _open_line_names(prepared: Dict[str, Any]) -> Set[str]:
        """Names of the open lines: those passed as non-connected or non-reconnectable."""
        return prepared["edge_names_of_interest"] | prepared["non_reconnectable_edges_names"]

    @staticmethod
    def _cutting_lines(
        g_c: nx.MultiDiGraph,
        gc_edge_names: Dict[Any, str],
        open_names: Set[str],
        path: List[Any],
    ) -> Set[str]:
        """Names of the open lines cutting ``path``.

        A path lists every parallel line of each hop (``nodepath_to_edgepath``),
        and an open line does not cut it where a line in service runs between
        the same two nodes.
        """
        def has_closed_line(u: Any, v: Any) -> bool:
            return any(
                g_c.has_edge(a, b)
                and any(d.get("name") not in open_names for d in g_c[a][b].values())
                for a, b in ((u, v), (v, u))
            )

        return {
            gc_edge_names[edge] for edge in path
            if gc_edge_names[edge] in open_names and not has_closed_line(edge[0], edge[1])
        }

    @classmethod
    def _single_reconnection_path(
        cls,
        g_c: nx.MultiDiGraph,
        source: Any,
        target: Any,
        open_edge: Any,
        open_names: Set[str],
        max_nodes: int,
    ) -> Optional[List[Any]]:
        """Shortest node path source -> open_edge -> target, all other lines in service.

        Tries both directions of the open line (its doubled copies make both
        traversable) and keeps the shorter path, if one fits in ``max_nodes``.
        """
        best = None
        for u, v in ((open_edge[0], open_edge[1]), (open_edge[1], open_edge[0])):
            # source == v or target == u would pass through that node twice
            if not g_c.has_edge(u, v) or v == source or u == target:
                continue
            left = cls._closed_line_path(g_c, source, u, open_names, {v}, max_nodes - 1)
            if left is None:
                continue
            right = cls._closed_line_path(
                g_c, v, target, open_names, set(left), max_nodes - len(left))
            if right is not None and (best is None or len(left) + len(right) < len(best)):
                best = left + right
        return best

    @staticmethod
    def _closed_line_path(
        g_c: nx.MultiDiGraph,
        start: Any,
        goal: Any,
        open_names: Set[str],
        forbidden: Set[Any],
        max_nodes: int,
    ) -> Optional[List[Any]]:
        """Shortest directed path over lines in service, at most ``max_nodes`` nodes.

        Breadth-first along ``g_c``'s edge directions (the same ones the
        Dijkstra search follows), never through ``forbidden``.
        """
        if start == goal:
            return [start]
        previous = {start: None}
        frontier = [start]
        for _ in range(max_nodes - 1):
            next_frontier = []
            for node in frontier:
                for neighbour, parallel_edges in g_c.succ[node].items():
                    if neighbour in previous or neighbour in forbidden:
                        continue
                    if all(d.get("name") in open_names for d in parallel_edges.values()):
                        continue
                    previous[neighbour] = node
                    if neighbour == goal:
                        path = [goal]
                        while previous[path[-1]] is not None:
                            path.append(previous[path[-1]])
                        return path[::-1]
                    next_frontier.append(neighbour)
            frontier = next_frontier
        return None

    def _classify_paths_by_reconnectability(
        self,
        prepared: Dict[str, Any],
        paths_of_interest: List[Any],
        g_c: Optional[nx.MultiDiGraph] = None,
        loop_lines: Optional[Dict[str, Set[str]]] = None,
    ) -> Tuple[Set[Any], Set[Any]]:
        """Greedy dedupe: attribute each edge name to the first (shortest) path that uses it.

        A path is kept when it brings a new open line. For each kept
        reconnectable path, ``loop_lines`` (when given, with the ``g_c`` the
        paths run in) maps the name of every line along it, new or not, to the
        open lines it was kept for — see :meth:`_map_loop_lines`.
        """
        gc_edge_names_dict = prepared["g_c_edge_names_dict"]
        edge_names_of_interest = prepared["edge_names_of_interest"]
        non_reconnectable_edges_names = prepared["non_reconnectable_edges_names"]
        open_names = self._open_line_names(prepared)

        edge_names_already_found: Set[str] = set()
        edges_to_keep_reconnectable: List[Any] = []
        edges_to_keep_non_reconnectable: List[Any] = []

        for path in paths_of_interest:
            fresh_edges = {
                edge for edge in path
                if gc_edge_names_dict[edge] not in edge_names_already_found
            }
            fresh_edge_names = {gc_edge_names_dict[edge] for edge in fresh_edges}

            if not (fresh_edge_names & edge_names_of_interest):
                continue

            if fresh_edge_names & non_reconnectable_edges_names:
                edges_to_keep_non_reconnectable += fresh_edges
            else:
                edges_to_keep_reconnectable += fresh_edges
                if loop_lines is not None:
                    self._map_loop_lines(
                        loop_lines, g_c, gc_edge_names_dict, open_names, path,
                        fresh_edge_names & edge_names_of_interest)
            edge_names_already_found |= fresh_edge_names

        return set(edges_to_keep_reconnectable), set(edges_to_keep_non_reconnectable)

    @classmethod
    def _map_loop_lines(
        cls,
        loop_lines: Dict[str, Set[str]],
        g_c: nx.MultiDiGraph,
        gc_edge_names: Dict[Any, str],
        open_names: Set[str],
        path: List[Any],
        brought: Set[str],
    ) -> None:
        """Map the name of every line of ``path`` to the open lines it was kept for.

        Those cutting it: reconnecting them makes the path a loop. When none
        does (each open line of the path runs beside a line in service), the
        open lines it ``brought`` to the greedy dedupe.
        """
        lines = cls._cutting_lines(g_c, gc_edge_names, open_names, path) or brought
        for edge in path:
            loop_lines.setdefault(gc_edge_names[edge], set()).update(lines)
