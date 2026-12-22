"""All HR changes go through here, audited in the same transaction (D-151 to D-155).

Audit entries carry the employee number and the names of the fields that changed, never the
values (no personal data in the audit log).
"""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import OPEN_STATUSES, ApprovalRequest
from apps.audit import events
from apps.audit.service import record as audit
from apps.organisation.models import Department, Position
from apps.rbac.permissions import can

from .models import Employee, EmployeeSensitive, EmployeeSequence, LeaveRequest, LeaveType

User = get_user_model()

STATUTORY_ANNUAL_DAYS = 28
BASIC_FIELDS = ("first_name", "last_name", "phone", "email", "job_title", "employment_type")
SENSITIVE_FIELDS = (
    "date_of_birth",
    "national_id",
    "home_address",
    "emergency_contact_name",
    "emergency_contact_phone",
    "bank_name",
    "bank_account",
)


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "hr", action):
        raise PermissionDenied("You do not have permission to do this.")


def _log(event, actor, object_type="hr.Employee", object_id="", **meta):
    audit(event, actor=actor, object_type=object_type, object_id=object_id, metadata=meta)


def _next_number():
    key = f"EMP-{timezone.now().year}"
    EmployeeSequence.objects.bulk_create([EmployeeSequence(key=key)], ignore_conflicts=True)
    row = EmployeeSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:04d}"


def _link_user(username, employee=None):
    if not username:
        return None
    user = User.objects.filter(username__iexact=username.strip(), status="ACTIVE").first()
    if user is None:
        _invalid("username", "No active account has that username.")
    taken = Employee.objects.filter(user=user)
    if employee:
        taken = taken.exclude(pk=employee.pk)
    if taken.exists():
        _invalid("username", "That account is already linked to another employee.")
    return user


# --- Directory ------------------------------------------------------------------------------


def employees_queryset(params):
    qs = Employee.objects.select_related("department", "position")
    if q := (params.get("q") or "").strip():
        qs = qs.filter(
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(number__icontains=q)
            | Q(job_title__icontains=q)
        )
    if params.get("status") in ("ACTIVE", "ENDED"):
        qs = qs.filter(status=params["status"])
    if params.get("department"):
        qs = qs.filter(department_id=params["department"])
    return qs


@transaction.atomic
def add_employee(actor, data) -> Employee:
    _need(actor, "CREATE")
    department = Department.objects.filter(pk=data["department"], is_archived=False).first()
    if department is None:
        _invalid("department", "Choose a department.")
    position = None
    if data.get("position"):
        position = Position.objects.filter(pk=data["position"], is_archived=False).first()
        if position is None or position.department_id != department.pk:
            _invalid("position", "Choose a post in that department.")
    user = _link_user(data.get("username"))
    employee = Employee.objects.create(
        number=_next_number(),
        department=department,
        position=position,
        user=user,
        created_by=actor,
        **{
            k: (data.get(k) or "").strip()
            for k in ("first_name", "last_name", "phone", "email", "job_title")
        },
        employment_type=data["employment_type"],
        start_date=data["start_date"],
    )
    EmployeeSensitive.objects.create(employee=employee, updated_by=actor)
    _log(events.HR_EMPLOYEE_ADDED, actor, object_id=employee.pk, number=employee.number)
    return employee


@transaction.atomic
def change_employee(actor, pk, data) -> Employee:
    _need(actor, "EDIT")
    employee = Employee.objects.select_for_update().get(pk=pk)
    changed = []
    for field in BASIC_FIELDS:
        if field in data and data[field] != getattr(employee, field):
            setattr(
                employee,
                field,
                data[field].strip() if isinstance(data[field], str) else data[field],
            )
            changed.append(field)
    if "department" in data or "position" in data:
        department = Department.objects.filter(
            pk=data.get("department", employee.department_id), is_archived=False
        ).first()
        if department is None:
            _invalid("department", "Choose a department.")
        position_id = data.get("position", employee.position_id)
        position = (
            Position.objects.filter(pk=position_id, is_archived=False).first()
            if position_id
            else None
        )
        if position_id and (position is None or position.department_id != department.pk):
            _invalid("position", "Choose a post in that department.")
        if department.pk != employee.department_id:
            changed.append("department")
        if (position.pk if position else None) != employee.position_id:
            changed.append("position")
        employee.department, employee.position = department, position
    if "username" in data:
        employee.user = _link_user(data["username"], employee)
        changed.append("account_link")
    if employee.status == "ENDED" and changed:
        _invalid("status", "Employment has ended; the record can no longer be changed.")
    if changed:
        employee.save()
        _log(
            events.HR_EMPLOYEE_CHANGED,
            actor,
            object_id=employee.pk,
            number=employee.number,
            fields=changed,
        )
    return employee


EMPLOYER_INITIATED = ("DISMISSED", "REDUNDANCY", "OTHER")  # D-157


def _apply_end(employee, actor, end_date, reason):
    employee.status, employee.end_date, employee.end_reason = "ENDED", end_date, reason
    employee.save()
    _log(
        events.HR_EMPLOYMENT_ENDED,
        actor,
        object_id=employee.pk,
        number=employee.number,
        reason=reason,
    )


def open_termination(employee):
    return ApprovalRequest.objects.filter(
        request_type="EMPLOYMENT_TERMINATION",
        status__in=OPEN_STATUSES,
        payload__employee_id=str(employee.pk),
    ).first()


@transaction.atomic
def end_employment(actor, pk, end_date, reason, procedure_note=""):
    """Resignation, retirement, contract end and death take effect at once. An
    employer-initiated ending (dismissal, redundancy, other) is only requested here; it takes
    effect when the Executive Director approves it (the Board's designated representative if the
    employee is the Executive Director). Returns (employee, request or None)."""
    _need(actor, "EDIT")
    employee = Employee.objects.select_for_update().get(pk=pk)
    if employee.status == "ENDED":
        _invalid("status", "Employment has already ended.")
    if reason not in dict(Employee.EndReason.choices):
        _invalid("reason", "Choose a reason.")
    if end_date < employee.start_date:
        _invalid("end_date", "The end date cannot be before the start date.")
    if LeaveRequest.objects.filter(employee=employee, status="PENDING").exists():
        _invalid("status", "Decide or cancel the open leave requests first.")
    if open_termination(employee):
        _invalid("status", "A termination request for this employee is already waiting.")
    if reason not in EMPLOYER_INITIATED:
        _apply_end(employee, actor, end_date, reason)
        return employee, None
    note = (procedure_note or "").strip()
    if len(note) < 20:
        _invalid(
            "procedure_note",
            "Describe the grounds and the fair procedure followed (notice, hearing, "
            "warnings, the employee's response).",
        )
    from apps.accounts import board
    from apps.approvals import services as approvals

    target_is_ed = bool(employee.user_id) and board.holds_role_code(
        employee.user, "EXECUTIVE_DIRECTOR"
    )
    request = approvals.request_termination(
        actor,
        employee=employee,
        reason_label=Employee.EndReason(reason).label,
        end_date=end_date,
        note=note,
        payload={
            "employee_id": str(employee.pk),
            "employee_name": employee.full_name,
            "employee_number": employee.number,
            "employee_user_id": str(employee.user_id) if employee.user_id else None,
            "target_is_ed": target_is_ed,
            "reason_code": reason,
        },
    )
    _log(
        events.HR_TERMINATION_REQUESTED,
        actor,
        object_id=employee.pk,
        number=employee.number,
        reason=reason,
    )
    return employee, request


def termination_decided(request, actor, *, approved):
    """Called by the Approval Centre. Only an approval ends the employment."""
    employee = (
        Employee.objects.select_for_update().filter(pk=request.payload.get("employee_id")).first()
    )
    if employee is None or employee.status == "ENDED":
        return
    if not approved:
        _log(
            events.HR_TERMINATION_NOT_APPROVED,
            actor,
            object_id=employee.pk,
            number=employee.number,
            outcome=request.status,
        )
        return
    end = date.fromisoformat(request.payload["end_date"])
    for leave in LeaveRequest.objects.filter(employee=employee, status="PENDING"):
        leave.status = "CANCELLED"
        leave.decided_at = timezone.now()
        leave.save(update_fields=["status", "decided_at"])
    _apply_end(employee, actor, end, request.payload["reason_code"])


# --- Sensitive tier -------------------------------------------------------------------------


def sensitive_of(actor, pk) -> EmployeeSensitive:
    """Opening the personal tier needs `hr` EDIT and is always audited."""
    _need(actor, "EDIT")
    employee = Employee.objects.get(pk=pk)
    row, _ = EmployeeSensitive.objects.get_or_create(employee=employee)
    _log(events.HR_SENSITIVE_VIEWED, actor, object_id=employee.pk, number=employee.number)
    return row


@transaction.atomic
def change_sensitive(actor, pk, data) -> EmployeeSensitive:
    _need(actor, "EDIT")
    employee = Employee.objects.get(pk=pk)
    row, _ = EmployeeSensitive.objects.select_for_update().get_or_create(employee=employee)
    changed = []
    for field in SENSITIVE_FIELDS:
        if field in data:
            value = data[field]
            value = value.strip() if isinstance(value, str) else value
            if value != getattr(row, field):
                setattr(row, field, value)
                changed.append(field)
    if changed:
        row.updated_by = actor
        row.save()
        _log(
            events.HR_SENSITIVE_CHANGED,
            actor,
            object_id=employee.pk,
            number=employee.number,
            fields=changed,
        )
    return row


# --- Leave ----------------------------------------------------------------------------------


def working_days(start: date, end: date) -> int:
    """Monday to Friday, both ends included."""
    return sum(
        1 for i in range((end - start).days + 1) if (start + timedelta(days=i)).weekday() < 5
    )


def calendar_days(start: date, end: date) -> int:
    """Every day, weekends and public holidays included (the statutory annual leave rule)."""
    return (end - start).days + 1


def count_days(leave_type, start: date, end: date) -> int:
    if leave_type.count_method == "CALENDAR":
        return calendar_days(start, end)
    return working_days(start, end)


def _anniversary(start: date, year: int) -> date:
    try:
        return start.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def leave_cycle(employee, on: date):
    """The 12-month leave cycle (first day, last day) that contains `on`, counted from the
    employee's start date (D-158)."""
    first = _anniversary(employee.start_date, on.year)
    if first > on:
        first = _anniversary(employee.start_date, on.year - 1)
    if first < employee.start_date:
        first = employee.start_date
    nxt = _anniversary(employee.start_date, first.year + 1)
    return first, nxt - timedelta(days=1)


@transaction.atomic
def save_leave_type(actor, data, pk=None) -> LeaveType:
    _need(actor, "EDIT")
    name = (data.get("name") or "").strip()
    if not name:
        _invalid("name", "This is required.")
    clash = LeaveType.objects.filter(name__iexact=name)
    if pk:
        clash = clash.exclude(pk=pk)
    if clash.exists():
        _invalid("name", "There is already a leave type with that name.")
    row = LeaveType.objects.get(pk=pk) if pk else LeaveType()
    count = data.get("count_method") or row.count_method
    if count not in dict(LeaveType.Count.choices):
        _invalid("count_method", "Choose how days are counted.")
    annual_days = data.get("annual_days", row.annual_days if pk else None)
    is_active = data.get("is_active", row.is_active if pk else True)
    if row.is_statutory:
        if name != row.name:
            _invalid("name", "The statutory annual leave type cannot be renamed.")
        if annual_days is None or annual_days < STATUTORY_ANNUAL_DAYS:
            _invalid(
                "annual_days",
                f"Annual leave cannot be below the statutory {STATUTORY_ANNUAL_DAYS} "
                "calendar days. "
                "A higher entitlement is allowed where the Home's approved staff policy gives one.",
            )
        if not is_active:
            _invalid("is_active", "The statutory annual leave type cannot be switched off.")
        count = "CALENDAR"
    row.name, row.annual_days, row.is_active, row.count_method = name, annual_days, is_active, count
    row.save()
    _log(events.HR_LEAVE_TYPE_CHANGED, actor, "hr.LeaveType", row.pk, name=name)
    return row


def used_days(employee, leave_type, on: date) -> int:
    first, last = leave_cycle(employee, on)
    return (
        LeaveRequest.objects.filter(
            employee=employee,
            leave_type=leave_type,
            status__in=("PENDING", "APPROVED"),
            start_date__range=(first, last),
        ).aggregate(total=Sum("days"))["total"]
        or 0
    )


def balance(employee, leave_type, on: date):
    if leave_type.annual_days is None:
        return None
    return leave_type.annual_days - used_days(employee, leave_type, on)


@transaction.atomic
def request_leave(actor, data) -> LeaveRequest:
    _need(actor, "CREATE")
    employee = Employee.objects.select_for_update().filter(pk=data["employee"]).first()
    if employee is None:
        _invalid("employee", "Choose an employee.")
    if employee.status != "ACTIVE":
        _invalid("employee", "Employment has ended.")
    leave_type = LeaveType.objects.filter(pk=data["leave_type"], is_active=True).first()
    if leave_type is None:
        _invalid("leave_type", "Choose a type of leave.")
    start, end = data["start_date"], data["end_date"]
    if end < start:
        _invalid("end_date", "The last day cannot be before the first day.")
    if start < employee.start_date:
        _invalid("start_date", "Leave cannot start before employment did.")
    first, last = leave_cycle(employee, start)
    if end > last:
        _invalid(
            "end_date",
            f"This leave cycle ends on {last.isoformat()}. Split the leave into two requests.",
        )
    days = count_days(leave_type, start, end)
    if days < 1:
        _invalid("start_date", "That period has no working days.")
    overlap = LeaveRequest.objects.filter(
        employee=employee,
        status__in=("PENDING", "APPROVED"),
        start_date__lte=end,
        end_date__gte=start,
    )
    if overlap.exists():
        _invalid("start_date", "This overlaps leave already requested or approved.")
    left = balance(employee, leave_type, start)
    if left is not None and days > left:
        _invalid(
            "end_date", f"Only {max(left, 0)} working days of {leave_type.name} remain this year."
        )
    reason = (data.get("reason") or "").strip()
    leave = LeaveRequest.objects.create(
        employee=employee,
        leave_type=leave_type,
        start_date=start,
        end_date=end,
        days=days,
        reason=reason,
        requested_by=actor,
    )
    request = approvals.request_leave(
        actor,
        employee=employee,
        title=f"{leave_type.name}: {employee.number}, {days} working days",
        description="",  # the reason stays in the HR record, not in the approval request
        payload={
            "leave_id": str(leave.pk),
            "employee_name": employee.full_name,
            "employee_number": employee.number,
            "employee_user_id": str(employee.user_id) if employee.user_id else None,
            "leave_type": leave_type.name,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "days": days,
        },
    )
    leave.request = request
    leave.save(update_fields=["request"])
    _log(
        events.HR_LEAVE_REQUESTED,
        actor,
        "hr.LeaveRequest",
        leave.pk,
        number=employee.number,
        days=days,
    )
    return leave


def leave_decided(request, actor, *, approved):
    """Called by the Approval Centre when a leave request is approved, rejected or cancelled."""
    leave = (
        LeaveRequest.objects.select_for_update().filter(pk=request.payload.get("leave_id")).first()
    )
    if leave is None or leave.status != "PENDING":
        return
    if approved:
        leave.status = "APPROVED"
    else:
        leave.status = "CANCELLED" if request.status == "CANCELLED" else "REJECTED"
    leave.decided_at = timezone.now()
    leave.save(update_fields=["status", "decided_at"])
    _log(events.HR_LEAVE_DECIDED, actor, "hr.LeaveRequest", leave.pk, outcome=leave.status)


def balances(employee, on: date):
    first, last = leave_cycle(employee, on)
    return [
        {
            "cycle_start": first.isoformat(),
            "cycle_end": last.isoformat(),
            "count_method": t.count_method,
            "is_statutory": t.is_statutory,
            "leave_type": t.name,
            "leave_type_id": str(t.pk),
            "annual_days": t.annual_days,
            "used_days": used_days(employee, t, on),
            "remaining_days": balance(employee, t, on),
        }
        for t in LeaveType.objects.filter(is_active=True)
    ]
