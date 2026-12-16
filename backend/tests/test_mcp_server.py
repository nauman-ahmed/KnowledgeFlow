"""MCP server, exercised through an in-memory MCP client (no LLM or embedding calls)."""

from unittest.mock import MagicMock, patch

from mcp import Client

from app.mcp_server import mcp
from app.rag.retriever import RetrievedChunk

CHUNK = RetrievedChunk(
    chunk_id="c1",
    document_id="d1",
    document_title="Compound Interest",
    document_filename="compound-interest.txt",
    content="The Rule of 72 estimates doubling time.",
    score=0.81234,
)


async def test_exposes_only_read_only_tools() -> None:
    async with Client(mcp) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == {"search_library", "list_documents"}
    assert all(t.annotations.read_only_hint for t in tools)


@patch("app.mcp_server.retrieve_chunks", return_value=[CHUNK])
@patch("app.mcp_server.get_session_factory")
async def test_search_returns_cited_excerpts(_factory, retrieve) -> None:
    async with Client(mcp) as client:
        result = await client.call_tool("search_library", {"query": "doubling time", "limit": 2})
    assert not result.is_error
    assert result.structured_content == {
        "query": "doubling time",
        "results": [
            {
                "document": "compound-interest.txt",
                "title": "Compound Interest",
                "score": 0.812,
                "text": "The Rule of 72 estimates doubling time.",
            }
        ],
    }
    assert retrieve.call_args.kwargs["top_k"] == 2


@patch("app.mcp_server.retrieve_chunks")
async def test_invalid_arguments_never_reach_retrieval(retrieve) -> None:
    async with Client(mcp) as client:
        empty = await client.call_tool("search_library", {"query": ""})
        too_many = await client.call_tool("search_library", {"query": "x", "limit": 500})
    assert empty.is_error and too_many.is_error
    retrieve.assert_not_called()


@patch("app.mcp_server.get_session_factory")
async def test_failures_do_not_leak_internal_details(factory) -> None:
    factory.return_value = MagicMock(side_effect=RuntimeError("password=hunter2 host=db"))
    async with Client(mcp) as client:
        result = await client.call_tool("search_library", {"query": "anything"})
    assert result.is_error
    assert "hunter2" not in str(result.content)
    assert "Could not search the library" in str(result.content)


async def test_list_documents_reads_the_database() -> None:
    async with Client(mcp) as client:
        result = await client.call_tool("list_documents", {})
    assert not result.is_error
    assert isinstance(result.structured_content["documents"], list)
