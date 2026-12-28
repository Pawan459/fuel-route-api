from django.urls import path
from django.views.decorators.cache import cache_control
from django.views.generic import TemplateView

from trips.views import RouteView

# The page is the same for everybody. Its own script reads the trip from the address.
map_page = cache_control(public=True, max_age=300, s_maxage=3600)(
    TemplateView.as_view(template_name="map/page.html")
)

urlpatterns = [
    path("", map_page, name="map"),
    path("api/route/", RouteView.as_view(), name="route"),
]
