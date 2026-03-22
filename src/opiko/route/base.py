"""Abstract base class for query routers."""

from __future__ import annotations

import abc

from opiko.route.models import RouteDecision


class BaseRouter(abc.ABC):
    """Route a query to a search strategy."""

    @abc.abstractmethod
    async def route(self, query_text: str) -> RouteDecision: ...
