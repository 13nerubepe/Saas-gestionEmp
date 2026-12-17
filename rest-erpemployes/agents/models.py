from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from pgvector.django import HnswIndex, VectorField

from core.models import BaseModel, CompanyOwnedModel


class LegalReference(BaseModel):
    """One citable passage of law, usually an article.

    Shared knowledge, not company data: it is not a CompanyOwnedModel. Loaded
    with `manage.py load_legal_texts`.
    """

    jurisdiction = models.CharField(max_length=10, help_text="ISO country code or OHADA, CEMAC…")
    citation = models.CharField(max_length=255, help_text="e.g. « Code du travail, art. 28 »")
    title = models.CharField(max_length=255, blank=True)
    content = models.TextField()
    source_url = models.URLField(blank=True)
    effective_date = models.DateField(null=True, blank=True)
    # Lets the loader skip re-embedding passages whose text did not change.
    content_hash = models.CharField(max_length=64, blank=True)
    embedding = VectorField(dimensions=settings.EMBEDDING_DIMENSIONS, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["jurisdiction", "citation"], name="unique_legal_reference"
            ),
        ]
        indexes = [
            HnswIndex(
                name="legal_reference_embedding",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]

    def __str__(self):
        return f"[{self.jurisdiction}] {self.citation}"


class Conversation(CompanyOwnedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations"
    )
    title = models.CharField(max_length=255)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Query(BaseModel):
    """A question asked by the user."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="queries")
    text = models.TextField()
    language = models.CharField(max_length=5, choices=settings.LANGUAGES)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "queries"

    def __str__(self):
        return self.text[:80]


class Answer(BaseModel):
    class Confidence(models.TextChoices):
        HIGH = "high", _("High")
        MEDIUM = "medium", _("Medium")
        LOW = "low", _("Low")

    query = models.OneToOneField(Query, on_delete=models.CASCADE, related_name="answer")
    text = models.TextField()
    # True only when the answer cites at least one passage. False when nothing was
    # retrieved (the model was not called) or when the model cited nothing.
    found_sources = models.BooleanField()
    # US-16: capped by the code (see services.legal_confidence). Empty for
    # answers given before confidence existed.
    confidence = models.CharField(max_length=10, choices=Confidence.choices, blank=True)
    # US-20: low confidence points the founder to a lawyer.
    referral = models.BooleanField(default=False)
    model_name = models.CharField(max_length=100, blank=True)
    prompt_version = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.text[:80]


class Source(BaseModel):
    """A legal passage cited by an answer."""

    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="sources")
    legal_reference = models.ForeignKey(
        LegalReference, on_delete=models.PROTECT, related_name="citations"
    )
    rank = models.PositiveSmallIntegerField()
    distance = models.FloatField(help_text="Cosine distance to the question; lower is closer.")

    class Meta:
        ordering = ["rank"]


class ProposedAction(CompanyOwnedModel):
    """An action with an external effect that an agent prepared (US-07).

    Nothing leaves the application until the founder approves. The state
    machine is strict and only agents.services moves it:
    pending -> approved | rejected, approved -> executed. A failed execution
    stays approved with `last_error`, so it can be retried.

    `agents` never imports business apps: the business object the action is
    about is named by `target_type` ("crm.client") and `target_id`, and the
    business app reacts to `agents.signals.action_executed`.
    """

    class Kind(models.TextChoices):
        SEND_EMAIL = "send_email", _("Send an email")

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        EXECUTED = "executed", _("Executed")

    agent = models.CharField(max_length=30)  # "advisor"
    kind = models.CharField(max_length=30, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    # Shown in lists: "Payment reminder FA-2026-0003 — Late SARL".
    title = models.CharField(max_length=255)
    # send_email: {"to": "...", "subject": "...", "body": "..."}
    payload = models.JSONField(default=dict)
    target_type = models.CharField(max_length=50, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    # Where the draft came from, e.g. ("advisor.exchange", "<uuid>").
    source_type = models.CharField(max_length=50, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["company", "status", "-created_at"])]

    def __str__(self):
        return f"{self.title} ({self.status})"


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("The audit log is append-only.")

    def delete(self):
        raise PermissionError("The audit log is append-only.")


class AuditLogEntry(CompanyOwnedModel):
    """One step of an agent action. Append-only: never updated, never deleted.

    Enforced by the ORM (save on an existing row, delete and queryset
    update/delete raise), which covers every code path of the application.
    Raw SQL and the cascade when a whole Company is erased (GDPR) are not
    blocked; a PostgreSQL trigger would be the next step if auditors ask.
    """

    class Event(models.TextChoices):
        PROPOSED = "proposed", _("Proposed")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        EXECUTED = "executed", _("Executed")
        FAILED = "failed", _("Failed")

    action = models.ForeignKey(ProposedAction, on_delete=models.PROTECT, related_name="log")
    event = models.CharField(max_length=20, choices=Event.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    detail = models.JSONField(default=dict, blank=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "audit log entries"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("The audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("The audit log is append-only.")

    def __str__(self):
        return f"{self.event} — {self.action_id}"
