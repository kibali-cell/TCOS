from django.urls import path

from . import views

urlpatterns = [
    path("suppliers/", views.SupplierListView.as_view()),
    path("suppliers/<uuid:pk>/", views.SupplierDetailView.as_view()),
    path("requisitions/", views.RequisitionListView.as_view()),
    path("orders/", views.OrderListView.as_view()),
    path("orders/<uuid:pk>/", views.OrderDetailView.as_view()),
    path("orders/<uuid:pk>/cancel/", views.OrderCancelView.as_view()),
    path("receipts/", views.ReceiveView.as_view()),
    path("departments/", views.DepartmentChoicesView.as_view()),
]
