import logging

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.tenancy import COMPANY_HEADER_PARAMETER, CompanyScopedMixin, IsCompanyFounder
from advisor.models import AdvisorExchange
from advisor.serializers import (
    AdvisorExchangeSerializer,
    AskAdvisorSerializer,
    FollowUpMessageRequestSerializer,
    ReminderRequestSerializer,
    SendDraftSerializer,
)
from advisor.services import (
    ask_advisor,
    draft_follow_up_message,
    draft_payment_reminder,
    propose_draft_email,
)
from agents.llm import LLMUnavailable
from agents.serializers import ProposedActionSerializer
from agents.views import AIServiceUnavailable
from billing.models import Invoice
from crm.models import FollowUp

logger = logging.getLogger(__name__)


@extend_schema(tags=["advisor"], parameters=[COMPANY_HEADER_PARAMETER])
class AdvisorQuestionsView(CompanyScopedMixin, generics.ListAPIView):
    """GET: the founder's past questions, newest first. POST: ask a new one.

    Founders only: the advisor sees every invoice and payment of the company.
    """

    permission_classes = [IsCompanyFounder]
    queryset = AdvisorExchange.objects.filter(kind=AdvisorExchange.Kind.QUESTION)
    serializer_class = AdvisorExchangeSerializer
    throttle_scope = "llm"

    def get_throttles(self):
        # The model is only called on POST: reading the history is not limited.
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)

    @extend_schema(request=AskAdvisorSerializer, responses={201: AdvisorExchangeSerializer})
    def post(self, request):
        serializer = AskAdvisorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            exchange = ask_advisor(
                membership=request.membership, question=serializer.validated_data["question"]
            )
        except LLMUnavailable as exc:
            logger.warning("Advisor question failed, LLM unavailable: %s", exc)
            raise AIServiceUnavailable() from exc
        return Response(AdvisorExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["advisor"], parameters=[COMPANY_HEADER_PARAMETER])
class PaymentReminderView(CompanyScopedMixin, generics.GenericAPIView):
    """Draft a payment reminder for an unpaid invoice. Nothing is sent."""

    permission_classes = [IsCompanyFounder]
    queryset = Invoice.objects.select_related("client", "company")
    serializer_class = ReminderRequestSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "llm"

    @extend_schema(request=ReminderRequestSerializer, responses={201: AdvisorExchangeSerializer})
    def post(self, request, pk):
        invoice = self.get_object()  # another company's invoice is a 404
        serializer = ReminderRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            exchange = draft_payment_reminder(
                membership=request.membership, invoice=invoice, **serializer.validated_data
            )
        except LLMUnavailable as exc:
            logger.warning("Reminder draft failed, LLM unavailable: %s", exc)
            raise AIServiceUnavailable() from exc
        return Response(AdvisorExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["advisor"], parameters=[COMPANY_HEADER_PARAMETER])
class FollowUpMessageView(CompanyScopedMixin, generics.GenericAPIView):
    """US-08: draft the message for a planned follow-up. Nothing is sent.

    Founders only, like the rest of the advisor: the draft may use the
    client's account.
    """

    permission_classes = [IsCompanyFounder]
    queryset = FollowUp.objects.select_related("client", "company")
    serializer_class = FollowUpMessageRequestSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "llm"

    @extend_schema(
        request=FollowUpMessageRequestSerializer, responses={201: AdvisorExchangeSerializer}
    )
    def post(self, request, pk):
        follow_up = self.get_object()  # another company's follow-up is a 404
        serializer = FollowUpMessageRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            exchange = draft_follow_up_message(
                membership=request.membership, follow_up=follow_up, **serializer.validated_data
            )
        except LLMUnavailable as exc:
            logger.warning("Follow-up message draft failed, LLM unavailable: %s", exc)
            raise AIServiceUnavailable() from exc
        return Response(AdvisorExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["advisor"], parameters=[COMPANY_HEADER_PARAMETER])
class SendDraftView(CompanyScopedMixin, generics.GenericAPIView):
    """US-07: turn a reminder or follow-up draft into an email to validate.

    Creates a pending action (GET /agents/actions/?status=pending); nothing
    is sent until the founder approves it.
    """

    permission_classes = [IsCompanyFounder]
    queryset = AdvisorExchange.objects.select_related("invoice__client", "follow_up__client")
    serializer_class = SendDraftSerializer

    @extend_schema(request=SendDraftSerializer, responses={201: ProposedActionSerializer})
    def post(self, request, pk):
        exchange = self.get_object()  # another company's draft is a 404
        serializer = SendDraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = propose_draft_email(
            membership=request.membership, exchange=exchange, **serializer.validated_data
        )
        return Response(ProposedActionSerializer(action).data, status=status.HTTP_201_CREATED)
