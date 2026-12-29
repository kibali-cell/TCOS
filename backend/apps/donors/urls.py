from django.urls import path

from . import views

urlpatterns = [
    path("donors/", views.DonorListView.as_view()),
    path("donors/<uuid:pk>/", views.DonorDetailView.as_view()),
    path("pledges/", views.PledgeListView.as_view()),
    path("pledges/<uuid:pk>/cancel/", views.PledgeCancelView.as_view()),
    path("contributions/", views.ContributionListView.as_view()),
    path("contributions/<uuid:pk>/void/", views.ContributionVoidView.as_view()),
    path("communications/", views.CommunicationView.as_view()),
    path("summary/", views.SummaryView.as_view()),
]
