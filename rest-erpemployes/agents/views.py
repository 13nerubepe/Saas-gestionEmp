import logging

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import APIException, NotFound
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.tenancy import COMPANY_HEADER_PARAMETER, CompanyScopedMixin, IsCompanyFounder
from agents import services
from agents.llm import LLMUnavailable
from agents.models import Answer, Conversation, ProposedAction
from agents.serializers import (
    AnswerSerializer,
    ApproveActionSerializer,
    AskLegalQuestionSerializer,
    ConversationDetailSerializer,
    ConversationSerializer,
    ProposedActionSerializer,
    RejectActionSerializer,
)
from agents.services import ask_legal_question

logger = logging.getLogger(__name__)


class AIServiceUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = _("The AI service is temporarily unavailable. Try again later.")
    default_code = "llm_unavailable"


@extend_schema(tags=["agents"], parameters=[COMPANY_HEADER_PARAMETER])
class AskLegalQuestionView(APIView):
    """Ask a legal question; the answer cites the texts applicable to the company."""

    permission_classes = [IsCompanyFounder]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "llm"

    @extend_schema(request=AskLegalQuestionSerializer, responses={201: AnswerSerializer})
    def post(self, request):
        serializer = AskLegalQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        conversation = None
        if conversation_id := serializer.validated_data.get("conversation_id"):
            conversation = Conversation.objects.filter(
                id=conversation_id, company=request.company, user=request.user
            ).first()
            if conversation is None:
                raise NotFound()

        try:
            answer = ask_legal_question(
                membership=request.membership,
                question=serializer.validated_data["question"],
                conversation=conversation,
            )
        except LLMUnavailable as exc:
            logger.warning("Legal question failed, LLM unavailable: %s", exc)
            raise AIServiceUnavailable() from exc

        answer = (
            Answer.objects.select_related("query")
            .prefetch_related("sources__legal_reference")
            .get(pk=answer.pk)
        )
        return Response(AnswerSerializer(answer).data, status=status.HTTP_201_CREATED)


class OwnConversationsMixin(CompanyScopedMixin):
    """Conversations of the active company that belong to the current user."""

    queryset = Conversation.objects.all()

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)


@extend_schema(tags=["agents"], parameters=[COMPANY_HEADER_PARAMETER])
class ConversationListView(OwnConversationsMixin, generics.ListAPIView):
    serializer_class = ConversationSerializer


@extend_schema(tags=["agents"], parameters=[COMPANY_HEADER_PARAMETER])
class ConversationDetailView(OwnConversationsMixin, generics.RetrieveAPIView):
    serializer_class = ConversationDetailSerializer


STATUS_PARAMETER = OpenApiParameter(
    "status",
    str,
    enum=list(ProposedAction.Status.values),
    description="Only actions in this state, e.g. pending for the ones to validate.",
)


class ActionsMixin(CompanyScopedMixin):
    """US-07: the actions agents proposed in the active company. Founders only."""

    permission_classes = [IsCompanyFounder]
    queryset = ProposedAction.objects.prefetch_related("log__actor")
    serializer_class = ProposedActionSerializer


@extend_schema(tags=["agents"], parameters=[COMPANY_HEADER_PARAMETER, STATUS_PARAMETER])
class ActionListView(ActionsMixin, generics.ListAPIView):
    def get_queryset(self):
        queryset = super().get_queryset()
        if wanted := self.request.query_params.get("status"):
            queryset = queryset.filter(status=wanted)
        return queryset


@extend_schema(tags=["agents"], parameters=[COMPANY_HEADER_PARAMETER])
class ActionDetailView(ActionsMixin, generics.RetrieveAPIView):
    pass


class ActionTransitionView(ActionsMixin, generics.GenericAPIView):
    def respond(self, action):
        action = self.get_queryset().get(pk=action.pk)  # fresh, with its log
        return Response(ProposedActionSerializer(action).data)


@extend_schema(
    tags=["agents"],
    parameters=[COMPANY_HEADER_PARAMETER],
    request=ApproveActionSerializer,
    responses=ProposedActionSerializer,
)
class ApproveActionView(ActionTransitionView):
    """Approve and run. A failed send answers 200 with status approved and last_error."""

    def post(self, request, pk):
        serializer = ApproveActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = services.approve_action(
            self.get_object(), user=request.user, **serializer.validated_data
        )
        return self.respond(action)


@extend_schema(
    tags=["agents"],
    parameters=[COMPANY_HEADER_PARAMETER],
    request=RejectActionSerializer,
    responses=ProposedActionSerializer,
)
class RejectActionView(ActionTransitionView):
    def post(self, request, pk):
        serializer = RejectActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = services.reject_action(
            self.get_object(), user=request.user, **serializer.validated_data
        )
        return self.respond(action)


@extend_schema(
    tags=["agents"],
    parameters=[COMPANY_HEADER_PARAMETER],
    request=None,
    responses=ProposedActionSerializer,
)
class RetryActionView(ActionTransitionView):
    """Run again an approved action whose execution failed."""

    def post(self, request, pk):
        return self.respond(services.execute_action(self.get_object(), user=request.user))
