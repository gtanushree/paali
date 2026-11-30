"""The external services a conversation needs, bundled, real or offline."""

from dataclasses import dataclass

from paali.render.note import Renderer
from paali.settings import Settings
from paali.understand.decide import Decider, Decides
from paali.understand.extract import Extractor, Hears
from paali.understand.recall import Recaller, Recalls
from paali.understand.review import Reviewer, Reviews
from paali.understand.translate import SarvamTranslator, Translates


@dataclass(frozen=True)
class Services:
    extractor: Hears
    decider: Decides
    translator: Translates
    recaller: Recalls
    reviewer: Reviews | None
    reviewer_name: str

    @property
    def renderer(self) -> Renderer:
        return Renderer(self.translator)


def live(settings: Settings) -> Services:
    reviewer = Reviewer(settings) if settings.anthropic_api_key.get_secret_value() else None
    return Services(
        extractor=Extractor(settings),
        decider=Decider(settings),
        translator=SarvamTranslator(settings),
        recaller=Recaller(settings),
        reviewer=reviewer,
        reviewer_name=settings.review_model,
    )


def offline() -> Services:
    from paali.demo import scenario
    from paali.demo.fakes import (
        KeywordDecider,
        KeywordRecaller,
        PassingReviewer,
        ScriptedExtractor,
        TableTranslator,
    )

    return Services(
        extractor=ScriptedExtractor(scenario.EXTRACTIONS),
        decider=KeywordDecider(),
        translator=TableTranslator(scenario.TRANSLATIONS),
        recaller=KeywordRecaller(scenario.RECALL_KEYWORDS),
        reviewer=PassingReviewer(),
        reviewer_name="offline-review",
    )
