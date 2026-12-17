from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from agents.models import Answer, AuditLogEntry, Conversation, ProposedAction, Source

# gettext_noop marks the text for translation; it is translated when used.
LEGAL_DISCLAIMER = gettext_noop(
    "This answer is general information based on the cited texts, not legal advice. "
    "Check with a lawyer before any important decision."
)


# US-20: the professional is not a user of the application; the founder gets
# a file to send them (built by the client from the answer).
LEGAL_REFERRAL = gettext_noop(
    "This answer is not reliable enough to decide on. Ask a lawyer or a legal "
    "adviser, and give them the question, this answer and the articles cited."
)


class AskLegalQuestionSerializer(serializers.Serializer):
    question = serializers.CharField(min_length=3, max_length=2000)
    conversation_id = serializers.UUIDField(
        required=False, help_text="Continue an existing conversation; omit to start a new one."
    )


class SourceSerializer(serializers.ModelSerializer):
    jurisdiction = serializers.CharField(source="legal_reference.jurisdiction")
    citation = serializers.CharField(source="legal_reference.citation")
    title = serializers.CharField(source="legal_reference.title")
    content = serializers.CharField(source="legal_reference.content")
    source_url = serializers.CharField(source="legal_reference.source_url")
    effective_date = serializers.DateField(source="legal_reference.effective_date")

    class Meta:
        model = Source
        fields = [
            "rank",
            "jurisdiction",
            "citation",
            "title",
            "content",
            "source_url",
            "effective_date",
        ]


class AnswerSerializer(serializers.ModelSerializer):
    conversation_id = serializers.UUIDField(source="query.conversation_id")
    question = serializers.CharField(source="query.text")
    answer = serializers.CharField(source="text")
    sources = SourceSerializer(many=True)
    disclaimer = serializers.SerializerMethodField()
    referral_text = serializers.SerializerMethodField()

    class Meta:
        model = Answer
        fields = [
            "id",
            "conversation_id",
            "question",
            "answer",
            "found_sources",
            "confidence",
            "referral",
            "referral_text",
            "sources",
            "disclaimer",
            "created_at",
        ]
        read_only_fields = fields

    def get_disclaimer(self, answer) -> str:
        # Written by the application, never by the model: always present, always
        # the same, in the language the question was asked in.
        with translation.override(answer.query.language):
            return _(LEGAL_DISCLAIMER)

    def get_referral_text(self, answer) -> str:
        if not answer.referral:
            return ""
        with translation.override(answer.query.language):
            return _(LEGAL_REFERRAL)


class ConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ["id", "title", "created_at"]


class ConversationDetailSerializer(ConversationSerializer):
    exchanges = serializers.SerializerMethodField()

    class Meta(ConversationSerializer.Meta):
        fields = [*ConversationSerializer.Meta.fields, "exchanges"]

    @extend_schema_field(AnswerSerializer(many=True))
    def get_exchanges(self, conversation):
        answers = (
            Answer.objects.filter(query__conversation=conversation)
            .select_related("query")
            .prefetch_related("sources__legal_reference")
            .order_by("query__created_at")
        )
        return AnswerSerializer(answers, many=True).data


# US-07: actions proposed by agents.


class AuditLogEntrySerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLogEntry
        fields = ["event", "actor_name", "detail", "created_at"]
        read_only_fields = fields

    def get_actor_name(self, entry) -> str:
        if entry.actor is None:
            return ""
        return entry.actor.get_full_name() or entry.actor.email


def single_line(value):
    """An email subject is a header: a line break would make the send fail."""
    if "\n" in value or "\r" in value:
        raise serializers.ValidationError(
            _("The subject must fit on one line."), code="subject_multiline"
        )
    return value


class EmailPayloadSerializer(serializers.Serializer):
    to = serializers.EmailField()
    subject = serializers.CharField(max_length=255, validators=[single_line])
    body = serializers.CharField(max_length=10000)


class ProposedActionSerializer(serializers.ModelSerializer):
    payload = EmailPayloadSerializer()
    log = AuditLogEntrySerializer(many=True, read_only=True)

    class Meta:
        model = ProposedAction
        fields = [
            "id",
            "agent",
            "kind",
            "status",
            "title",
            "payload",
            "target_type",
            "target_id",
            "decided_at",
            "rejection_reason",
            "executed_at",
            "attempts",
            "last_error",
            "created_at",
            "log",
        ]
        read_only_fields = fields


class ApproveActionSerializer(serializers.Serializer):
    """The founder may correct the text before it leaves."""

    subject = serializers.CharField(max_length=255, required=False, validators=[single_line])
    body = serializers.CharField(max_length=10000, required=False)


class RejectActionSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
