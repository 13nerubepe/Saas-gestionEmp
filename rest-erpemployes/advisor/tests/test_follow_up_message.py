"""US-08: the advisor drafts the message of a planned follow-up."""

from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from accounts.models import Membership
from accounts.tests.factories import MembershipFactory
from advisor import services
from advisor.facts import follow_up_facts
from advisor.models import AdvisorExchange
from advisor.prompts import FOLLOW_UP_PROMPT_VERSION, ReminderDraft
from advisor.tests.test_advisor import StubProvider, api_for, issued
from agents.llm import LLMUnavailable
from crm import services as crm
from crm.models import Client, FollowUp, Interaction

pytestmark = pytest.mark.django_db

TODAY = timezone.localdate()


def follow_up_for(client, reason="Present our new delivery offer"):
    return FollowUp.objects.create(
        company=client.company, client=client, due_date=TODAY, reason=reason, channel="whatsapp"
    )


def url(follow_up):
    return f"/api/v1/advisor/follow-ups/{follow_up.id}/message/"


@pytest.fixture
def stub(monkeypatch):
    def install(**kwargs):
        provider = StubProvider(**kwargs)
        monkeypatch.setattr(services, "get_provider", lambda: provider)
        return provider

    return install


@pytest.fixture
def founder():
    return MembershipFactory(company__country="CM", company__tax_id="M0123")


@pytest.fixture
def customer(founder):
    client = Client.objects.create(company=founder.company, name="Late SARL", status="active")
    issued(founder.company, client, 70000, issued_on=TODAY - timedelta(60), due_in_days=30)
    Interaction.objects.create(
        client=client,
        kind="call",
        occurred_at=timezone.now() - timedelta(days=3),
        summary="Promised to pay next week.",
    )
    return client


@pytest.fixture
def lead(founder):
    return Client.objects.create(
        company=founder.company, name="Lead Bakery", status="prospect", city="Yaoundé"
    )


def test_facts_for_a_prospect_never_contacted(founder, lead):
    founder.user.first_name = "Awa"
    founder.user.save()

    texts = [f.text for f in follow_up_facts(follow_up_for(lead), sender=founder.user)]

    assert "«Awa»" in texts[0] and "«Lead Bakery»" in texts[0] and "a prospect" in texts[0]
    assert "«Present our new delivery offer»" in texts[1]
    assert "first contact" in texts[2]
    assert not any(text.startswith("Account") for text in texts)  # nothing invoiced yet


def test_facts_for_a_client_give_history_and_account(founder, customer):
    texts = [f.text for f in follow_up_facts(follow_up_for(customer), sender=founder.user)]

    assert any("Promised to pay next week" in text for text in texts)
    assert any(text.startswith("Account: 1 invoices") and "70 000 XAF" in text for text in texts)


def test_draft_is_stored_with_facts_model_and_prompt_version(founder, lead, stub):
    provider = stub(
        result=ReminderDraft(message="  Bonjour, Awa de ...  ", cited=[1, 2, 9], subject="Hi")
    )
    follow_up = follow_up_for(lead)

    exchange = services.draft_follow_up_message(
        membership=founder, follow_up=follow_up, channel="whatsapp", tone="direct"
    )

    assert exchange.kind == AdvisorExchange.Kind.FOLLOW_UP
    assert exchange.follow_up == follow_up
    assert exchange.answer == "Bonjour, Awa de ..."
    assert exchange.subject == ""  # WhatsApp has no subject
    assert [fact["number"] for fact in exchange.cited_facts] == [1, 2]
    assert (exchange.model_name, exchange.prompt_version) == ("stub", FOLLOW_UP_PROMPT_VERSION)
    assert "Tone: direct" in provider.calls[0]["prompt"]
    assert "Never invent a price" in provider.calls[0]["system"]


def test_message_through_the_api_with_the_fake_model(founder, lead):
    follow_up = follow_up_for(lead)

    response = api_for(founder).post(url(follow_up), {"channel": "email"}, format="json")

    assert response.status_code == 201, response.data
    assert response.data["kind"] == "follow_up"
    assert response.data["follow_up_id"] == str(follow_up.id)
    assert response.data["subject"] == "Fake subject."


def test_done_follow_up_gets_no_message(founder, lead, stub):
    provider = stub(result=ReminderDraft(message="x", cited=[]))
    follow_up = follow_up_for(lead)
    crm.complete_follow_up(follow_up, user=founder.user, summary="Called, interested.")

    response = api_for(founder).post(url(follow_up), {"channel": "whatsapp"}, format="json")

    assert response.status_code == 409
    assert response.data["code"] == "follow_up_closed"
    assert provider.calls == []


def test_model_failure_saves_nothing(founder, lead, stub):
    stub(error=LLMUnavailable("overloaded"))

    response = api_for(founder).post(
        url(follow_up_for(lead)), {"channel": "whatsapp"}, format="json"
    )

    assert response.status_code == 503
    assert not AdvisorExchange.objects.exists()


def test_bad_tone_is_rejected(founder, lead):
    response = api_for(founder).post(
        url(follow_up_for(lead)), {"channel": "whatsapp", "tone": "angry"}, format="json"
    )
    assert response.status_code == 400


def test_founder_only_and_scoped(founder, lead):
    follow_up = follow_up_for(lead)
    employee = api_for(MembershipFactory(company=founder.company, role=Membership.Role.EMPLOYEE))
    intruder = api_for(MembershipFactory(company__country="CM"))

    assert employee.post(url(follow_up), {"channel": "whatsapp"}, format="json").status_code == 403
    assert intruder.post(url(follow_up), {"channel": "whatsapp"}, format="json").status_code == 404


def test_overdue_follow_up_says_how_late(founder, lead):
    follow_up = follow_up_for(lead)
    FollowUp.objects.filter(pk=follow_up.pk).update(due_date=TODAY - timedelta(days=4))
    follow_up.refresh_from_db()

    texts = [f.text for f in follow_up_facts(follow_up, sender=founder.user)]

    assert "(4 days ago)" in texts[1]


def test_facts_never_mention_another_client(founder, customer, lead):
    Interaction.objects.create(
        client=lead, kind="note", occurred_at=timezone.now(), summary="Lead private note."
    )

    texts = " ".join(f.text for f in follow_up_facts(follow_up_for(customer), sender=founder.user))

    assert "Lead private note" not in texts and "Lead Bakery" not in texts


def test_user_typed_city_is_quoted(founder, lead):
    texts = [f.text for f in follow_up_facts(follow_up_for(lead), sender=founder.user)]

    assert "(«Yaoundé», company)" in texts[0]


def test_email_draft_keeps_its_subject(founder, lead, stub):
    stub(result=ReminderDraft(message="Hello", cited=[1], subject=" Our delivery offer "))

    exchange = services.draft_follow_up_message(
        membership=founder, follow_up=follow_up_for(lead), channel="email", tone="friendly"
    )

    assert (exchange.subject, exchange.confidence) == ("Our delivery offer", "high")


def test_draft_citing_no_fact_is_low_confidence(founder, lead, stub):
    stub(result=ReminderDraft(message="Hello", cited=[42]))

    exchange = services.draft_follow_up_message(
        membership=founder, follow_up=follow_up_for(lead), channel="whatsapp", tone="friendly"
    )

    assert exchange.confidence == "low"


# US-07: the founder sends a draft by email, after validation.


def send_url(exchange):
    return f"/api/v1/advisor/exchanges/{exchange.id}/send-email/"


def test_follow_up_email_is_sent_only_after_approval_and_joins_the_history(
    founder, lead, django_capture_on_commit_callbacks
):
    api = api_for(founder)
    draft = api.post(url(follow_up_for(lead)), {"channel": "email"}, format="json").data
    exchange = AdvisorExchange.objects.get(pk=draft["id"])

    proposed = api.post(
        send_url(exchange),
        {"to": "lead@example.com", "subject": draft["subject"], "body": "Edited body."},
        format="json",
    )
    assert proposed.status_code == 201, proposed.data
    assert proposed.data["status"] == "pending"
    assert proposed.data["title"].startswith("Suivi — Lead Bakery")
    assert mail.outbox == [] and not lead.interactions.exists()

    with django_capture_on_commit_callbacks(execute=True):
        approved = api.post(
            f"/api/v1/agents/actions/{proposed.data['id']}/approve/", {}, format="json"
        )

    assert approved.data["status"] == "executed"
    assert mail.outbox[0].to == ["lead@example.com"]
    interaction = lead.interactions.get()
    assert interaction.kind == "email"
    assert interaction.summary.startswith(
        "Email envoyé à lead@example.com après votre validation : Fake subject."
    )
    assert "Edited body." in interaction.summary


def test_rejected_email_leaves_no_trace_in_the_history(founder, lead):
    api = api_for(founder)
    draft = api.post(url(follow_up_for(lead)), {"channel": "email"}, format="json").data
    exchange = AdvisorExchange.objects.get(pk=draft["id"])
    proposed = api.post(
        send_url(exchange), {"to": "lead@example.com", "subject": "S", "body": "B"}, format="json"
    ).data

    api.post(f"/api/v1/agents/actions/{proposed['id']}/reject/", {"reason": "No"}, format="json")

    assert mail.outbox == [] and not lead.interactions.exists()


def test_payment_reminder_can_be_proposed_by_email(founder, customer):
    invoice = customer.invoices.get()
    api = api_for(founder)
    draft = api.post(
        f"/api/v1/advisor/invoices/{invoice.id}/reminder/", {"channel": "email"}, format="json"
    ).data

    proposed = api.post(
        send_url(AdvisorExchange.objects.get(pk=draft["id"])),
        {"to": "late@example.com", "subject": "S", "body": "B"},
        format="json",
    )

    assert proposed.status_code == 201
    assert proposed.data["target_id"] == str(customer.id)
    assert invoice.number in proposed.data["title"]


def test_a_question_is_not_an_email_draft(founder, lead, stub):
    question = AdvisorExchange.objects.create(
        company=founder.company,
        user=founder.user,
        kind="question",
        language="fr",
        answer="x",
        confidence="low",
    )

    response = api_for(founder).post(
        send_url(question), {"to": "a@example.com", "subject": "S", "body": "B"}, format="json"
    )

    assert response.status_code == 409
    assert response.data["code"] == "not_an_email_draft"


def test_send_email_is_founder_only_and_scoped(founder, lead):
    draft = api_for(founder).post(url(follow_up_for(lead)), {"channel": "email"}, format="json")
    exchange_url = send_url(AdvisorExchange.objects.get(pk=draft.data["id"]))
    payload = {"to": "a@example.com", "subject": "S", "body": "B"}
    employee = api_for(MembershipFactory(company=founder.company, role=Membership.Role.EMPLOYEE))

    assert employee.post(exchange_url, payload, format="json").status_code == 403
    assert (
        api_for(MembershipFactory()).post(exchange_url, payload, format="json").status_code == 404
    )


def test_subject_on_several_lines_is_refused(founder, lead):
    draft = api_for(founder).post(url(follow_up_for(lead)), {"channel": "email"}, format="json")
    response = api_for(founder).post(
        send_url(AdvisorExchange.objects.get(pk=draft.data["id"])),
        {"to": "a@example.com", "subject": "Hello\nBcc: x@example.com", "body": "B"},
        format="json",
    )
    assert response.status_code == 400
    assert "subject" in response.data
