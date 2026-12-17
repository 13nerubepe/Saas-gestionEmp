"""US-06 "Ma journée": what to do today, read from the other apps.

No model and no copy: every block comes from the same selectors as the
screens it links to, so the amounts are always the same everywhere.
"""

from django.utils import timezone

from accounts.models import Membership
from agents.models import ProposedAction
from billing import selectors as billing
from billing.rules import rules_for
from crm import selectors as crm
from crm.models import FollowUp

MAX_ITEMS = 8
# Today's follow-ups are the to-do list itself: all of them are shown.
MAX_FOLLOW_UPS = 50


def my_day(membership, *, today=None):
    """Blocks of "Ma journée" for this member.

    Employees get the follow-ups they planned and no financial data.
    """
    today = today or timezone.localdate()
    company = membership.company
    founder = membership.role == Membership.Role.FOUNDER
    mine = FollowUp.objects.filter(company=company)
    if not founder:
        mine = mine.filter(created_by=membership.user)
    due = crm.follow_ups(mine, due="today", today=today)
    day = {
        "today": today,
        "follow_ups": list(due[:MAX_FOLLOW_UPS]),
        "follow_up_count": due.count(),
        "overdue_invoices": None,
        "overdue_invoice_count": None,
        "overdue_total": None,
        "alerts": None,
        "currency": None,
        "pending_actions": None,
        "pending_action_count": None,
    }
    if not founder:
        return day

    summary = billing.financial_summary(company, today=today)
    cash = billing.cash_position(company, today=today)
    alerts = []
    # Under the founder's threshold, or under zero when none is set.
    below = cash["below_threshold"] or (cash["alert_threshold"] is None and cash["balance"] < 0)
    if below:
        alerts.append(
            {
                "code": "cash_below_threshold",
                "amount": cash["balance"],
                "threshold": cash["alert_threshold"],
            }
        )
    forecast = billing.cash_forecast(company, today=today)
    # Already under the threshold today: the cash alert above says it.
    if forecast["risk_date"] and forecast["risk_date"] > today and not below:
        alerts.append(
            {
                "code": "cash_forecast_risk",
                "date": forecast["risk_date"],
                "threshold": forecast["threshold"],
            }
        )
    if summary["draft_count"]:
        alerts.append({"code": "draft_invoices", "count": summary["draft_count"]})

    invoices = billing.overdue_invoices(company, today=today)
    day.update(
        {
            "overdue_invoices": [
                {
                    "id": invoice.id,
                    "number": invoice.number,
                    "client_id": invoice.client_id,
                    "client_name": invoice.client.name,
                    "balance_due": invoice.balance_due,
                    "due_date": invoice.due_date,
                    "days_late": (today - invoice.due_date).days,
                }
                for invoice in invoices[:MAX_ITEMS]
            ],
            "overdue_invoice_count": len(invoices),
            "overdue_total": summary["overdue"],
            "alerts": alerts,
            "currency": _currency(company),
        }
    )
    # US-07: what the agents prepared and is waiting for the founder.
    pending = ProposedAction.objects.filter(company=company, status=ProposedAction.Status.PENDING)
    day.update(
        {
            "pending_actions": list(pending[:MAX_ITEMS]),
            "pending_action_count": pending.count(),
        }
    )
    return day


def _currency(company):
    rules = rules_for(company.country)
    return rules.currency if rules else company.currency
