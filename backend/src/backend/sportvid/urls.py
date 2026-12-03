from django.contrib import admin
from django.urls import include, path
from django.http import JsonResponse
# from django.db import connection

def healthy(request):
    return JsonResponse({"status": "ok"}, status=200)

urlpatterns = [
    path("", include("backend.urls")),
    path("admin/", admin.site.urls),
    path("healthy/", healthy),
    path("", include("django_prometheus.urls")),
]