from django.urls import path

from . import views

urlpatterns = [
    path("attention/", views.AttentionView.as_view(), name="education-attention"),
    path("grade-scales/", views.GradeScaleView.as_view(), name="education-grade-scales"),
    path(
        "assessment-types/", views.AssessmentTypeView.as_view(), name="education-assessment-types"
    ),
    path("schools/", views.SchoolView.as_view(), name="education-schools"),
    path("children/<uuid:pk>/", views.RecordView.as_view(), name="education-record"),
    path("children/<uuid:pk>/profile/", views.ProfileView.as_view(), name="education-profile"),
    path("children/<uuid:pk>/enrolments/", views.EnrolView.as_view(), name="education-enrol"),
    path(
        "children/<uuid:pk>/assessments/",
        views.AssessmentView.as_view(),
        name="education-assessments",
    ),
    path(
        "children/<uuid:pk>/attendance/",
        views.AttendanceView.as_view(),
        name="education-attendance",
    ),
    path("enrolments/<uuid:pk>/end/", views.EndEnrolmentView.as_view(), name="education-end"),
]
