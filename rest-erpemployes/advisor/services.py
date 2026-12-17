"""The advisor agent: answers about money and clients, drafts payment reminders.

Same discipline as the legal agent (agents/services.py):
- figures come from the facts (advisor/facts.py), computed by code;
- the model call happens before anything is written, so a provider failure
  (LLMUnavailable) leaves nothing half-saved;
- cited fact numbers are checked against the facts sent;
- confidence is capped by the code: no valid citation means low confidence,
  and low confidence means a referral to a chartered accountant.
Nothing leaves the application: a reminder is a draft the founder sends.
"""

from dataclasses import asdict

from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from rest_framework import status
from rest_framework.exceptions import APIException

from advisor.facts import company_facts, follow_up_facts, invoice_facts
from advisor.models import AdvisorExchange
from advisor.prompts import (
    ADVISOR_PROMPT_VERSION,
    ADVISOR_SYSTEM_PROMPT,
    FOLLOW_UP_PROMPT_VERSION,
    FOLLOW_UP_SYSTEM_PROMPT,
    REMINDER_SYSTEM_PROMPT,
    AdvisorAnswer,
    ReminderDraft,
    build_advisor_prompt,
    build_follow_up_prompt,
    build_reminder_prompt,
    system_prompt,
)
from agents import services as agents
from agents.llm import get_provider
from billing.models import Invoice
from crm.models import FollowUp
from crm.receivers import CLIENT_TARGET
from crm.services import FollowUpClosed

Confidence = AdvisorExchange.Confidence


class NothingToRemind(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = gettext_lazy("Only an issued invoice with a balance due can be reminded.")
    default_code = "nothing_to_remind"


class NotAnEmailDraft(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = gettext_lazy("Only a reminder or a follow-up message can be sent by email.")
    default_code = "not_an_email_draft"


def _cited(numbers, facts):
    """The facts behind valid numbers, once each, in the order cited."""
    return [
        {"number": number, **asdict(facts[number - 1])}
        for number in dict.fromkeys(numbers)
        if 1 <= number <= len(facts)
    ]


def ask_advisor(*, membership, question):
    user, company = membership.user, membership.company
    language = user.language
    facts = company_facts(company)

    if facts:
        provider = get_provider()
        result = provider.generate_json(
            system=system_prompt(ADVISOR_SYSTEM_PROMPT, language),
            prompt=build_advisor_prompt(question, facts),
            schema=AdvisorAnswer,
        )
        text, cited = result.answer, _cited(result.cited, facts)
        # The model's own estimate, lowered when it cites nothing we sent.
        confidence = result.confidence if cited else Confidence.LOW
        model_name, prompt_version = provider.model_name, ADVISOR_PROMPT_VERSION
    else:
        # No invoice and no client yet: no model call, nothing to ground advice on.
        with translation.override(language):
            text = _(
                "There is no data to analyse yet. Record your clients, invoices and "
                "payments in the application, then ask again."
            )
        cited, confidence, model_name, prompt_version = [], Confidence.LOW, "", ""

    return AdvisorExchange.objects.create(
        company=company,
        user=user,
        kind=AdvisorExchange.Kind.QUESTION,
        question=question,
        language=language,
        answer=text,
        confidence=confidence,
        referral=confidence == Confidence.LOW,
        cited_facts=cited,
        fact_count=len(facts),
        model_name=model_name,
        prompt_version=prompt_version,
    )


def draft_payment_reminder(*, membership, invoice, channel, tone):
    """A reminder for an unpaid invoice, for the founder to review and send."""
    if (
        invoice.kind != Invoice.Kind.INVOICE
        or invoice.status != Invoice.Status.ISSUED
        or invoice.balance_due <= 0
    ):
        raise NothingToRemind()

    user, company = membership.user, membership.company
    language = user.language
    facts = invoice_facts(invoice)
    provider = get_provider()
    result = provider.generate_json(
        system=system_prompt(REMINDER_SYSTEM_PROMPT, language),
        prompt=build_reminder_prompt(facts, channel=channel, tone=tone),
        schema=ReminderDraft,
    )
    message = result.message.strip()
    # The reference the client needs to pay: never left to the model's goodwill.
    if invoice.number not in message:
        message = f"{message}\n\n{invoice.number}"

    return AdvisorExchange.objects.create(
        company=company,
        user=user,
        kind=AdvisorExchange.Kind.REMINDER,
        question=f"{channel} / {tone}",
        invoice=invoice,
        language=language,
        subject=result.subject.strip() if channel == "email" else "",
        answer=message,
        confidence=Confidence.HIGH,
        cited_facts=_cited(result.cited, facts),
        fact_count=len(facts),
        model_name=provider.model_name,
        prompt_version=ADVISOR_PROMPT_VERSION,
    )


def draft_follow_up_message(*, membership, follow_up, channel, tone):
    """US-08: the message for a planned follow-up, for the founder to review and send."""
    if follow_up.status != FollowUp.Status.OPEN:
        raise FollowUpClosed()

    user, company = membership.user, membership.company
    language = user.language
    facts = follow_up_facts(follow_up, sender=user)
    provider = get_provider()
    result = provider.generate_json(
        system=system_prompt(FOLLOW_UP_SYSTEM_PROMPT, language),
        prompt=build_follow_up_prompt(facts, channel=channel, tone=tone),
        schema=ReminderDraft,
    )
    cited = _cited(result.cited, facts)

    return AdvisorExchange.objects.create(
        company=company,
        user=user,
        kind=AdvisorExchange.Kind.FOLLOW_UP,
        question=f"{channel} / {tone}",
        follow_up=follow_up,
        language=language,
        subject=result.subject.strip() if channel == "email" else "",
        answer=result.message.strip(),
        # A draft citing none of the facts is not grounded: flag it.
        confidence=Confidence.HIGH if cited else Confidence.LOW,
        cited_facts=cited,
        fact_count=len(facts),
        model_name=provider.model_name,
        prompt_version=FOLLOW_UP_PROMPT_VERSION,
    )


def propose_draft_email(*, membership, exchange, to, subject, body):
    """US-07: the founder wants the draft sent by the application.

    It becomes a pending ProposedAction: nothing leaves until approved.
    """
    if exchange.kind == AdvisorExchange.Kind.REMINDER and exchange.invoice:
        client = exchange.invoice.client
        with translation.override(membership.user.language):
            title = _("Payment reminder %(number)s — %(client)s") % {
                "number": exchange.invoice.number,
                "client": client.name,
            }
    elif exchange.kind == AdvisorExchange.Kind.FOLLOW_UP and exchange.follow_up:
        client = exchange.follow_up.client
        with translation.override(membership.user.language):
            title = _("Follow-up — %(client)s: %(reason)s") % {
                "client": client.name,
                "reason": exchange.follow_up.reason,
            }
    else:
        raise NotAnEmailDraft()
    return agents.propose_email(
        company=membership.company,
        user=membership.user,
        agent="advisor",
        title=title,
        to=to,
        subject=subject,
        body=body,
        target=(CLIENT_TARGET, client.id),
        source=("advisor.exchange", exchange.id),
    )
