"""Every route commits its database work before the response is sent."""

from fastapi.routing import APIRoute


def _conn_scopes(dependant, get_conn):
    """The scope of every get_conn dependency under this route, however deeply nested."""
    for dep in dependant.dependencies:
        if dep.call is get_conn:
            yield dep.scope
        yield from _conn_scopes(dep, get_conn)


def _api_routes(routes):
    """Every APIRoute, including those inside included routers (kept nested in FastAPI 0.156)."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _api_routes(route.original_router.routes)


def test_get_conn_is_function_scoped_on_every_route(client):
    import main
    from deps import get_conn

    # With the default "request" scope the commit runs after the response, so a client that
    # starts a session and immediately records an attempt could get 404 for its own session.
    scopes = {
        (route.path, frozenset(route.methods)): set(_conn_scopes(route.dependant, get_conn))
        for route in _api_routes(main.app.routes)
    }
    with_conn = {key: s for key, s in scopes.items() if s}
    assert (
        "/families/{family_id}/sessions/{session_id}/attempts",
        frozenset({"POST"}),
    ) in with_conn
    assert [key for key, s in with_conn.items() if s != {"function"}] == []
