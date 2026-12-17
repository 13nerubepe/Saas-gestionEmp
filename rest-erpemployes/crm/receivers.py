"""crm reacts to agent actions without agents knowing about crm (US-07)."""

from django.dispatch import receiver
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from agents.signals import action_executed
from crm.models import Client, Interaction

CLIENT_TARGET = "crm.client"


@receiver(action_executed, dispatch_uid="crm-record-sent-email")
def record_sent_email(sender, action, user, **kwargs):
    """An approved email went out: it joins the client's history (US-04)."""
    if action.target_type != CLIENT_TARGET or action.kind != action.Kind.SEND_EMAIL:
        return
    client = Client.objects.filter(pk=action.target_id, company=action.company).first()
    if client is None:
        return
    payload = action.payload
    with translation.override(user.language):
        heading = _("Email sent to %(to)s after your validation: %(subject)s") % {
            "to": payload["to"],
            "subject": payload["subject"],
        }
    Interaction.objects.create(
        client=client,
        kind=Interaction.Kind.EMAIL,
        occurred_at=action.executed_at or timezone.now(),
        summary=f"{heading}\n\n{payload['body']}",
        created_by=user,
    )
