from django.urls import path

from . import views

urlpatterns = [
    path("accounts/", views.AccountListView.as_view(), name="finance-accounts"),
    path("accounts/<uuid:pk>/", views.AccountDetailView.as_view(), name="finance-account"),
    path("categories/", views.CategoryListView.as_view(), name="finance-categories"),
    path("entries/", views.EntryListView.as_view(), name="finance-entries"),
    path("entries/<uuid:pk>/", views.EntryDetailView.as_view(), name="finance-entry"),
    path("entries/<uuid:pk>/reverse/", views.ReverseView.as_view(), name="finance-reverse"),
    path("income/", views.IncomeView.as_view(), name="finance-income"),
    path("payments/", views.PaymentView.as_view(), name="finance-payments"),
    path("purchase-orders/", views.PayableOrdersView.as_view(), name="finance-orders"),
    path("pending/", views.PendingView.as_view(), name="finance-pending"),
    path("summary/", views.SummaryView.as_view(), name="finance-summary"),
    path("export/", views.ExportView.as_view(), name="finance-export"),
]
