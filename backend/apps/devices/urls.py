from django.urls import path

from . import views

urlpatterns = [
    path("", views.DeviceListView.as_view(), name="devices"),
    path("mine/", views.MyDevicesView.as_view(), name="devices-mine"),
    path("mine/<uuid:pk>/suspend/", views.SuspendOwnView.as_view(), name="device-suspend-own"),
    path("enrol/", views.EnrolView.as_view(), name="device-enrol"),
    path("link-session/", views.LinkSessionView.as_view(), name="device-link-session"),
    path("challenge/", views.ChallengeView.as_view(), name="device-challenge"),
    path("check-in/", views.CheckInView.as_view(), name="device-check-in"),
    path("quarantine/send/", views.QuarantineSendView.as_view(), name="quarantine-send"),
    path("quarantine/", views.QuarantineListView.as_view(), name="quarantine"),
    path(
        "quarantine/<uuid:pk>/decide/",
        views.QuarantineDecideView.as_view(),
        name="quarantine-decide",
    ),
    path("<uuid:pk>/", views.DeviceDetailView.as_view(), name="device"),
    path("<uuid:pk>/code/", views.DeviceCodeView.as_view(), name="device-code"),
    path("<uuid:pk>/revoke/", views.DeviceRevokeView.as_view(), name="device-revoke"),
    path("<uuid:pk>/reactivate/", views.DeviceReactivateView.as_view(), name="device-reactivate"),
    path("<uuid:pk>/extend-lease/", views.DeviceLeaseView.as_view(), name="device-lease"),
    path("<uuid:pk>/history/", views.DeviceHistoryView.as_view(), name="device-history"),
]
