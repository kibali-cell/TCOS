from django.urls import path

from . import views

urlpatterns = [
    path("pull/", views.PullView.as_view(), name="sync-pull"),
    path("push/", views.PushView.as_view(), name="sync-push"),
    path("conflicts/", views.ConflictListView.as_view(), name="sync-conflicts"),
    path(
        "conflicts/<uuid:pk>/resolve/",
        views.ConflictResolveView.as_view(),
        name="sync-conflict-resolve",
    ),
    path("history/", views.MyHistoryView.as_view(), name="sync-history"),
    path("history/all/", views.AllHistoryView.as_view(), name="sync-history-all"),
    path("mutations/", views.MyMutationsView.as_view(), name="sync-mutations"),
    path("mutations/all/", views.AllMutationsView.as_view(), name="sync-mutations-all"),
]
