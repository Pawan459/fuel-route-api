from django.urls import path
from django.views.generic import TemplateView

from trips.views import RouteView

urlpatterns = [
    path("", TemplateView.as_view(template_name="map.html"), name="map"),
    path("api/route/", RouteView.as_view(), name="route"),
]
