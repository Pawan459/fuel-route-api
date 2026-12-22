from math import isfinite
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from config.reply_memory import KEEP

from .planner import plan_trip


def finite(value: float) -> None:
    """'nan' is a valid float and passes every minimum and maximum."""
    if not isfinite(value):
        raise serializers.ValidationError("A valid number is required.")


class TripQuery(serializers.Serializer):
    start = serializers.CharField(max_length=100)
    finish = serializers.CharField(max_length=100)
    start_gallons = serializers.FloatField(
        min_value=0,
        max_value=settings.TANK_GALLONS,
        default=settings.TANK_GALLONS,
        validators=[finite],
    )
    stop_cost = serializers.FloatField(
        min_value=0,
        max_value=1000,
        default=settings.DEFAULT_STOP_COST,
        validators=[finite],
    )


class RouteView(APIView):
    """GET /api/route/?start=Dallas, TX&finish=Denver, CO"""

    def get(self, request: Request) -> Response:
        query = TripQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        plan = plan_trip(**query.validated_data)
        page = f"{reverse('map')}?{urlencode(query.validated_data)}"
        response = Response({"map_url": request.build_absolute_uri(page), **plan})
        if not plan["meta"]["routing_calls"]:
            response["Cache-Control"] = KEEP
        return response


def map_page(request: HttpRequest) -> HttpResponse:
    return render(request, "map.html")
