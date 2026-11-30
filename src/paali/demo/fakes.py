"""Deterministic stand-ins for every external service, for tests and the offline simulator.

Each one implements the same protocol as the real client, so a conversation cannot tell
them apart. Unknown input behaves like a confused model: nothing heard, unclear, no match.
"""

from paali.domain.model import Language, NoteClass, NoteFields
from paali.language.replies import IssueUpdate, Reply, issue_update, normalise, yes_no
from paali.understand.decide import Update, YesNo
from paali.understand.extract import Heard, Intent, OpenIssueRef
from paali.understand.recall import Candidate
from paali.understand.review import NoteVerdict, RenderVerdict


class ScriptedExtractor:
    def __init__(self, table: dict[str, Heard]) -> None:
        self._table = {normalise(k): v for k, v in table.items()}
        self.calls: list[str] = []

    async def hear(
        self,
        text: str,
        language: Language,
        machine: str,
        open_issues: list[OpenIssueRef],
        draft: NoteFields | None = None,
        asked: str | None = None,
    ) -> Heard:
        self.calls.append(text)
        return self._table.get(normalise(text), Heard(Intent.OTHER, ()))


class KeywordDecider:
    """Only the keyword fast path; everything else is unclear, as if Jev were unsure."""

    async def yes_no(self, said: str, reply: str, safety: bool = False) -> YesNo:
        quick = yes_no(reply)
        return YesNo(quick or Reply.UNCLEAR, 1.0 if quick else 0.0, "keywords")

    async def issue_update(self, said: str, reply: str) -> Update:
        quick = issue_update(reply)
        return Update(quick or IssueUpdate.UNCLEAR, 1.0 if quick else 0.0, "keywords")


class TableTranslator:
    def __init__(self, table: dict[tuple[str, Language], str]) -> None:
        self._table = table

    async def translate(self, text: str, source: Language, target: Language) -> str | None:
        if source == target:
            return text
        return self._table.get((text, target))


class KeywordRecaller:
    """Matches a question to issues whose English summary shares one of its keywords."""

    def __init__(self, keywords: dict[str, tuple[str, ...]]) -> None:
        self._keywords = {normalise(k): v for k, v in keywords.items()}

    async def match(self, question: str, candidates: list[Candidate]) -> list[str]:
        wanted = self._keywords.get(normalise(question), ())
        return [c.issue_id for c in candidates if any(w in c.summary_en for w in wanted)][:3]


class PassingReviewer:
    name = "offline-review"

    async def check_note(
        self, transcript: list[str], fields: NoteFields, note_class: NoteClass
    ) -> NoteVerdict:
        return NoteVerdict(
            verdict="verified",
            problems=[],
            class_too_low=False,
            summary="Every field matches the transcript (offline check).",
        )

    async def check_rendering(
        self, source: str, source_lang: str, rendering: str, target_lang: str
    ) -> RenderVerdict:
        return RenderVerdict(faithful=True, problems=[])
