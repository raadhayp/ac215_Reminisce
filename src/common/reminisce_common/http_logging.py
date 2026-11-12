"""Request logging middleware for the FastAPI services (api-service, recall-service).

One JSON line per request with method, route, status and latency, in Cloud Logging's
`httpRequest` shape so Logs Explorer shows it as a request (status, latency, URL columns), plus
the request's trace id from the `X-Cloud-Trace-Context` header that Cloud Run adds, so all lines
of one request group together. Only the path is logged, never the query string or the body,
because those can hold personal text (search queries, notes).

Usage:  app.middleware("http")(request_logger(logger))
"""

import logging
import os
import time
from collections.abc import Awaitable, Callable

from reminisce_common.logging import log


def trace_field(header: str | None) -> dict:
    """{"logging.googleapis.com/trace": "projects/P/traces/T"} from X-Cloud-Trace-Context.

    The header looks like "TRACE_ID/SPAN_ID;o=1". Empty if the header or GCP_PROJECT is missing.
    """
    project = os.environ.get("GCP_PROJECT", "")
    if not header or not project:
        return {}
    trace_id = header.split("/", 1)[0]
    return {"logging.googleapis.com/trace": f"projects/{project}/traces/{trace_id}"}


def request_logger(logger: logging.Logger) -> Callable:
    """An HTTP middleware that logs every request (health checks at DEBUG to cut noise)."""

    async def middleware(request, call_next: Callable[..., Awaitable]):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            seconds = time.perf_counter() - start
            route = getattr(request.scope.get("route"), "path", request.url.path)
            level = logging.DEBUG if route == "/health" else logging.INFO
            if status >= 500:
                level = logging.ERROR
            log(
                logger,
                f"{request.method} {route} {status}",
                level,
                step="http",
                duration_ms=round(seconds * 1000, 1),
                route=route,
                httpRequest={
                    "requestMethod": request.method,
                    "requestUrl": request.url.path,
                    "status": status,
                    "latency": f"{seconds:.3f}s",
                    "userAgent": request.headers.get("user-agent", ""),
                },
                **trace_field(request.headers.get("x-cloud-trace-context")),
            )

    return middleware
