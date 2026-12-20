from django.urls import path

from . import views

urlpatterns = [
    path("due/", views.DueView.as_view(), name="medical-due"),
    path("children/<uuid:pk>/", views.RecordView.as_view(), name="medical-record"),
    path("children/<uuid:pk>/profile/", views.ProfileView.as_view(), name="medical-profile"),
    path(
        "children/<uuid:pk>/consultations/",
        views.ConsultationView.as_view(),
        name="medical-consultations",
    ),
    path(
        "children/<uuid:pk>/immunisations/",
        views.ImmunisationView.as_view(),
        name="medical-immunisations",
    ),
    path(
        "children/<uuid:pk>/measurements/",
        views.MeasurementView.as_view(),
        name="medical-measurements",
    ),
    path(
        "children/<uuid:pk>/medications/",
        views.MedicationView.as_view(),
        name="medical-medications",
    ),
    path("medications/<uuid:pk>/stop/", views.StopMedicationView.as_view(), name="medical-stop"),
]
