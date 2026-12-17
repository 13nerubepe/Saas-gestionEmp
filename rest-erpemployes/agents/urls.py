from django.urls import path

from agents.views import (
    ActionDetailView,
    ActionListView,
    ApproveActionView,
    AskLegalQuestionView,
    ConversationDetailView,
    ConversationListView,
    RejectActionView,
    RetryActionView,
)

urlpatterns = [
    path("legal/questions/", AskLegalQuestionView.as_view(), name="legal-question"),
    path("conversations/", ConversationListView.as_view(), name="conversation-list"),
    path("conversations/<uuid:pk>/", ConversationDetailView.as_view(), name="conversation-detail"),
    path("actions/", ActionListView.as_view(), name="action-list"),
    path("actions/<uuid:pk>/", ActionDetailView.as_view(), name="action-detail"),
    path("actions/<uuid:pk>/approve/", ApproveActionView.as_view(), name="action-approve"),
    path("actions/<uuid:pk>/reject/", RejectActionView.as_view(), name="action-reject"),
    path("actions/<uuid:pk>/retry/", RetryActionView.as_view(), name="action-retry"),
]
