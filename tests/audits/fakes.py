"""A deterministic fake standing in for a real cheap-model client.

CLAUDE.md / the audits track charter: audits are built and tested against a
fake LLM client only — no test in this package may call a live API.
"""
from __future__ import annotations


class FakeLlmClient:
    """Returns one canned string for every ``complete`` call and records prompts."""

    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response
