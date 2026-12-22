from django.urls import path

from . import views

urlpatterns = [
    path("items/", views.ItemListView.as_view()),
    path("items/<uuid:pk>/", views.ItemDetailView.as_view()),
    path("movements/", views.MovementListView.as_view()),
    path("issue/", views.IssueView.as_view()),
    path("return/", views.ReturnView.as_view()),
    path("adjustments/", views.AdjustmentView.as_view()),
    path("departments/", views.DepartmentChoicesView.as_view()),
]
