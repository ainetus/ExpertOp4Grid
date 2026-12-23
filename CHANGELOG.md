# Changelog

## [0.3.6.post1] - 2026-12-23

A faster overflow graph, the same one from one run to the next, and no more
34-minute stall on a contingency with many loop paths. Nothing is removed from
the public API, and the graphs and drawings are those of 0.3.6, but for one
choice: of two equally short null-flow paths, the one kept is now always the
same. 518 tests pass locally.

### Performance

The three changes below take 35 to 50 % off expert_op4grid_recommender's
overflow-graph stage: from 3.7 to 2.2 s on a European grid (7,853 branches),
from 4.5 to 2.5 s on the MATPOWER grid of France (9,037), from 0.85 to 0.45 s
on a grid of 1,990 branches.

- **The null-flow step reads the part of the grid it can use.**
  - **The problem.** `add_relevant_null_flow_lines_all_paths` looks for paths
    around the coloured graph with four strategies. Each one doubled and copied
    every line without a report, 98 % of a large grid, then skipped nearly all
    of what it had copied.
  - **The change.** It builds only the gray components that hold both an open
    line to consider and an end of the paths. In those, it keeps the nodes a
    path of `max_null_flow_path_length` can reach. Without such a component it
    returns at once. A `capacity_weighted=True` search, whose paths may go any
    distance and come back, still reads whole components.
  - **Times.** 1.6 → 0.03 s on the European grid, 1.7 to 2.4 → 0.04 s on the
    MATPOWER one, 0.4 to 0.5 → 0.05 to 0.12 s on a grid of 2,499 branches.
- **Filtering by colour copies the edges that stay, and no others.**
  `delete_color_edges` copied the whole graph, then removed most of it.
  `Structured_Overload_Distribution_Graph` also started with a full copy: it
  now lists the nodes and edges (`GraphSnapshot`), and `find_hubs` reads the
  view without the gray edges. With its hubs and loops, it takes 0.01 to 0.02 s
  on the European grid instead of 0.17.
- **One Graphviz run per drawing instead of three.** `Printer.display_geo`
  laid the same graph out for the PDF, then for the SVG and the JSON of the
  interactive viewer. One run now writes the three. With a custom layout there
  are two, as the viewer is pruned (`neato -x`) and the PDF is not. A Graphviz
  without JSON output still gives the PDF. `build_interactive_html` makes one
  run too; `html_from_svg_and_json` makes the page from an existing drawing.
- **Unchanged.** Same graphs, to the order of their edges, and same drawings on
  28 contingencies over five grids; same recommendations from the analyses that
  follow. These comparisons were made before the first fix below, with the order
  of Python's sets fixed.

### Fixed

- **Another graph from one run to the next.** The null-flow step now gives the
  same graph in every process.
  - **The problem.** To close a loop through an open line, the step keeps the
    shortest path, and of two equally short ones the first it reads. It read the
    ends of the paths from a set of names, and each Python process reads such a
    set in an order of its own (`PYTHONHASHSEED`).
  - **The case.** On an RTE grid of 2,499 branches, five of the six
    contingencies tried gave 2 to 9 different graphs over 12 processes. On two
    of them expert_op4grid_recommender then proposed other actions: in one run
    out of two, to reconnect two transformers, which adds 12 to 16 points to
    the overload. The 18 contingencies tried on four other grids never varied.
  - **The change.** `detect_edges_to_keep` reads the ends by name: of two
    equally short paths, it keeps the one whose source, then target, comes
    first. Each choice is one the former code could make, and nothing changes
    without such a tie.
- **34-minute stall on a contingency with many loop paths.**
  `Structured_Overload_Distribution_Graph.get_dispatch_edges_nodes` now reads
  the loop paths in a single pass.
  - **The problem.** It joined the paths with `sum(paths, [])`, which copies
    the list so far for each path, so its time grew with the square of their
    number. `sum` never releases the interpreter either: a server that calls
    it answers nothing until it ends.
  - **The case.** `find_loops` lists every simple path between two hubs. On a
    European 380/400 kV grid (contingency `way_178441344-400`), that makes
    175,609 paths over 46 nodes. expert_op4grid_recommender's overflow graph
    took 34 minutes there, nearly all of it in this call. It now takes 2 s.
  - **Unchanged.** Same nodes in the same order, same lines. The overflow
    graphs of 27 contingencies over five grids are identical.

## [0.3.6] - 2026-12-22

Each line of a null-flow path now names the loop its reconnection closes
(`reconnection_loops`), and the interactive viewer lights that loop on a
click (PR #84). Widths, colours and layers are unchanged: a graph only gains
an edge attribute. 445 tests pass locally, without the modules that need
grid2op.

### Added

- **Reconnection loops in the interactive viewer.**
  - **The problem.** A null-flow path carries no report until its open line
    is reconnected, so it is drawn at the penwidth floor (1.5 px against
    15 px for the largest report) and reads like every other zero-report
    line. Nothing tells which loop a reconnection would close.
  - **The tag.** The null-flow step tags each line of a kept reconnectable
    path with `reconnection_loops` (`RECONNECTION_LOOPS_ATTR`): the open
    line(s) the path was kept for, those whose reconnection makes it a loop,
    space-separated and sorted. An open line beside a line in service does
    not cut a path, so a path through such a parallel line names only the
    line that cuts it; a path no open line cuts names the open lines it
    brought. The tag reaches the viewer's `MODEL` and `data-attr-*`.
  - **The viewer.** A click on a reconnectable (dashed) line highlights the
    loop it closes; a click on another line of a path, every loop it is on.
    The rest of the graph dims as for a node selection, and the Selection
    panel lists the lines. A wider transparent copy of each such line takes
    the clicks. Widths are unchanged.

  On the full-France case of 0.3.5 (SRJ 2026-07-09 03:30, overload on
  `CHAV5L42MERLA`), a click on `CHAV5L41HERBI` lights the corridor
  `MERLAP6 - CHEV5P6 - RECOUP6 - CHOLEP6 - CHOLEP4 - HERBIP4 - CHAV5P4`
  (9 lines). All 23 null-flow lines of that graph carry a tag.

## [0.3.5] - 2026-12-22

Null-flow paths cut by several open lines are re-routed through one open line
at a time (PR #82), so each reconnectable line drawn on a red loop closes that
loop on its own. The option is on by default: `single_reconnection_paths=False`
brings back the historical paths, and a graph where no path crosses two open
lines gets the same colouring either way. 437 tests pass locally, without the
modules that need grid2op.

### Added

- **`single_reconnection_paths` in the null-flow path search (on by default).**
  - **The problem.** The Dijkstra search keeps one path per (source, target)
    pair, and an open line costs a hop like any other. So it can thread a
    pocket through two open lines when lines in service close the same loop
    around one of them, one hop further. Reconnecting either line alone then
    completes no loop along the kept path, while the in-service detour stays
    gray, outside the red loops. A downstream check that a reconnection
    closes a loop on its own (expert_op4grid_recommender's red-loop
    "blocked by" test) then drops both lines.
  - **The fix.** `detect_edges_to_keep` re-routes each path cut by several
    open lines. For each of its
    reconnectable open lines, it looks for the shortest path between the same
    source and target through that line and lines in service only, following
    the edge directions and within `max_null_flow_path_length`. The paths
    found replace the original one. A path none of whose lines can be
    re-routed is kept as is: its open lines only close a loop together.
    Single-reconnection paths come first in the greedy dedupe.
  - **The API.** The option is threaded through
    `add_relevant_null_flow_lines[_all_paths]` and defaults to `True`, which
    also covers `Expert_rule_action_verification`'s call. Pass `False` to get
    the historical paths back. A graph with no path cut by two open lines gets
    the same colouring either way.

  On a full-France RTE case (SRJ 2026-07-09 03:30, overload on
  `CHAV5L42MERLA`):
  - **Before:** the search crossed `MERLAL61RECOU` and `CHAV5L41HERBI`.
  - **After:** it keeps `CHAV5L41HERBI` with the corridor `MERLAP6 - CHEV5P6 -
    RECOUP6` (`CHEV5L61MERLA` + `CHEV5L61RECOU` turn coral), and
    `MERLAL61RECOU`, which alone only closes the local loop `MERLAP6 - RECOUP6
    - CHEV5P6`, is no longer kept.
  - **Unchanged:** the red loops stay at 21 paths and the null-flow step time
    does not change (about 1.5 s).
  - **Reference cases:** on the four Dijon cases shipped with the tests, the
    colouring is identical, and the null-flow tests of `alphadeesp_test.py`
    pass unchanged.

## [0.3.4] - 2026-11-17

Evacuation antennas in the overflow graph drawing (PR #80). The reduced view
keeps them, drawn in ochre with their report, and the interactive viewer offers
them as a layer. This is rendering only: the analysis outputs are unchanged, and
callers that never stamp `in_evacuation_antenna` get the same drawing as with
0.3.3. 460 runnable tests (CI command) pass.

### Added

- **Evacuation antennas in the overflow graph drawing.** An evacuation antenna
  is a part of the grid whose net production leaves through a single node of
  the constrained path (or several, when insensitive). Its report is
  insignificant, so its edges are gray, yet it is a lever.
  expert_op4grid_recommender detects these antennas and stamps
  `in_evacuation_antenna` on their nodes and branches.
  - `OverflowGraphRenderer.prepare_for_plot` builds the graph actually drawn.
    The reduced view (`without_gray_edges`) keeps the flagged gray edges and
    the antenna nodes, with their injection colours like every other node.
    The edges are drawn in an ochre yellow, `EVACUATION_ANTENNA_COLOR`
    (`darkgoldenrod`), and keep the same conventions as the other edges:
    report label and arrow.
  - Everything happens on a copy: the model's colours are analysis data
    (`Structured_Overload_Distribution_Graph` builds its views from them), so
    they are never repainted. A drawn antenna edge keeps `base_color="gray"`,
    and an antenna edge with a significant report keeps its colour.
  - `delete_color_edges` gains `keep_flags`, which spares the edges carrying
    one of the given boolean flags. The analysis views do not pass it.
  - The interactive viewer gains an **Evacuation antennas** layer in the
    *Structural Paths* section, with a dedicated glyph. A test now checks that
    every semantic layer's swatch has a glyph in `viewer.js`, and
    `docs/ARCHITECTURE.rst` lists that glyph among the steps to add a layer.
  - `OverflowGraphRenderer.plot` draws the prepared graph, with the layout of
    exactly the nodes it keeps (tested with a fake printer).

  On a full-France snapshot (contingency `MERLAL62SOULL`), the reduced view
  goes from 26 to 33 nodes: the 7 substations and 14 branches of the Vent des
  Îles offshore park antenna (231 MW) were dropped before and are now drawn.

## [0.3.3] - 2026-07-16

Large architecture-review pass over the `alphaDeesp` graph layer: correctness
fixes, performance work, two deep revisions, the interactive-viewer
decomposition, and the fix for the multigraph Dijkstra-weight bug (issue #1).
All changes are unit-tested (372 runnable tests without grid2op) and checked by
adversarial multi-agent verification. Public import paths are unchanged.

### Bug Fixes

- **Multigraph Dijkstra weight in the null-flow path search** (issue #1): on the
  overflow `MultiDiGraph`, networkx passes a callable weight the `{key: attr}`
  parallel-edge view, so `_compute_sssp_paths`'s `attr.get("capacity", 0)`
  silently read `0` and routing was hop-cost-only. The routing weight is now
  precomputed as an edge attribute (string-weight Dijkstra) with a
  `capacity_weighted` switch: `False` (default) reproduces the historical
  behaviour **bit-identical** ("bless"); `True` enables capacity-weighted routing
  with correct min-parallel capacity and `(u,v)`/`(u,v,key)` promoted matching
  ("fix"). Threaded through `add_relevant_null_flow_lines[_all_paths]` so
  downstream callers can opt in without patching.
- **`shortest_paths.py`**: removed a dead branch and made the promoted-edge
  matching multigraph-correct (was silently weighting every parallel edge as `0`).
- **`OverFlowGraph.__init__` no longer mutates the caller's DataFrame** (copies
  it); `rename_nodes` loop variable clarified (behaviour unchanged).
- **`Structured_Overload_Distribution_Graph.get_dispatch_edges_nodes`** guards
  the empty-loops case (`red_loops.Path.sum()` no longer raises `TypeError` on a
  grid with no loop paths).
- **`to_DiGraph`** defaults a missing edge `capacity` to `0.0` (was `1.0`), which
  no longer skews `rank_red_loops`' min-cut.

### New Features / Deep revisions

- **`OverFlowGraph` model/renderer split**: new
  `graphs/overflow_renderer.py::OverflowGraphRenderer` owns all Graphviz
  presentation (penwidth, shapes, tapered styling, compound highlight colours,
  plotting); `OverFlowGraph` keeps the semantic model. New
  `graphs/edge_roles.py::edge_role_of` (+ `EDGE_ROLE_*`, `OverFlowGraph.edge_role`)
  is the single authority mapping an edge's base colour to a semantic role, so no
  consumer parses Graphviz colour strings; `highlight_significant_line_loading`
  records an authoritative `base_color`.
- **`AlphaDeesp` explicit pipeline**: the ranking pipeline moved to `run()`;
  `AlphaDeesp(..., auto_run=True)` (default) preserves the previous behaviour,
  `auto_run=False` builds the object without side effects.
- **Lazy `Structured_Overload_Distribution_Graph`**: colour-filtered views,
  `red_loops` and `hubs` are `functools.cached_property` computed from a
  construction-time snapshot — behaviour-identical and order-independent.

### Performance

- `delete_color_edges` accepts a colour **or an iterable of colours**, removing
  them in a single graph copy; the structured graph builds its derived views in
  single passes.
- `sort_hubs` and the initial-inflow lookup in `AlphaDeesp` are vectorised
  (were per-hub / per-edge `iterrows` scans).
- `simulation.create_df` is vectorised (was several `iterrows` passes;
  400-case differential fuzz pins equivalence).
- Null-flow Dijkstra uses a precomputed string weight instead of a per-edge
  Python callable.

### Maintainability

- `core/interactive_html.py` (976 LOC) split into the `core/interactive_html/`
  package (8 focused modules) with the CSS/JS/HTML skeleton externalised under
  `assets/` and reassembled byte-exactly at runtime (`package_data` shipped).
- `find_loops` / consolidation path enumeration gained opt-in cutoffs
  (`loop_path_cutoff`, default `None` = unbounded = original behaviour).
- New `docs/CODE_REVIEW.md` (full review + downstream-impact analysis on
  `Expert_op4grid_recommender` + remaining-work backlog); `CLAUDE.md` refreshed.

### Tests

- New suites: `test_edge_roles.py`, `test_overflow_renderer.py`,
  `test_simulation_create_df.py`, `test_null_flow_weighting.py`; expanded
  `test_graphs_package.py`, `test_overflow_graph.py`, `test_alphadeesp_unit.py`,
  `test_shortest_paths.py`, `test_interactive_html.py`.

## [0.3.2.post4] - 2026-06-17

### New Features

- **Readable node names in the interactive overflow viewer** (PR #78): the
  viewer now uses each node's human-readable display label (e.g. a
  voltage-level name such as `Saucats 400kV`, set via the Graphviz `label`
  node attribute by the upstream recommender) instead of only the raw node
  id. Search matches on **both** the readable display name and the stable id;
  the hover tooltip and selection panel show the readable name as the header
  with the id underneath only when it differs. Node identity (SVG `<title>` /
  `data-name`) is unchanged, so selection, adjacency highlight and
  double-click SLD resolution keep using the stable id.

### Bug Fixes

- **Do not leak the Graphviz `\N` placeholder**: label-less nodes carry the
  Graphviz `\N` ("use node name") placeholder in their label attribute;
  `nodeDisplayName` now ignores any backslash escape and falls back to the
  id, so tooltips/search never surface a literal `\N`.

### Tests

- `test_interactive_html.py`: readable label surfaces as `data-attr-label`
  without losing the id; search consults both id and resolved display name;
  tooltip/selection skip the duplicated `label` attribute; label-less nodes
  fall back to the id (no `\N` leak).

## [0.3.2.post2] - 2026-05-07

### New Features

- **Operator-supplied "extra lines to cut"** (PR #76): `OverFlowGraph` accepts an `extra_lines_to_cut` argument naming a subset of `lines_to_cut` that the operator chose to disconnect to prevent flow increase elsewhere (ExpertAgent's `additionalLinesToCut` semantic). Those edges keep their natural flow colour (coral/blue) instead of black/yellow, are stamped `is_extra_cut=True` (alongside `constrained=True`) so downstream consumers can find them by flag, and are excluded from `is_overload` / `is_monitored` tagging in `highlight_significant_line_loading`. The before% → after% loading annotation still fires on extras so the operator sees how their cut materialises.
- **Interactive HTML viewer layer**: new "Extra lines to prevent flow increase" semantic layer (`semantic:is_extra_cut`) with a dashed-blue swatch, surfaced under the "Individual entities properties" section.

### Tests

- `TestExtraLinesToCut` in `test_overflow_graph.py` covers default empty extras, set storage, natural coral/blue colour, `is_extra_cut`/`constrained` flagging, exclusion from overload/monitored layers while still annotating the label, and the legacy "no extras" path.
- `test_layer_index_emits_extra_cut_layer_with_endpoints` verifies the new viewer layer (endpoint nodes, swatch, label, section).
 
## [0.3.0.post1] - 2026-03-10
 
### New Features
 
- **Standardized overflow graph arrow sizes** (PR #66): Implemented linear scaling for `penwidth` in `OverFlowGraph` based on absolute delta flow. This ensures arrow sizes are reasonable and readable even for very high delta flows, with a standardized maximum penwidth.
- **Improved arrow scaling in PowerFlowGraph**: Also applied linear scaling to `PowerFlowGraph` for consistent visualization across different graph types.
 
### Bug Fixes
 
- **Fixed `collapse_red_loops` logic**: Optimized the node collapse condition to ensure ALL connected edges are coral before collapsing a node into a "point" shape.
 
### Tests
 
- Added unit tests for arrow scaling and `collapse_red_loops` in `test_graphs_and_paths_unit.py`.
- Adapted `test_visualization_filtering.py` in the recommender repo to verify `collapse_red_loops` call.
 

## [0.3.0] - 2026-02-10

### New Features

- **Filter graph components without overloads** (PR #64): Added `keep_overloads_components()` method to `OverFlowGraph` that filters out connected components not containing any overloaded (black) edges by recolouring them to grey. This ensures only components with actual overloads are considered significant in further analysis.

- **Collapse coral-only loop nodes** (PR #65): Added `collapse_red_loops()` method to `OverFlowGraph` that collapses nodes purely part of coral-only loops into "point" shapes for cleaner visualization. A node is collapsed when all its edges are coral, its shape is "oval", it has no peripheries attribute, and none of its edges are dashed or dotted.

### Performance Improvements

- **Optimized null flow detection** (PR #63): Major refactoring and performance optimization of the null flow line detection pipeline:
  - Extracted `_setup_null_flow_styles()` to avoid redundant style setup across target path iterations
  - Pre-compute structural info (red loop nodes, constrained path endpoints) once and reuse across all target paths
  - Replace `delete_color_edges` graph copy operations with direct edge color computation for connex analysis
  - Build gray component graph in a single edge pass instead of 3 sequential copy+remove operations
  - Use single-source Dijkstra per source node instead of per source-target pair, reducing from O(S*T) to O(S) Dijkstra calls
  - Pre-filter edges of interest to component membership for early exits
  - Cache BFS results and incident edge lookups to eliminate redundant computation
  - Flip negative capacities once globally instead of per source-target pair
  - Optimized `remove_unused_added_double_edge` to avoid subgraph creation
  - Optimized `add_double_edges_null_redispatch` from 4 `nx.get_edge_attributes` calls to a single edge pass
  - Increased `max_null_flow_path_length` default from 5 to 7
  - Properly handle double edges when finding relevant null flow paths

### Tests

- Added 78 unit tests for `graphsAndPaths` helper functions and `detect_edges_to_keep` (PR #63), covering: `delete_color_edges`, `nodepath_to_edgepath`, `incident_edges`, `from_edges_get_nodes`, `find_multidigraph_edges_by_name`, `shortest_path_with_promoted_edges`, `all_simple_edge_paths_multi`, `add_double_edges_null_redispatch`, `remove_unused_added_double_edge`, `detect_edges_to_keep`, `ConstrainedPath` methods, and `shortest_path_min_weight_then_hops`
- Added 13 unit tests for `keep_overloads_components` (PR #64), covering: component with/without overloads, multiple mixed components, already-gray edges, empty graph, single edges, parallel edges, gray bridge not merging components, three components, and idempotency

## [0.2.8]

### Performance Improvements

- Speed up path findings with smarter graph algorithms and rustworkx (PR #61)
- Speed up AlphaDeesp representation creation: optimize `create_and_fill_internal_structures`, accelerate `get_model_obj_from_or` and `get_model_obj_from_ext` (PR #62)
- Added `rustworkx` as a dependency for faster graph operations

### Features

- Added ability to consider undirected edges in loop paths (PR #59)
- Extended topology scoring to reduced specified action space with warm-start support (PR #58)
- Exposed depth and breadth search parameters for reconnectable lines in upper functions

## [0.2.7]

- Highlight non-connected paths with additional blue edge path info (PR #57)
- Ambiguous path handling improvements (PR #55, #56)
- Highlight possible overloads (PR #53, #54)
- Display reconnectable lines (PR #52)
- Improved graphviz constrained path visualization (PR #51)
- Getting started guide and examples (PR #50)
- Refactored plotting (PR #47, #48)
