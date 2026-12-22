from rest_framework import serializers

from .models import Employee


class EmployeeInput(serializers.Serializer):
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    phone = serializers.CharField(max_length=40, required=False, allow_blank=True)
    email = serializers.CharField(max_length=160, required=False, allow_blank=True)
    department = serializers.UUIDField()
    position = serializers.UUIDField(required=False, allow_null=True)
    job_title = serializers.CharField(max_length=120)
    employment_type = serializers.ChoiceField(choices=[c for c, _ in Employee.Type.choices])
    start_date = serializers.DateField()
    username = serializers.CharField(max_length=150, required=False, allow_blank=True)


class EmployeeChangeInput(EmployeeInput):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = False
        self.fields["start_date"].read_only = True


class SensitiveInput(serializers.Serializer):
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    national_id = serializers.CharField(max_length=40, required=False, allow_blank=True)
    home_address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    emergency_contact_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    emergency_contact_phone = serializers.CharField(max_length=40, required=False, allow_blank=True)
    bank_name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    bank_account = serializers.CharField(max_length=60, required=False, allow_blank=True)


class EndInput(serializers.Serializer):
    end_date = serializers.DateField()
    reason = serializers.CharField(max_length=20)
    procedure_note = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class LeaveTypeInput(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    annual_days = serializers.IntegerField(
        min_value=0, max_value=366, required=False, allow_null=True
    )
    is_active = serializers.BooleanField(required=False)
    count_method = serializers.CharField(max_length=10, required=False)


class LeaveInput(serializers.Serializer):
    employee = serializers.UUIDField()
    leave_type = serializers.UUIDField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


def employee(e, *, detail=False) -> dict:
    row = {
        "id": str(e.pk),
        "number": e.number,
        "name": e.full_name,
        "first_name": e.first_name,
        "last_name": e.last_name,
        "department": {"id": str(e.department_id), "name": e.department.name},
        "position": e.position.title if e.position else None,
        "job_title": e.job_title,
        "employment_type": e.employment_type,
        "employment_type_label": e.get_employment_type_display(),
        "status": e.status,
        "status_label": e.get_status_display(),
        "start_date": e.start_date.isoformat(),
        "end_date": e.end_date.isoformat() if e.end_date else None,
        "phone": e.phone,
        "email": e.email,
    }
    if detail:
        row["position_id"] = str(e.position_id) if e.position_id else None
        row["end_reason"] = e.end_reason
        row["end_reason_label"] = e.get_end_reason_display() if e.end_reason else ""
        row["has_account"] = bool(e.user_id)
    return row


def sensitive(row) -> dict:
    return {
        "date_of_birth": row.date_of_birth.isoformat() if row.date_of_birth else None,
        "national_id": row.national_id,
        "home_address": row.home_address,
        "emergency_contact_name": row.emergency_contact_name,
        "emergency_contact_phone": row.emergency_contact_phone,
        "bank_name": row.bank_name,
        "bank_account": row.bank_account,
    }


def leave_type(t) -> dict:
    return {
        "id": str(t.pk),
        "name": t.name,
        "annual_days": t.annual_days,
        "is_active": t.is_active,
        "count_method": t.count_method,
        "count_method_label": t.get_count_method_display(),
        "is_statutory": t.is_statutory,
    }


def leave(row, *, with_reason=False) -> dict:
    data = {
        "id": str(row.pk),
        "employee": {
            "id": str(row.employee_id),
            "name": row.employee.full_name,
            "number": row.employee.number,
        },
        "leave_type": row.leave_type.name,
        "start_date": row.start_date.isoformat(),
        "end_date": row.end_date.isoformat(),
        "days": row.days,
        "status": row.status,
        "status_label": row.get_status_display(),
        "request_id": str(row.request_id) if row.request_id else None,
    }
    if with_reason:
        data["reason"] = row.reason
    return data
