"""Root URL configuration. All API routes live under /api/v1/."""

from django.urls import include, path

urlpatterns = [
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/users/", include("apps.accounts.user_urls")),
    path("api/v1/dashboard/", include("apps.dashboard.urls")),
    path("api/v1/rbac/", include("apps.rbac.urls")),
    path("api/v1/organisation/", include("apps.organisation.urls")),
    path("api/v1/approvals/", include("apps.approvals.urls")),
    path("api/v1/devices/", include("apps.devices.urls")),
    path("api/v1/sync/", include("apps.sync.urls")),
    path("api/v1/audit/", include("apps.audit.urls")),
    path("api/v1/children/", include("apps.children.urls")),
    path("api/v1/medical/", include("apps.medical.urls")),
    path("api/v1/education/", include("apps.education.urls")),
    path("api/v1/finance/", include("apps.finance.urls")),
    path("api/v1/hr/", include("apps.hr.urls")),
    path("api/v1/stores/", include("apps.stores.urls")),
    path("api/v1/donors/", include("apps.donors.urls")),
    path("api/v1/projects/", include("apps.projects.urls")),
    path("api/v1/procurement/", include("apps.procurement.urls")),
    path("api/v1/", include("apps.core.urls")),
]
