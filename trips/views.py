from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.utils.cache import patch_cache_control
from rest_framework import serializers
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.request import Request
from rest_framework.views import APIView

from .planner import plan_trip
from .reply import render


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
    reserve_miles = serializers.FloatField(min_value=0, max_value=200, default=0)


trip_query = TripQuery()  # one for all requests: making its fields takes longer than using them


class JSONOnly(BaseContentNegotiation):
    """There is only JSON, so there is nothing to work out from the Accept header."""

    def select_parser(self, request, parsers):
        return parsers[0]

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


def public_url(request: Request, path: str) -> str:
    return settings.PUBLIC_URL + path if settings.PUBLIC_URL else request.build_absolute_uri(path)


class RouteView(APIView):
    """GET /api/route/?start=Dallas, TX&finish=Denver, CO"""

    content_negotiation_class = JSONOnly

    def get(self, request: Request) -> HttpResponse:
        query = trip_query.run_validation(request.query_params)
        plan, road = plan_trip(**query)
        page = f"{reverse('map')}?{urlencode(query)}"
        plan = {"map_url": public_url(request, page), **plan}
        gzip = "gzip" in request.headers.get("Accept-Encoding", "")
        response = HttpResponse(render(plan, road, gzip), content_type="application/json")
        if gzip:
            response["Content-Encoding"] = "gzip"
        # A reply that made a routing call is not kept, so a repeated one never claims a call.
        if not plan["meta"]["routing_calls"]:
            keep = {"max_age": settings.REPLY_SECONDS, "s_maxage": settings.SHARED_REPLY_SECONDS}
            patch_cache_control(response, public=True, **keep)
        return response
