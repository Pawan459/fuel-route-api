from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from django.utils.cache import patch_cache_control, patch_vary_headers
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .planner import plan_trip


class TripQuery(serializers.Serializer):
    start = serializers.CharField(max_length=100)
    finish = serializers.CharField(max_length=100)
    start_gallons = serializers.FloatField(
        min_value=0,
        max_value=settings.TANK_GALLONS,
        default=settings.TANK_GALLONS,
    )
    stop_cost = serializers.FloatField(
        min_value=0,
        max_value=1000,
        default=settings.DEFAULT_STOP_COST,
    )


class RouteView(APIView):
    """GET /api/route/?start=Dallas, TX&finish=Denver, CO"""

    def get(self, request: Request) -> Response:
        query = TripQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        plan = plan_trip(**query.validated_data)
        page = f"{reverse('map')}?{urlencode(query.validated_data)}"
        response = Response({"map_url": request.build_absolute_uri(page), **plan})
        patch_vary_headers(response, ["Accept"])  # "indent=4" in it gives another reply
        # A reply that made a routing call is not kept, so a repeated one never claims a call.
        if not plan["meta"]["routing_calls"]:
            patch_cache_control(response, public=True, max_age=settings.REPLY_SECONDS)
        return response
