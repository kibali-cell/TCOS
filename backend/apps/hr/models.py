"""Human resources (Phase Two, Slice 17).

Two tiers of employee information (D-151): the *basic* record (name, post, department, dates,
status) is readable with `hr` VIEW; the *sensitive* record (national ID, address, next of kin,
bank details) lives in its own table and needs `hr` EDIT. Employees are never deleted (database
trigger): employment is ended with a reason. Leave requests go through the Approval Centre.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL

HR_POLICY = {**ONLINE_ONLY, "classification": "CONFIDENTIAL"}


class EmployeeSequence(models.Model):
    SYNC_POLICY = HR_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.key


class Employee(models.Model):
    SYNC_POLICY = HR_POLICY

    class Type(models.TextChoices):
        PERMANENT = "PERMANENT", "Permanent"
        CONTRACT = "CONTRACT", "Fixed-term contract"
        CASUAL = "CASUAL", "Casual"
        VOLUNTEER = "VOLUNTEER", "Volunteer"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Employed"
        ENDED = "ENDED", "Employment ended"

    class EndReason(models.TextChoices):
        RESIGNED = "RESIGNED", "Resigned"
        CONTRACT_ENDED = "CONTRACT_ENDED", "Contract ended"
        DISMISSED = "DISMISSED", "Dismissed"
        REDUNDANCY = "REDUNDANCY", "Redundancy"
        RETIRED = "RETIRED", "Retired"
        DECEASED = "DECEASED", "Deceased"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=20, unique=True)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=160, blank=True)
    department = models.ForeignKey(
        "organisation.Department", on_delete=models.PROTECT, related_name="+"
    )
    position = models.ForeignKey(
        "organisation.Position", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    job_title = models.CharField(max_length=120)
    employment_type = models.CharField(max_length=10, choices=Type.choices)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    end_reason = models.CharField(max_length=16, choices=EndReason.choices, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    user = models.OneToOneField(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.CheckConstraint(
                name="employee_end_after_start",
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
            ),
            models.CheckConstraint(
                name="employee_ended_has_date_and_reason",
                condition=(
                    Q(status="ACTIVE", end_date__isnull=True, end_reason="")
                    | Q(status="ENDED", end_date__isnull=False) & ~Q(end_reason="")
                ),
            ),
        ]

    def __str__(self):
        return self.number

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


class EmployeeSensitive(models.Model):
    """The personal tier. Never shown with the basic record; every view is audited."""

    SYNC_POLICY = HR_POLICY
    employee = models.OneToOneField(Employee, on_delete=models.PROTECT, related_name="sensitive")
    date_of_birth = models.DateField(null=True, blank=True)
    national_id = models.CharField(max_length=40, blank=True)
    home_address = models.CharField(max_length=300, blank=True)
    emergency_contact_name = models.CharField(max_length=120, blank=True)
    emergency_contact_phone = models.CharField(max_length=40, blank=True)
    bank_name = models.CharField(max_length=80, blank=True)
    bank_account = models.CharField(max_length=60, blank=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"personal details of {self.employee.number}"


class LeaveType(models.Model):
    """Configurable. `annual_days` is the yearly entitlement; null means not counted."""

    SYNC_POLICY = HR_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Count(models.TextChoices):
        CALENDAR = "CALENDAR", "Calendar days (weekends and public holidays count)"
        WORKING = "WORKING", "Working days (Monday to Friday)"

    name = models.CharField(max_length=60, unique=True)
    count_method = models.CharField(max_length=10, choices=Count.choices, default=Count.WORKING)
    # The statutory annual leave type: paid, 28 calendar days per 12-month cycle as a floor (D-158).
    is_statutory = models.BooleanField(default=False)
    annual_days = models.PositiveSmallIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    SYNC_POLICY = HR_POLICY

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Not approved"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leave")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="+")
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.PositiveSmallIntegerField()  # counted by the leave type's method
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    request = models.ForeignKey(
        "approvals.ApprovalRequest", null=True, on_delete=models.PROTECT, related_name="+"
    )
    requested_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                name="leave_end_after_start", condition=Q(end_date__gte=F("start_date"))
            ),
            models.CheckConstraint(name="leave_days_positive", condition=Q(days__gte=1)),
        ]

    def __str__(self):
        return f"leave {self.pk}"
