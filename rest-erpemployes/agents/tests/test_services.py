import pytest

from accounts.tests.factories import MembershipFactory
from agents.llm import LLMUnavailable
from agents.llm.fake import FakeProvider
from agents.models import Answer, Conversation, Query
from agents.prompts import LegalAnswer
from agents.services import ask_legal_question, legal_confidence
from agents.tests.conftest import TRIAL_PERIOD, TRIAL_PERIOD_QUESTION

pytestmark = pytest.mark.usefixtures("legal_texts")


def fake_answer(monkeypatch, **fields):
    defaults = {"answer": "Six months at most.", "cited": [1], "confidence": "high"}
    answer = LegalAnswer(**(defaults | fields))
    monkeypatch.setattr(FakeProvider, "generate_json", lambda self, **kw: answer)


def test_answer_is_saved_with_its_sources(monkeypatch):
    fake_answer(monkeypatch)
    membership = MembershipFactory()

    answer = ask_legal_question(membership=membership, question=TRIAL_PERIOD_QUESTION)

    assert answer.text == "Six months at most."
    assert answer.found_sources
    assert [s.legal_reference.citation for s in answer.sources.all()] == [TRIAL_PERIOD["citation"]]
    conversation = answer.query.conversation
    assert (conversation.company, conversation.user) == (membership.company, membership.user)


def test_unknown_or_repeated_citations_are_ignored(monkeypatch):
    fake_answer(monkeypatch, cited=[1, 1, 0, 7])

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert answer.sources.count() == 1


def test_answer_citing_nothing_has_no_sources(monkeypatch):
    fake_answer(monkeypatch, answer="The passages do not cover this.", cited=[])

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert not answer.found_sources
    assert answer.sources.count() == 0
    assert answer.model_name == "fake"


def test_no_relevant_text_means_no_generation(monkeypatch):
    def must_not_be_called(self, **kwargs):
        raise AssertionError("the model must not answer without sources")

    monkeypatch.setattr(FakeProvider, "generate_json", must_not_be_called)

    answer = ask_legal_question(
        membership=MembershipFactory(), question="How do I register a trademark?"
    )

    assert not answer.found_sources
    assert answer.sources.count() == 0
    assert answer.text


def test_provider_failure_saves_nothing(monkeypatch):
    def fail(self, **kwargs):
        raise LLMUnavailable("timeout")

    monkeypatch.setattr(FakeProvider, "generate_json", fail)

    with pytest.raises(LLMUnavailable):
        ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert not Conversation.objects.exists()
    assert not Query.objects.exists()
    assert not Answer.objects.exists()


# US-16 / US-20: confidence is the model's estimate, capped by the code.


def test_close_cited_passage_keeps_the_model_confidence(monkeypatch, settings):
    settings.LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE = 0.7  # every fake match is "close"
    fake_answer(monkeypatch, confidence="high")

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert (answer.confidence, answer.referral) == ("high", False)


def test_far_cited_passage_caps_confidence_at_medium(monkeypatch, settings):
    settings.LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE = 0.0  # every fake match is "far"
    fake_answer(monkeypatch, confidence="high")

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert (answer.confidence, answer.referral) == ("medium", False)


@pytest.mark.parametrize("confidence", ["medium", "low"])
def test_far_passage_leaves_a_lower_model_confidence_unchanged(monkeypatch, settings, confidence):
    settings.LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE = 0.0
    fake_answer(monkeypatch, confidence=confidence)

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert answer.confidence == confidence


@pytest.mark.parametrize(("distance", "expected"), [(0.30, "high"), (0.3001, "medium")])
def test_high_confidence_threshold_is_inclusive(settings, distance, expected):
    settings.LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE = 0.30
    passage = type("Passage", (), {"distance": distance})()

    assert legal_confidence("high", [passage]) == expected


def test_no_valid_citation_means_low_confidence_and_a_referral(monkeypatch):
    fake_answer(monkeypatch, confidence="high", cited=[9])

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert (answer.confidence, answer.referral) == ("low", True)


def test_model_doubt_is_kept_and_refers_to_a_lawyer(monkeypatch):
    fake_answer(monkeypatch, confidence="low")

    answer = ask_legal_question(membership=MembershipFactory(), question=TRIAL_PERIOD_QUESTION)

    assert (answer.confidence, answer.referral) == ("low", True)
    assert answer.found_sources  # sources are still shown


def test_no_relevant_text_is_low_confidence(monkeypatch):
    answer = ask_legal_question(
        membership=MembershipFactory(), question="How do I register a trademark?"
    )

    assert (answer.confidence, answer.referral) == ("low", True)
