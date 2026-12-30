"""Verify scale measurement correctness, not machine-specific latency thresholds."""

import pytest

from app.modules.intelligent.acceptance_benchmark import reference, routes, scale_graph


def test_generated_scale_exact_size_and_reproducible_topology():
    left, right = scale_graph(), scale_graph()
    assert len(left.nodes) == 1000 and len(left.edges) == 5000
    assert left.edges == right.edges
    assert len(left.tree_from("1")[0]) == 1000


def test_measurement_checks_independent_distances_and_full_route():
    result = routes(nodes=24, edges=100, samples=21)
    assert result["correct_count"] == result["samples"] == 21
    assert not result["scale_requirement_satisfied"]
    assert result["rows"][0]["distance_m"] == 0
    assert result["rows"][0]["edge_count"] == 0
    assert len(result["input_sha256"]) == 64
    assert result["input_sha256"] == routes(24, 100, 21)["input_sha256"]
    graph = scale_graph(24, 100)
    assert reference(graph, "1") == graph.tree_from("1")[0]


@pytest.mark.parametrize("nodes,edges", [(1, 5), (1001, 5000), (5, 4), (1000, 5001)])
def test_scale_bounds(nodes, edges):
    with pytest.raises(ValueError):
        scale_graph(nodes, edges)
