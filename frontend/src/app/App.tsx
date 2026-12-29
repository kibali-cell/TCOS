import { Route, Routes } from 'react-router-dom'

import { AccountPage } from '../features/account/AccountPage'
import { OrganisationPage } from '../features/organisation/OrganisationPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { DepartmentDashboardPage } from '../features/dashboard/DepartmentDashboardPage'
import { UserDetailPage } from '../features/users/UserDetailPage'
import { UsersPage } from '../features/users/UsersPage'
import { AccessReviewPage } from '../features/approvals/AccessReviewPage'
import { ApprovalsPage } from '../features/approvals/ApprovalsPage'
import { DelegationPage } from '../features/approvals/DelegationPage'
import { LimitsPage } from '../features/approvals/LimitsPage'
import { NewRequestPage } from '../features/approvals/NewRequestPage'
import { RequestDetailPage } from '../features/approvals/RequestDetailPage'
import { RoleGrantPage } from '../features/approvals/RoleGrantPage'
import { ChildDetailPage } from '../features/children/ChildDetailPage'
import { ChildrenPage } from '../features/children/ChildrenPage'
import { EducationPage } from '../features/education/EducationPage'
import { EducationRecordPage } from '../features/education/EducationRecordPage'
import { EntryPage } from '../features/finance/EntryPage'
import { FinancePage } from '../features/finance/FinancePage'
import { ProcurementPage } from '../features/procurement/ProcurementPage'
import { DonorsPage } from '../features/donors/DonorsPage'
import { ProjectsPage } from '../features/projects/ProjectsPage'
import { StoresPage } from '../features/stores/StoresPage'
import { EmployeePage } from '../features/hr/EmployeePage'
import { HrPage } from '../features/hr/HrPage'
import { LedgerPage } from '../features/finance/LedgerPage'
import { MedicalPage } from '../features/medical/MedicalPage'
import { MedicalRecordPage } from '../features/medical/MedicalRecordPage'
import { WelfarePage } from '../features/children/WelfarePage'
import { DevicesPage } from '../features/devices/DevicesPage'
import { HeldChangesPage } from '../features/devices/HeldChangesPage'
import { AuditLogPage } from '../features/audit/AuditLogPage'
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage'
import { LoginPage } from '../features/auth/LoginPage'
import { ResetPasswordPage } from '../features/auth/ResetPasswordPage'
import { RequireAuth } from '../features/auth/RequireAuth'
import { RequirePermission } from '../features/auth/RequirePermission'
import { RolesPage } from '../features/roles/RolesPage'
import { BoardRepresentativePage } from '../features/governance/BoardRepresentativePage'
import { DirectoryPage } from '../features/governance/DirectoryPage'
import { ReferenceFiguresPage } from '../features/governance/ReferenceFiguresPage'
import { LocalRequestFormPage, LocalRequestsPage } from '../offline/LocalRequestsPage'
import { SyncHistoryPage } from '../offline/SyncHistoryPage'
import { SyncIssuesPage } from '../offline/SyncIssuesPage'
import { Layout } from './Layout'
import { ModulePlaceholderPage, NotFoundPage } from './pages'

export function App() {
  return (
    <Routes>
      <Route path="login" element={<LoginPage />} />
      <Route path="forgot-password" element={<ForgotPasswordPage />} />
      <Route path="reset-password" element={<ResetPasswordPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />
          <Route path="account" element={<AccountPage />} />
          <Route path="offline/requests" element={<LocalRequestsPage />} />
          <Route path="offline/requests/new" element={<LocalRequestFormPage />} />
          <Route path="offline/requests/:id" element={<LocalRequestFormPage />} />
          <Route path="sync/history" element={<SyncHistoryPage />} />
          <Route path="sync/issues" element={<SyncIssuesPage />} />
          <Route path="departments/:id/dashboard" element={<DepartmentDashboardPage />} />
          <Route element={<RequirePermission module="users" action="VIEW" />}>
            <Route path="administration/roles" element={<RolesPage />} />
            <Route path="administration/users" element={<UsersPage />} />
            <Route path="administration/users/:id" element={<UserDetailPage />} />
          </Route>
          <Route element={<RequirePermission module="administration" action="VIEW" />}>
            <Route path="administration/organisation" element={<OrganisationPage />} />
            <Route path="administration/reference-figures" element={<ReferenceFiguresPage />} />
            <Route path="directory" element={<DirectoryPage />} />
          </Route>
          <Route element={<RequirePermission module="audit" action="VIEW" />}>
            <Route path="administration/audit" element={<AuditLogPage />} />
            <Route path="administration/access-review" element={<AccessReviewPage />} />
          </Route>
          <Route element={<RequirePermission module="children" action="VIEW" />}>
            <Route path="children" element={<ChildrenPage />} />
            <Route path="children/:id" element={<ChildDetailPage />} />
            <Route path="welfare" element={<WelfarePage />} />
          </Route>
          <Route element={<RequirePermission module="education" action="VIEW" />}>
            <Route path="education" element={<EducationPage />} />
            <Route path="education/:id" element={<EducationRecordPage />} />
          </Route>
          <Route element={<RequirePermission module="finance" action="VIEW" />}>
            <Route path="finance" element={<FinancePage />} />
            <Route path="finance/ledger" element={<LedgerPage />} />
            <Route path="finance/ledger/:id" element={<EntryPage />} />
          </Route>
          <Route element={<RequirePermission module="hr" action="VIEW" />}>
            <Route path="hr" element={<HrPage />} />
            <Route path="hr/:id" element={<EmployeePage />} />
          </Route>
          <Route element={<RequirePermission module="procurement" action="VIEW" />}>
            <Route path="procurement" element={<ProcurementPage />} />
          </Route>
          <Route element={<RequirePermission module="donors" action="VIEW" />}>
            <Route path="donors" element={<DonorsPage />} />
          </Route>
          <Route element={<RequirePermission module="projects" action="VIEW" />}>
            <Route path="projects" element={<ProjectsPage />} />
          </Route>
          <Route element={<RequirePermission module="stores" action="VIEW" />}>
            <Route path="stores" element={<StoresPage />} />
          </Route>
          <Route element={<RequirePermission module="medical" action="VIEW" />}>
            <Route path="medical" element={<MedicalPage />} />
            <Route path="medical/:id" element={<MedicalRecordPage />} />
          </Route>
          <Route element={<RequirePermission module="devices" action="VIEW" />}>
            <Route path="administration/devices" element={<DevicesPage />} />
          </Route>
          <Route element={<RequirePermission module="sync_review" action="VIEW" />}>
            <Route path="administration/held-changes" element={<HeldChangesPage />} />
          </Route>
          <Route element={<RequirePermission module="approvals" action="VIEW" />}>
            <Route path="approvals" element={<ApprovalsPage />} />
            <Route path="approvals/limits" element={<LimitsPage />} />
            <Route path="approvals/delegation" element={<DelegationPage />} />
            <Route path="approvals/board-representative" element={<BoardRepresentativePage />} />
            <Route path="approvals/:id" element={<RequestDetailPage />} />
          </Route>
          <Route element={<RequirePermission module="approvals" action="CREATE" />}>
            <Route path="approvals/new" element={<NewRequestPage />} />
          </Route>
          <Route element={<RequirePermission module="users" action="MANAGE_USERS" />}>
            <Route path="approvals/role-grant" element={<RoleGrantPage />} />
          </Route>
          <Route path="modules/:slug" element={<ModulePlaceholderPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
