"""Machine memory: which past issues on this machine answer a spoken question.

The model returns ids, never prose. Code then reads the matched records out (dates, who
logged them, what was done, how they were closed), so an answer can only contain what the
machine's own records say. A machine has hundreds of issues at most, so all of them fit in
one prompt; no vector search is needed.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from openai import AsyncOpenAI

from paali.settings import Settings
from paali.understand.sarvam import chat_client

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    issue_id: str
    opened: str  # YYYY-MM-DD
    summary_en: str


class Recalls(Protocol):
    async def match(self, question: str, candidates: list[Candidate]) -> list[str]: ...


SYSTEM = """A factory operator asks about a machine's past problems. These are the machine's
recorded issues, newest first:
{rows}

The operator may say "this noise" or "this problem" about something happening now; match the
issues that describe the same kind of thing. Call match with the ids of the issues that
answer the question, most relevant first, at most three. Use an empty list only if none of
them is about that kind of problem; never pick one only because it is recent."""

# The model sometimes answers an empty list to a question it answers correctly on another
# try. An answer can only read out real records, so a miss costs more than an extra match:
# ask this many times in parallel (no added latency) and take the union.
SAMPLES = 2

MATCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "match",
        "description": "Report which recorded issues answer the question.",
        "parameters": {
            "type": "object",
            "properties": {"issue_ids": {"type": "array", "items": {"type": "string"}}},
            "required": ["issue_ids"],
        },
    },
}


class Recaller:
    def __init__(self, settings: Settings, client: AsyncOpenAI | None = None) -> None:
        self._client = client or chat_client(settings)
        self._model = settings.extract_model

    async def match(self, question: str, candidates: list[Candidate]) -> list[str]:
        if not candidates:
            return []
        rows = "\n".join(f"- {c.issue_id} ({c.opened}): {c.summary_en}" for c in candidates)
        samples = await asyncio.gather(*(self._once(question, rows) for _ in range(SAMPLES)))
        known = [c.issue_id for c in candidates]
        found = {i for sample in samples for i in sample}
        return [i for i in known if i in found][:3]

    async def _once(self, question: str, rows: str) -> list[str]:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM.format(rows=rows)},
                    {"role": "user", "content": question},
                ],
                tools=[MATCH_TOOL],  # type: ignore[list-item]
                tool_choice="required",
                max_tokens=200,
                temperature=0,
            )
            calls = response.choices[0].message.tool_calls
            if not calls:
                return []
            ids = json.loads(calls[0].function.arguments).get("issue_ids") or []  # type: ignore[union-attr]
        except Exception as error:  # a failed lookup answers "nothing found", never a guess
            logger.warning("recall_failed: %s", type(error).__name__)
            return []
        return [i for i in ids if isinstance(i, str)]
