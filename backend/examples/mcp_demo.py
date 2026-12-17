"""A minimal MCP client: an AI model answers questions using KnowledgeFlow's MCP tools.

It starts the server as a local process, asks which tools exist, and lets the model
decide when to call them. This client contains no search code of its own.

    cd backend && python examples/mcp_demo.py
    python examples/mcp_demo.py "What does C/E mean above a bar of music?"
"""

import asyncio
import json
import logging
import sys
import textwrap

from mcp import Client, StdioServerParameters

from app.core.config import get_settings
from app.core.llm import get_openai_client

QUESTIONS = [
    "How long until my money doubles at 6% a year?",
    "I have a card at 22% and a small loan at 6%. Which do I clear first to pay less interest?",
    "What mortgage rate can I get today?",
]
SYSTEM = (
    "Answer only from the tools' results, in at most two short plain-text sentences, and name "
    "the source file. If the results don't answer the question, say the library doesn't cover it."
)
MAX_ROUNDS = 4
BOLD, DIM, CYAN, GREEN, YELLOW, END = (
    "\033[1m",
    "\033[2m",
    "\033[36m",
    "\033[32m",
    "\033[33m",
    "\033[0m",
)


def say(text: str = "", style: str = "", indent: str = "") -> None:
    for line in textwrap.wrap(text, 76) or [""]:
        print(f"{indent}{style}{line}{END if style else ''}", flush=True)


def show_result(data: dict) -> None:
    for hit in data.get("results", []):
        print(f"    {YELLOW}{hit['score']:.2f}{END}  {hit['document']}", flush=True)
    if "documents" in data:
        say(f"{len(data['documents'])} documents", DIM, "    ")


async def answer(client: Client, tools: list[dict], question: str) -> None:
    llm, model = get_openai_client(), get_settings().llm_chat_model
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    say()
    say(f"You: {question}", BOLD)
    for _ in range(MAX_ROUNDS):
        reply = await asyncio.to_thread(
            llm.chat.completions.create, model=model, messages=messages, tools=tools
        )
        message = reply.choices[0].message
        if not message.tool_calls:
            text = (message.content or "").replace("*", "").strip()
            say(f"AI:  {text}", GREEN)
            return
        messages.append(message.model_dump(exclude_none=True))
        for call in message.tool_calls:
            say(f"→ AI calls {call.function.name}({call.function.arguments})", CYAN, "  ")
            result = await client.call_tool(
                call.function.name, json.loads(call.function.arguments or "{}")
            )
            data = result.structured_content or {}
            show_result(data)
            content = json.dumps(data) if not result.is_error else str(result.content)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    say("Stopped: too many tool calls.", YELLOW)


async def main() -> None:
    logging.disable(logging.INFO)
    server = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"])
    say("Starting the KnowledgeFlow MCP server (stdio)...", DIM)
    async with Client(server) as client:
        found = (await client.list_tools()).tools
        say(f"Connected. The server offers {len(found)} tools:", DIM)
        for tool in found:
            say(tool.name, CYAN, "  ")
            say((tool.description or "").splitlines()[0], DIM, "    ")
        tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in found
        ]
        for question in sys.argv[1:] or QUESTIONS:
            await answer(client, tools, question)


if __name__ == "__main__":
    asyncio.run(main())
