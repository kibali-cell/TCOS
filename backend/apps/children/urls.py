from django.urls import path

from . import views

urlpatterns = [
    path("", views.ChildListView.as_view(), name="children"),
    path("summary/", views.SummaryView.as_view(), name="children-summary"),
    path("<uuid:pk>/", views.ChildDetailView.as_view(), name="child"),
    path("<uuid:pk>/admission/", views.AdmissionView.as_view(), name="child-admission"),
    path("<uuid:pk>/exit/", views.ExitView.as_view(), name="child-exit"),
    path("<uuid:pk>/guardians/", views.GuardianView.as_view(), name="child-guardians"),
    path("<uuid:pk>/placements/", views.PlacementView.as_view(), name="child-placements"),
    path("<uuid:pk>/notes/", views.NoteListView.as_view(), name="child-notes"),
    path("<uuid:pk>/plans/", views.PlanListView.as_view(), name="child-plans"),
    path("plans/<uuid:pk>/review/", views.PlanReviewView.as_view(), name="child-plan-review"),
    path("<uuid:pk>/concerns/", views.ConcernListView.as_view(), name="child-concerns"),
    path("concerns/<uuid:pk>/update/", views.ConcernUpdateView.as_view(), name="concern-update"),
    path(
        "<uuid:pk>/restricted-access/",
        views.RestrictedAccessView.as_view(),
        name="child-restricted-access",
    ),
    path(
        "restricted-access/<uuid:pk>/revoke/",
        views.RestrictedAccessRevokeView.as_view(),
        name="child-restricted-revoke",
    ),
]
