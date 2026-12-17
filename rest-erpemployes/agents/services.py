import hashlib
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from rest_framework import status
from rest_framework.exceptions import APIException

from agents.jurisdictions import applicable_jurisdictions
from agents.llm import get_provider
from agents.models import (
    Answer,
    AuditLogEntry,
    Conversation,
    LegalReference,
    ProposedAction,
    Query,
    Source,
)
from agents.prompts import (
    PROMPT_VERSION,
    LegalAnswer,
    build_legal_prompt,
    build_legal_system_prompt,
)
from agents.selectors import search_legal_references
from agents.signals import action_executed

logger = logging.getLogger(__name__)

Confidence = Answer.Confidence


def legal_confidence(model_confidence, cited):
    """US-16: the model's estimate, capped by what the code can check.

    - No valid citation: low, whatever the model says.
    - The closest cited passage is far from the question: at most medium.
    """
    if not cited:
        return Confidence.LOW
    closest = min(reference.distance for reference in cited)
    if (
        model_confidence == Confidence.HIGH
        and closest > settings.LEGAL_HIGH_CONFIDENCE_MAX_DISTANCE
    ):
        return Confidence.MEDIUM
    return Confidence(model_confidence)


def ask_legal_question(*, membership, question, conversation=None):
    """Answer a legal question from the texts applicable to the company.

    Every model call happens before anything is written, so a provider failure
    (LLMUnavailable) leaves no half-saved question behind.
    """
    user, company = membership.user, membership.company
    language = user.language
    provider = get_provider()

    [embedding] = provider.embed([question], for_query=True)
    references = search_legal_references(
        embedding=embedding, jurisdictions=applicable_jurisdictions(company.country)
    )

    if references:
        result = provider.generate_json(
            system=build_legal_system_prompt(language),
            prompt=build_legal_prompt(question, references),
            schema=LegalAnswer,
        )
        text = result.answer
        # Keep only numbers that point to a passage we actually sent, once each.
        cited = [
            references[number - 1]
            for number in dict.fromkeys(result.cited)
            if 1 <= number <= len(references)
        ]
        confidence = legal_confidence(result.confidence, cited)
    else:
        # Nothing relevant: do not let the model improvise without sources.
        with translation.override(language):
            text = _(
                "No applicable legal text was found for this question. "
                "Consult a legal professional before deciding."
            )
        cited, confidence = [], Confidence.LOW

    with transaction.atomic():
        if conversation is None:
            conversation = Conversation.objects.create(
                company=company, user=user, title=question[:255]
            )
        query = Query.objects.create(conversation=conversation, text=question, language=language)
        answer = Answer.objects.create(
            query=query,
            text=text,
            # Passages may be retrieved yet judged irrelevant by the model.
            found_sources=bool(cited),
            confidence=confidence,
            # US-20: a fragile answer sends the founder to a lawyer.
            referral=confidence == Confidence.LOW,
            model_name=provider.model_name if references else "",
            prompt_version=PROMPT_VERSION if references else "",
        )
        Source.objects.bulk_create(
            Source(answer=answer, legal_reference=ref, rank=rank, distance=ref.distance)
            for rank, ref in enumerate(cited, start=1)
        )
    return answer


def _content_hash(article):
    text = "\n".join([article["citation"], article.get("title", ""), article["content"]])
    return hashlib.sha256(text.encode()).hexdigest()


def load_legal_references(articles):
    """Create or update passages, then embed those whose text changed.

    `articles` are dicts with jurisdiction, citation, content and optionally
    title, source_url, effective_date. Returns (created, updated, embedded).
    """
    created = updated = 0
    to_embed = []
    for article in articles:
        content_hash = _content_hash(article)
        reference, was_created = LegalReference.objects.update_or_create(
            jurisdiction=article["jurisdiction"],
            citation=article["citation"],
            defaults={
                "title": article.get("title", ""),
                "content": article["content"],
                "source_url": article.get("source_url", ""),
                "effective_date": article.get("effective_date"),
            },
        )
        created += was_created
        updated += not was_created
        if reference.embedding is None or reference.content_hash != content_hash:
            reference.content_hash = content_hash
            to_embed.append(reference)

    if to_embed:
        vectors = get_provider().embed(
            [f"{ref.citation}\n{ref.title}\n{ref.content}" for ref in to_embed], for_query=False
        )
        for reference, vector in zip(to_embed, vectors, strict=True):
            reference.embedding = vector
        LegalReference.objects.bulk_update(to_embed, ["embedding", "content_hash"])
    return created, updated, len(to_embed)


# US-07: actions proposed by agents, validated by the founder.
#
# Every transition locks the row, checks the current status, moves it and
# writes an AuditLogEntry, in one transaction. The external effect (sending
# the email) runs only from `approved`, so nothing leaves without a decision.

Status = ProposedAction.Status
Event = AuditLogEntry.Event


class InvalidActionState(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = gettext_lazy("This action can no longer change.")
    default_code = "invalid_action_state"


def _log(action, event, user, **detail):
    AuditLogEntry.objects.create(
        company=action.company, action=action, event=event, actor=user, detail=detail
    )


def _locked(action, *expected):
    action = ProposedAction.objects.select_for_update().get(pk=action.pk)
    if action.status not in expected:
        raise InvalidActionState()
    return action


@transaction.atomic
def propose_email(
    *, company, user, agent, title, to, subject, body, target=("", ""), source=("", "")
):
    """An email an agent prepared, waiting for the founder's decision."""
    action = ProposedAction.objects.create(
        company=company,
        agent=agent,
        kind=ProposedAction.Kind.SEND_EMAIL,
        title=title[:255],
        payload={"to": to, "subject": subject, "body": body},
        target_type=target[0],
        target_id=str(target[1]),
        source_type=source[0],
        source_id=str(source[1]),
        proposed_by=user,
    )
    _log(action, Event.PROPOSED, user, agent=agent)
    return action


def approve_action(action, *, user, subject=None, body=None):
    """The founder agrees, possibly after editing the text; then it runs."""
    with transaction.atomic():
        action = _locked(action, Status.PENDING)
        edited = []
        for field, value in (("subject", subject), ("body", body)):
            if value is not None and value != action.payload.get(field):
                action.payload[field] = value
                edited.append(field)
        action.status = Status.APPROVED
        action.decided_by, action.decided_at = user, timezone.now()
        action.save()
        _log(action, Event.APPROVED, user, edited=edited)
    return execute_action(action, user=user)


@transaction.atomic
def reject_action(action, *, user, reason=""):
    action = _locked(action, Status.PENDING)
    action.status = Status.REJECTED
    action.decided_by, action.decided_at = user, timezone.now()
    action.rejection_reason = reason[:500]
    action.save()
    _log(action, Event.REJECTED, user, reason=action.rejection_reason)
    return action


@transaction.atomic
def execute_action(action, *, user):
    """Run an approved action. A failure keeps it approved, with the error.

    The row stays locked while the email is handed to the mail server, so
    two clicks on "retry" cannot send it twice.
    """
    action = _locked(action, Status.APPROVED)
    action.attempts += 1
    try:
        _send_email(action, reply_to=user.email)
    except Exception as exc:  # noqa: BLE001 - any mail failure is reported, not raised
        logger.warning("Action %s failed: %s", action.pk, exc)
        action.last_error = str(exc)[:500] or exc.__class__.__name__
        action.save()
        _log(action, Event.FAILED, user, error=action.last_error, attempt=action.attempts)
        return action
    action.status = Status.EXECUTED
    action.executed_at = timezone.now()
    action.last_error = ""
    action.save()
    _log(action, Event.EXECUTED, user, attempt=action.attempts)
    # Business apps record the effect (e.g. crm adds an Interaction) once the
    # "executed" state is committed: a failing receiver must never roll it
    # back, or a retry would send the email a second time.
    transaction.on_commit(lambda: _announce_executed(action, user))
    return action


def _announce_executed(action, user):
    for receiver, result in action_executed.send_robust(
        sender=ProposedAction, action=action, user=user
    ):
        if isinstance(result, Exception):
            logger.error("Action %s was executed but %s failed: %r", action.pk, receiver, result)


def _send_email(action, *, reply_to):
    payload = action.payload
    EmailMessage(
        subject=payload["subject"],
        body=payload["body"],
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[payload["to"]],
        reply_to=[reply_to] if reply_to else None,
    ).send(fail_silently=False)
