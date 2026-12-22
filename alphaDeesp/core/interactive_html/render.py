# Copyright (c) 2019-2020, RTE (https://www.rte-france.com)
# See AUTHORS.txt
# This Source Code Form is subject to the terms of the Mozilla Public License, version 2.0.
# If a copy of the Mozilla Public License, version 2.0 was not distributed with this file,
# you can obtain one at http://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# This file is part of ExpertOp4Grid, an expert system approach to solve flow congestions in power grids

"""Assemble the interactive viewer HTML from a pydot graph."""

from __future__ import annotations

import html as html_mod
import json
import os
import tempfile
from typing import Any, Tuple

import pydot

from alphaDeesp.core.interactive_html.model import _model_from_dot_json
from alphaDeesp.core.interactive_html.svg import (
    _align_edge_ids_with_svg,
    _inject_svg_data_attrs,
)
from alphaDeesp.core.interactive_html.template import html_template


def build_interactive_html(
    pydot_graph: pydot.Graph,
    prog: Any = "dot",
    title: str = "ExpertOp4Grid — interactive overflow graph",
) -> str:
    """Render ``pydot_graph`` to interactive HTML.

    Returns the HTML string. Caller decides where to write it.
    """
    return html_from_svg_and_json(*_svg_and_json(pydot_graph, prog), title=title)


def _svg_and_json(pydot_graph: pydot.Graph, prog: Any) -> Tuple[bytes, bytes]:
    """Draw ``pydot_graph`` as SVG and JSON in one Graphviz run.

    Laying the graph out takes nearly all the time of a run, and one run does
    it once for all its outputs. The first ``-T`` (pydot's) goes with the
    ``-o``, the second to the standard output, which pydot returns.
    """
    command = [prog] if isinstance(prog, str) else list(prog)
    with tempfile.TemporaryDirectory() as folder:
        svg_path = os.path.join(folder, "graph.svg")
        json_bytes = pydot_graph.create(
            prog=[*command, "-o", svg_path, "-Tjson"], format="svg")
        with open(svg_path, "rb") as fh:
            return fh.read(), json_bytes


def html_from_svg_and_json(svg_bytes: bytes, json_bytes: bytes, title: str) -> str:
    """Interactive HTML of a graph that Graphviz has drawn, as SVG and as JSON."""
    model = _model_from_dot_json(json_bytes)
    # Align JSON edge ids with the SVG element ids — graphviz emits the
    # two orderings independently and the downstream JS toggles SVG
    # elements by id, so a mismatch silently dims the wrong edges.
    model = _align_edge_ids_with_svg(svg_bytes, model)
    annotated_svg = _inject_svg_data_attrs(svg_bytes, model)
    return (
        html_template()
        .replace("__TITLE__", html_mod.escape(title))
        .replace("__SVG__", annotated_svg)
        .replace("__MODEL_JSON__", json.dumps(model))
    )
