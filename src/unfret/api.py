from typing import Any

import asyncpg
from fastapi import FastAPI
from langgraph.graph.state import CompiledStateGraph


class UnfretAPI(FastAPI):
    """Custom FastAPI application for the Unfret API."""

    def __init__(self, *args: Any, openapi_extensions: dict[str, Any] | None = None, **kwargs: Any) -> None:
        """
        Initialize the Unfret API application.

        :param openapi_extensions: Top-level ``x-…`` fields of the OpenAPI document.
        """
        super().__init__(*args, **kwargs)
        self.openapi_extensions = openapi_extensions or {}
        self.graph: CompiledStateGraph | None = None  # set during lifespan; every skill (the deep tier)
        self.quick_graph: CompiledStateGraph | None = None  # set during lifespan; the quick tier
        self.db_pool: asyncpg.Pool | None = None  # set during lifespan

    def openapi(self) -> dict[str, Any]:
        """
        The OpenAPI document, with the top-level extensions given at construction.

        :return: The document.
        """
        schema = super().openapi()
        schema.update(self.openapi_extensions)
        return schema
