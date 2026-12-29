from django.urls import path

from . import views

urlpatterns = [
    path("projects/", views.ProjectListView.as_view()),
    path("projects/<uuid:pk>/", views.ProjectDetailView.as_view()),
    path("projects/<uuid:pk>/start/", views.StartView.as_view()),
    path("projects/<uuid:pk>/close/", views.CloseView.as_view()),
    path("projects/<uuid:pk>/cancel/", views.CancelView.as_view()),
    path("projects/<uuid:pk>/hold/", views.HoldView.as_view()),
    path("projects/<uuid:pk>/resume/", views.ResumeView.as_view()),
    path("milestones/", views.MilestoneView.as_view()),
    path("milestones/<uuid:pk>/", views.MilestoneActionView.as_view()),
    path("notes/", views.NoteView.as_view()),
    path("summary/", views.SummaryView.as_view()),
]
