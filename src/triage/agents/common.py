"""Shared agent construction: instruction providers (bypass ADK {state} templating, so JSON
examples and ticket text are never template-expanded), callbacks, temperature 0."""
from __future__ import annotations

from google.adk import Agent
from google.genai import types

from .. import callbacks, config
from ..llm import make_model


def render(prompt_name: str, **subs: str) -> str:
    text = config.prompt(prompt_name).replace("{untrusted}", config.prompt("_untrusted").strip())
    for k, v in subs.items():
        text = text.replace("{" + k + "}", v)
    return text


def make_agent(name: str, role: str, instruction: str, tools: list | None = None, description: str = "") -> Agent:
    static = instruction
    return Agent(
        name=name,
        model=make_model(role),
        description=description,
        instruction=lambda _ctx: static,       # provider: no state templating
        tools=tools or [],
        generate_content_config=types.GenerateContentConfig(
            temperature=0.0, max_output_tokens=int(config.agent_model(role).get("max_tokens", 1500))),
        before_model_callback=callbacks.before_model,
        after_model_callback=callbacks.after_model,
        on_model_error_callback=callbacks.on_model_error,
        before_tool_callback=callbacks.before_tool if tools else None,
        after_tool_callback=callbacks.after_tool if tools else None,
        on_tool_error_callback=callbacks.on_tool_error if tools else None,
    )
