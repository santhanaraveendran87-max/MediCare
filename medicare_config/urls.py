from django.contrib import admin
from django.urls import path, include


urlpatterns = [

    # Django admin
    path("admin/", admin.site.urls),

    # Prescriptions API
    path("api/", include("prescriptions.urls")),

    # Laboratory API
    path("api/", include("laboratory.urls")),

    # Doctors API
    path("api/", include("doctors.urls")),

]