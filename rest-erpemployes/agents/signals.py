"""Signals business apps listen to, so `agents` never imports them.

action_executed: sent once an approved action had its external effect.
Arguments: `action` (ProposedAction), `user` (who approved or retried).
"""

from django.dispatch import Signal

action_executed = Signal()
