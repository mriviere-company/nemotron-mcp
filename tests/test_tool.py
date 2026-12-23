"""What a client is told about the tool, and what a scanner reads in the source."""

import ast
import asyncio
import inspect
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session

from nemotron_mcp import server

PARAMETERS = ["task", "file_paths", "reasoning_effort", "output_path", "edit_path", "quote"]
FIRST_WORDS = "Hand a large or repetitive task"


def listed_tools():
    async def main():
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            return (await session.list_tools()).tools
    return asyncio.run(main())


def decorated_function() -> ast.AsyncFunctionDef | ast.FunctionDef:
    """The function under @mcp.tool, as a tool that only reads server.py finds it."""
    tree = ast.parse(Path(server.__file__).read_text(encoding="utf-8"))
    found = [node for node in ast.walk(tree) if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef))
             and any(ast.unparse(d).startswith("mcp.tool(") for d in node.decorator_list)]
    assert len(found) == 1
    return found[0]


def test_a_client_sees_one_described_tool():
    tools = listed_tools()
    assert [t.name for t in tools] == ["delegate_to_nemotron"]
    tool = tools[0]
    assert tool.description.lstrip().startswith(FIRST_WORDS)
    assert list(tool.inputSchema["properties"]) == PARAMETERS and tool.inputSchema["required"] == ["task"]
    assert tool.inputSchema["title"] == "delegate_to_nemotronArguments"
    assert tool.annotations.destructiveHint and tool.annotations.title == "Delegate to Nemotron"


def test_the_source_shows_the_description_and_the_typed_parameters():
    function = decorated_function()
    assert (ast.get_docstring(function) or "").startswith(FIRST_WORDS)
    arguments = function.args
    assert [a.arg for a in arguments.args] == PARAMETERS and all(a.annotation for a in arguments.args)
    assert arguments.vararg is None and arguments.kwarg is None


def test_the_tool_and_the_synchronous_function_take_the_same_parameters():
    tool = getattr(server, decorated_function().name)
    assert inspect.signature(tool) == inspect.signature(server.delegate_to_nemotron)
