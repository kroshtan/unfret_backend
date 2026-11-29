"""No test leaves state on the app for the next (tests/conftest.py puts it back); unit tests run after integration."""

from unfret.main import app


def test_the_app_starts_every_test_without_a_pool_graphs_or_services() -> None:
    assert (app.db_pool, app.graph, app.quick_graph) == (None,) * 3
