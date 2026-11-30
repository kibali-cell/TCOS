from django.urls import path

from . import views

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("reference-figures/", views.FiguresView.as_view(), name="reference-figures"),
    path(
        "reference-figures/<str:key>/verify/",
        views.FigureVerifyView.as_view(),
        name="reference-figure-verify",
    ),
    path(
        "reference-figures/<str:key>/change/",
        views.FigureChangeView.as_view(),
        name="reference-figure-change",
    ),
    path(
        "departments/<uuid:pk>/",
        views.DepartmentDashboardView.as_view(),
        name="department-dashboard",
    ),
]
