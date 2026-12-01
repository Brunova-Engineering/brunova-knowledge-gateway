import asyncio

from mcp import Client

from app import presence
from app.mcp_server import TOOL_CAPABILITIES, mcp_server


def _capture_presence_tools():
    registered = {}

    class Server:
        def tool(self):
            def register(function):
                registered[function.__name__] = function
                return function

            return register

    presence.register_presence_tools(Server())
    return registered


def test_presence_project_metadata_and_learning_tool_schemas():
    async def scenario():
        async with Client(mcp_server) as client:
            return await client.list_tools()

    tools = {tool.name: tool for tool in asyncio.run(scenario()).tools}
    idea_schema = tools["presence_add_idea"].input_schema
    properties = idea_schema["properties"]
    assert not {"project_origin", "project_evidence", "claim_type", "next_action", "plan_version"} & set(idea_schema["required"])
    assert properties["project_origin"]["anyOf"][0]["enum"] == ["JORGE", "DEV01_HQ"]
    assert properties["project_evidence"]["anyOf"][0]["maxLength"] == 500
    assert properties["claim_type"]["anyOf"][0]["enum"] == ["DEMONSTRATED", "EXTENSION"]
    assert properties["next_action"]["anyOf"][0]["maxLength"] == 250
    assert properties["plan_version"]["anyOf"][0]["type"] == "integer"
    assert tools["presence_get_learning"].input_schema["properties"] == {}
    assert TOOL_CAPABILITIES["presence_get_learning"] == "read"


def test_presence_add_idea_passes_optional_metadata_and_keeps_legacy_payload(monkeypatch):
    calls = []

    async def fake_request(method, path, body=None):
        calls.append((method, path, body))
        return "receipt"

    monkeypatch.setattr(presence, "_request", fake_request)
    tools = _capture_presence_tools()
    common = {
        "command_id": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "source_url": "https://example.com/source", "source_note": "Original page read and checked.",
    }

    async def scenario():
        await tools["presence_add_idea"](**common)
        await tools["presence_add_idea"](
            **common, project_origin="JORGE", project_evidence="Observed in the project source.",
            claim_type="DEMONSTRATED", next_action="Summarize the result.", plan_version=3,
        )

    asyncio.run(scenario())
    assert calls[0] == ("POST", "/ideas", {
        "commandId": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "sourceUrl": "https://example.com/source", "sourceNote": "Original page read and checked.",
    })
    assert calls[1][2] == {
        "commandId": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "sourceUrl": "https://example.com/source", "sourceNote": "Original page read and checked.",
        "projectOrigin": "JORGE", "projectEvidence": "Observed in the project source.",
        "claimType": "DEMONSTRATED", "nextAction": "Summarize the result.", "planVersion": 3,
    }


def test_presence_get_learning_calls_read_only_aggregate_route(monkeypatch):
    calls = []

    async def fake_request(method, path, body=None):
        calls.append((method, path, body))
        return "aggregate"

    monkeypatch.setattr(presence, "_request", fake_request)
    tools = _capture_presence_tools()
    assert asyncio.run(tools["presence_get_learning"]()) == "aggregate"
    assert calls == [("GET", "/learning", None)]
