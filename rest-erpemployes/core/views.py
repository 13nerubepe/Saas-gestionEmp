from django.conf import settings
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    """Liveness probe for the load balancer and for CI.

    Also tells which git commit is running, so a deployment can be checked
    against main ("" when unknown, as in local development).
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        responses=inline_serializer(
            "Health", {"status": serializers.CharField(), "commit": serializers.CharField()}
        ),
    )
    def get(self, request):
        return Response({"status": "ok", "commit": settings.APP_COMMIT})
