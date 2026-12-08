from django.urls import path
from .views import DrugLookupAPIView


urlpatterns = [

    path(
        "drugs/lookup/",
        DrugLookupAPIView.as_view(),
        name="drug-lookup"
    ),

]