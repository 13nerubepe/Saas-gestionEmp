"""US-07: an email sent after validation joins the client's history."""

import pytest

from accounts.tests.factories import MembershipFactory
from agents import services as agents
from crm.models import Client
from crm.receivers import CLIENT_TARGET

pytestmark = pytest.mark.django_db


def send(membership, client, django_capture_on_commit_callbacks):
    action = agents.propose_email(
        company=membership.company,
        user=membership.user,
        agent="advisor",
        title="Follow-up",
        to="x@example.com",
        subject="Hello",
        body="Body",
        target=(CLIENT_TARGET, client.id),
    )
    with django_capture_on_commit_callbacks(execute=True):
        agents.approve_action(action, user=membership.user)


def test_sent_email_is_recorded_on_the_client(django_capture_on_commit_callbacks):
    founder = MembershipFactory()
    client = Client.objects.create(company=founder.company, name="Mbarga SARL")

    send(founder, client, django_capture_on_commit_callbacks)

    interaction = client.interactions.get()
    assert (interaction.kind, interaction.created_by) == ("email", founder.user)
    assert "x@example.com" in interaction.summary and "Body" in interaction.summary


def test_another_company_client_is_never_touched(django_capture_on_commit_callbacks):
    founder = MembershipFactory()
    stranger = Client.objects.create(company=MembershipFactory().company, name="Other")

    send(founder, stranger, django_capture_on_commit_callbacks)

    assert not stranger.interactions.exists()
