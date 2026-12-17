from django.urls import path

from advisor.views import (
    AdvisorQuestionsView,
    FollowUpMessageView,
    PaymentReminderView,
    SendDraftView,
)

urlpatterns = [
    path("questions/", AdvisorQuestionsView.as_view(), name="advisor-questions"),
    path("invoices/<uuid:pk>/reminder/", PaymentReminderView.as_view(), name="payment-reminder"),
    path("follow-ups/<uuid:pk>/message/", FollowUpMessageView.as_view(), name="follow-up-message"),
    path("exchanges/<uuid:pk>/send-email/", SendDraftView.as_view(), name="send-draft-email"),
]
