from django.urls import path

from . import views

urlpatterns = [
    path("employees/", views.EmployeeListView.as_view(), name="hr-employees"),
    path("employees/<uuid:pk>/", views.EmployeeDetailView.as_view(), name="hr-employee"),
    path("employees/<uuid:pk>/end/", views.EndView.as_view(), name="hr-end"),
    path("employees/<uuid:pk>/personal/", views.SensitiveView.as_view(), name="hr-personal"),
    path("leave-types/", views.LeaveTypeListView.as_view(), name="hr-leave-types"),
    path("leave-types/<uuid:pk>/", views.LeaveTypeDetailView.as_view(), name="hr-leave-type"),
    path("leave/", views.LeaveListView.as_view(), name="hr-leave"),
    path("departments/", views.DepartmentChoicesView.as_view(), name="hr-departments"),
]
