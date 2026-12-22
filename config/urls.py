from django.urls import path

from trips.views import RouteView, map_page

urlpatterns = [
    path("", map_page, name="map"),
    path("api/route/", RouteView.as_view(), name="route"),
]
