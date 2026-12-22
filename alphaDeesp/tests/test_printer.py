# Copyright (c) 2019-2020, RTE (https://www.rte-france.com)
# See AUTHORS.txt
# This Source Code Form is subject to the terms of the Mozilla Public License, version 2.0.
# If a copy of the Mozilla Public License, version 2.0 was not distributed with this file,
# you can obtain one at http://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# This file is part of ExpertOp4Grid, an expert system approach to solve flow congestions in power grids

"""Tests of the files :class:`Printer` writes, and of the Graphviz runs they take."""

import logging
import subprocess
import sys

import networkx as nx
import pytest

from alphaDeesp.core import printer as printer_module
from alphaDeesp.core.interactive_html import build_interactive_html, html_from_svg_and_json
from alphaDeesp.core.printer import Printer, execute_command


def _graph():
    g = nx.MultiDiGraph()
    g.add_edge("VALDI", "CHEVI", color="coral", label="42", name="line_1", capacity=42.)
    g.add_edge("CHEVI", "MARSI", color="black", label="-100", name="line_2", capacity=-100.)
    g.add_edge("VALDI", "MARSI", color="gray", label="0", name="line_3", capacity=0.)
    return g


@pytest.fixture
def graphviz_runs(monkeypatch):
    """The command line of every program started, from the printer or from pydot."""
    runs = []

    class Popen(subprocess.Popen):
        def __init__(self, args, *others, **kwargs):
            runs.append(args)
            super().__init__(args, *others, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    return runs


def _files(folder):
    return {path.suffix: path for path in (folder / "Base graph").iterdir()}


class TestDisplayGeo:

    def test_one_layout_for_the_pdf_and_the_viewer(self, tmp_path, graphviz_runs):
        Printer(str(tmp_path)).display_geo(_graph(), name="g_overflow_print")

        assert len(graphviz_runs) == 1
        files = _files(tmp_path)
        assert set(files) == {".dot", ".pdf", ".html"}
        assert files[".pdf"].read_bytes().startswith(b"%PDF")

    def test_viewer_is_the_one_of_separate_runs(self, tmp_path):
        Printer(str(tmp_path)).display_geo(_graph(), name="g_overflow_print")

        html = _files(tmp_path)[".html"]
        g = _graph()
        nx.set_node_attributes(g, 3, "penwidth")  # the printer's default node thickness
        pydot_graph = nx.drawing.nx_pydot.to_pydot(g)
        svg, json = (pydot_graph.create(prog="dot", format=f) for f in ("svg", "json"))
        assert html.read_text(encoding="utf-8") == html_from_svg_and_json(svg, json, title=html.name)

    def test_custom_layout_prunes_the_viewer_only(self, tmp_path, graphviz_runs):
        layout = [(0., 0.), (100., 0.), (0., 100.)]
        Printer(str(tmp_path)).display_geo(_graph(), layout, name="g_overflow_print")

        assert set(_files(tmp_path)) == {".dot", ".pdf", ".html"}
        pdf_run, viewer_run = graphviz_runs
        assert pdf_run[:3] == ["neato", "-n", "-Tpdf"]
        assert viewer_run[0].endswith("neato") and {"-Tsvg", "-Tjson", "-x"} <= set(viewer_run)

    def test_graphviz_without_json_still_writes_the_pdf(self, tmp_path, monkeypatch, caplog):
        def refuse_json(command):
            return "-Tjson" not in command and execute_command(command)

        def no_viewer(*args, **kwargs):
            raise AssertionError('Format: "json" not recognized')

        monkeypatch.setattr(printer_module, "execute_command", refuse_json)
        monkeypatch.setattr(printer_module, "build_interactive_html", no_viewer)
        with caplog.at_level(logging.WARNING, logger=printer_module.logger.name):
            Printer(str(tmp_path)).display_geo(_graph(), name="g_overflow_print")

        assert set(_files(tmp_path)) == {".dot", ".pdf"}
        assert "interactive HTML export failed" in caplog.text

    def test_a_run_that_leaves_no_file_is_made_again(self, tmp_path, monkeypatch):
        """A run cut short may say nothing: the files tell."""
        monkeypatch.setattr(
            printer_module, "execute_command",
            lambda command: "-Tjson" in command or execute_command(command))
        Printer(str(tmp_path)).display_geo(_graph(), name="g_overflow_print")
        assert set(_files(tmp_path)) == {".dot", ".pdf", ".html"}

    def test_a_pdf_that_cannot_be_drawn_is_an_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(printer_module, "execute_command", lambda command: False)
        with pytest.raises(AssertionError):
            Printer(str(tmp_path)).display_geo(_graph(), name="g_overflow_print")


def test_build_interactive_html_runs_graphviz_once(graphviz_runs):
    build_interactive_html(nx.drawing.nx_pydot.to_pydot(_graph()), title="toy")
    assert len(graphviz_runs) == 1


class TestExecuteCommand:

    def test_goes_through_when_the_error_output_is_empty(self):
        assert execute_command([sys.executable, "-c", "print('fine')"])
        assert not execute_command([sys.executable, "-c", "import sys; sys.stderr.write('no')"])

    def test_a_line_goes_to_the_shell(self):
        assert execute_command("echo fine")
        assert not execute_command("echo no >&2")

    def test_unknown_program(self):
        assert not execute_command(["no-such-program-anywhere"])
        assert not execute_command("no-such-program-anywhere")
