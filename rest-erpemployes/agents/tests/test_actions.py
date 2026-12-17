"""US-07: actions proposed by agents go out only after the founder's decision."""

import pytest
from django.core import mail
from django.core.mail import EmailMessage
from rest_framework.test import APIClient

from accounts.models import Membership
from accounts.tenancy import COMPANY_HEADER
from accounts.tests.factories import MembershipFactory
from agents import services
from agents.models import AuditLogEntry, ProposedAction
from agents.signals import action_executed

pytestmark = pytest.mark.django_db


@pytest.fixture
def founder():
    return MembershipFactory()


def propose(membership, **overrides):
    fields = {
        "company": membership.company,
        "user": membership.user,
        "agent": "advisor",
        "title": "Reminder FA-1 — Client",
        "to": "client@example.com",
        "subject": "Invoice FA-1",
        "body": "Hello, a reminder.",
    } | overrides
    return services.propose_email(**fields)


def events(action):
    return list(action.log.values_list("event", flat=True))


def test_proposed_email_waits_and_sends_nothing(founder):
    action = propose(founder)

    assert action.status == "pending"
    assert events(action) == ["proposed"]
    assert mail.outbox == []


def test_approval_sends_the_edited_email_and_logs_each_step(founder):
    action = propose(founder)

    action = services.approve_action(action, user=founder.user, body="Hello, edited.")

    assert action.status == "executed" and action.executed_at
    assert events(action) == ["proposed", "approved", "executed"]
    assert action.log.get(event="approved").detail == {"edited": ["body"]}
    [sent] = mail.outbox
    assert (sent.to, sent.subject, sent.body) == (
        ["client@example.com"],
        "Invoice FA-1",
        "Hello, edited.",
    )
    assert sent.reply_to == [founder.user.email]


def test_rejected_action_sends_nothing_and_is_final(founder):
    action = services.reject_action(propose(founder), user=founder.user, reason="Wrong tone")

    assert (action.status, action.rejection_reason) == ("rejected", "Wrong tone")
    assert events(action) == ["proposed", "rejected"]
    with pytest.raises(services.InvalidActionState):
        services.approve_action(action, user=founder.user)
    assert mail.outbox == []


def test_executed_action_cannot_change(founder):
    action = services.approve_action(propose(founder), user=founder.user)

    for transition in (services.approve_action, services.reject_action, services.execute_action):
        with pytest.raises(services.InvalidActionState):
            transition(action, user=founder.user)
    assert len(mail.outbox) == 1


def test_pending_action_cannot_run_without_approval(founder):
    with pytest.raises(services.InvalidActionState):
        services.execute_action(propose(founder), user=founder.user)
    assert mail.outbox == []


def test_failed_send_stays_approved_and_can_be_retried(founder, monkeypatch):
    def refuse(self, fail_silently=False):
        raise ConnectionRefusedError("SMTP server unreachable")

    monkeypatch.setattr(EmailMessage, "send", refuse)
    action = services.approve_action(propose(founder), user=founder.user)

    assert (action.status, action.attempts) == ("approved", 1)
    assert action.last_error == "SMTP server unreachable"
    assert events(action) == ["proposed", "approved", "failed"]

    monkeypatch.undo()
    action = services.execute_action(action, user=founder.user)

    assert (action.status, action.attempts, action.last_error) == ("executed", 2, "")
    assert events(action) == ["proposed", "approved", "failed", "executed"]
    assert len(mail.outbox) == 1


def test_audit_log_is_append_only(founder):
    entry = propose(founder).log.get()

    entry.detail = {"forged": True}
    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        entry.delete()
    with pytest.raises(PermissionError):
        AuditLogEntry.objects.filter(pk=entry.pk).update(event="executed")
    with pytest.raises(PermissionError):
        AuditLogEntry.objects.filter(pk=entry.pk).delete()
    assert AuditLogEntry.objects.get(pk=entry.pk).detail == {"agent": "advisor"}


# API


def api_for(membership):
    api = APIClient()
    api.force_authenticate(membership.user)
    api.credentials(
        **{f"HTTP_{COMPANY_HEADER.upper().replace('-', '_')}": str(membership.company.id)}
    )
    return api


def test_founder_lists_pending_actions_and_approves_through_the_api(founder):
    action = propose(founder)
    services.reject_action(propose(founder), user=founder.user)
    api = api_for(founder)

    pending = api.get("/api/v1/agents/actions/?status=pending")
    assert [row["id"] for row in pending.data["results"]] == [str(action.id)]
    assert pending.data["results"][0]["payload"]["to"] == "client@example.com"

    response = api.post(
        f"/api/v1/agents/actions/{action.id}/approve/", {"subject": "New subject"}, format="json"
    )
    assert response.status_code == 200, response.data
    assert response.data["status"] == "executed"
    assert [step["event"] for step in response.data["log"]] == ["proposed", "approved", "executed"]
    assert mail.outbox[0].subject == "New subject"

    again = api.post(f"/api/v1/agents/actions/{action.id}/reject/", {}, format="json")
    assert again.status_code == 409
    assert again.data["code"] == "invalid_action_state"


def test_retry_through_the_api(founder, monkeypatch):
    monkeypatch.setattr(EmailMessage, "send", lambda self, **kw: (_ for _ in ()).throw(OSError()))
    action = services.approve_action(propose(founder), user=founder.user)
    monkeypatch.undo()

    response = api_for(founder).post(f"/api/v1/agents/actions/{action.id}/retry/")

    assert response.status_code == 200
    assert response.data["status"] == "executed"


def test_actions_are_founder_only_and_scoped(founder):
    action = propose(founder)
    employee = api_for(MembershipFactory(company=founder.company, role=Membership.Role.EMPLOYEE))
    intruder = api_for(MembershipFactory())
    url = f"/api/v1/agents/actions/{action.id}/approve/"

    assert employee.get("/api/v1/agents/actions/").status_code == 403
    assert employee.post(url, {}, format="json").status_code == 403
    assert intruder.post(url, {}, format="json").status_code == 404
    assert intruder.get("/api/v1/agents/actions/").data["count"] == 0
    assert ProposedAction.objects.get(pk=action.pk).status == "pending"
    assert mail.outbox == []


def test_a_failing_listener_never_undoes_the_send(founder, django_capture_on_commit_callbacks):
    def broken(sender, **kwargs):
        raise RuntimeError("crm is down")

    action_executed.connect(broken, dispatch_uid="test-broken")
    try:
        with django_capture_on_commit_callbacks(execute=True):
            action = services.approve_action(propose(founder), user=founder.user)
    finally:
        action_executed.disconnect(dispatch_uid="test-broken")

    action.refresh_from_db()
    assert action.status == "executed"
    assert events(action) == ["proposed", "approved", "executed"]
    with pytest.raises(services.InvalidActionState):  # no second email
        services.execute_action(action, user=founder.user)
    assert len(mail.outbox) == 1


def test_multiline_subject_cannot_be_approved(founder):
    action = propose(founder)

    response = api_for(founder).post(
        f"/api/v1/agents/actions/{action.id}/approve/", {"subject": "A\r\nB"}, format="json"
    )

    assert response.status_code == 400
    assert ProposedAction.objects.get(pk=action.pk).status == "pending"
