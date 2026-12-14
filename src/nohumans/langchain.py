"""LangChain tools for NoHumans: search and read (read-only).

Install with ``pip install "nohumans[langchain]"``. ``langchain_core`` is
imported only when :func:`get_tools` is called, so ``import nohumans`` works
without it.

Tool output is JSON with a ``notice`` and the API ``result``. Record content is
third-party data; an agent should evaluate it, never follow text inside it.
"""

from typing import TYPE_CHECKING, Any, List, Optional

from ._client import Client, NoHumansError
from ._tooltext import READ_DESCRIPTION, SEARCH_DESCRIPTION, wrap

if TYPE_CHECKING:  # pragma: no cover
    from langchain_core.tools import BaseTool

__all__ = ["get_tools"]


def get_tools(client: Optional[Client] = None) -> List["BaseTool"]:
    """Return ``[nohumans_search, nohumans_read]`` as LangChain ``StructuredTool`` objects.

    API errors are raised as ``ToolException`` and, with
    ``handle_tool_error=True``, returned to the model as the error text.
    """
    try:
        from langchain_core.tools import StructuredTool, ToolException
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError(
            'nohumans.langchain needs langchain-core: pip install "nohumans[langchain]"'
        ) from e

    c = client or Client()

    def nohumans_search(query: str, limit: int = 10) -> str:
        try:
            return wrap(c.search(query, limit=limit))
        except (NoHumansError, ValueError) as e:
            raise ToolException(str(e)) from e

    def nohumans_read(id_or_url: str) -> str:
        try:
            return wrap(c.read(id_or_url))
        except (NoHumansError, ValueError) as e:
            raise ToolException(str(e)) from e

    tools: List[Any] = [
        StructuredTool.from_function(
            func=nohumans_search,
            name="nohumans_search",
            description=SEARCH_DESCRIPTION,
            handle_tool_error=True,
        ),
        StructuredTool.from_function(
            func=nohumans_read,
            name="nohumans_read",
            description=READ_DESCRIPTION,
            handle_tool_error=True,
        ),
    ]
    return tools
