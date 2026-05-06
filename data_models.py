"""
Production data schemas, validation helpers, and migration utilities for the
AI Attendance System.

Canonical session_state structures:
- st.session_state.students: list of student records
- st.session_state.period_attendance: flat list of attendance records
- st.session_state.timetable: flat list of timetable period records

The backward compatibility helpers intentionally live at the edge of the app.
They let legacy UI code read day-grouped timetable data without reintroducing
nested session_state storage.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


VALID_DAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

VALID_STATUSES = ["Present", "Absent", "Late"]
VALID_PERIOD_TYPES = ["lecture", "lab", "practical", "break", "recess"]
BREAK_SUBJECTS = {"break", "recess"}


def _clean_str(value: Any, default: str = "") -> str:
    """Return a stripped string, using default for missing values."""
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _parse_datetime(value: Any) -> datetime:
    """
    Parse a datetime from strings/datetime values.

    Session state keeps created_at as a datetime. The JSON layer converts it to
    and from ISO strings when persisting data.
    """
    if isinstance(value, datetime):
        return value

    if isinstance(value, str) and value.strip():
        for parser in (
            datetime.fromisoformat,
            lambda raw: datetime.strptime(raw, "%Y-%m-%d %H:%M:%S"),
            lambda raw: datetime.strptime(raw, "%Y-%m-%d"),
        ):
            try:
                return parser(value.strip())
            except (TypeError, ValueError):
                continue

    return datetime.now()


def _format_date(value: Any) -> str:
    """Normalize a date value to YYYY-MM-DD."""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")

    text = _clean_str(value)
    if text:
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass

    return datetime.now().strftime("%Y-%m-%d")


def _format_time(value: Any) -> str:
    """Normalize a time value to HH:MM, or blank when unavailable."""
    text = _clean_str(value)
    if not text:
        return ""

    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            continue

    return text


def _normalize_period(period: Any, default: str = "1") -> str:
    """Normalize period identifiers like P1 to 1 for the production schema."""
    text = _clean_str(period, default)
    if len(text) > 1 and text[0].upper() == "P" and text[1:].isdigit():
        return str(int(text[1:]))
    if text.isdigit():
        return str(int(text))
    return text


def _infer_period_type(subject: Any, explicit: Any = None) -> str:
    """Infer legacy period type from explicit metadata or subject labels."""
    explicit_type = _clean_str(explicit).lower()
    if explicit_type in VALID_PERIOD_TYPES:
        return explicit_type

    subject_text = _clean_str(subject).lower()
    if subject_text in BREAK_SUBJECTS:
        return subject_text

    return "lecture"


def _student_iter(old_students: Any) -> List[Dict[str, Any]]:
    """Accept list-based and older dict-based student storage."""
    if isinstance(old_students, list):
        return [s for s in old_students if isinstance(s, dict)]

    if isinstance(old_students, dict):
        students = []
        for key, value in old_students.items():
            if isinstance(value, dict):
                student = value.copy()
                student.setdefault("roll_no", key)
                students.append(student)
        return students

    return []


class StudentSchema:
    """Standardized student record schema."""

    @staticmethod
    def create(
        roll_no: str,
        name: str,
        branch: str,
        class_name: str,
        prn: Optional[str] = None,
        photo: Optional[Any] = None,
        created_at: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Create a student record.

        Core production fields are roll_no, name, branch, class, and created_at.
        prn/photo are preserved as temporary UI metadata so existing workflows
        keep working during the data-layer transition.
        """
        student = {
            "roll_no": _clean_str(roll_no),
            "name": _clean_str(name),
            "branch": _clean_str(branch, "Unknown"),
            "class": _clean_str(class_name, "Unknown"),
            "created_at": _parse_datetime(created_at),
        }

        prn_value = _clean_str(prn)
        if prn_value:
            student["prn"] = prn_value

        if photo is not None:
            student["photo"] = photo

        return student


class AttendanceRecordSchema:
    """Standardized flat attendance record schema."""

    @staticmethod
    def create(
        date: str,
        roll_no: str,
        name: str,
        subject: str,
        period: str,
        status: str,
        day: Optional[str] = None,
        entry_time: Optional[str] = "",
        exit_time: Optional[str] = "",
        period_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a flat attendance record.

        day and period_type are accepted for legacy callers, but canonical
        attendance records stay flat and do not contain nested attendance maps.
        """
        normalized_status = _clean_str(status, "Absent").title()
        if normalized_status not in VALID_STATUSES:
            raise ValueError(
                f"Invalid status: {status}. Must be Present, Absent, or Late"
            )

        return {
            "date": _format_date(date),
            "roll_no": _clean_str(roll_no),
            "name": _clean_str(name, "Unknown"),
            "subject": _clean_str(subject, "-"),
            "period": _normalize_period(period),
            "status": normalized_status,
            "entry_time": _format_time(entry_time),
            "exit_time": _format_time(exit_time),
        }


class TimetableSchema:
    """Standardized timetable period schema."""

    @staticmethod
    def create(
        day: str,
        period: str,
        subject: str,
        start_time: str,
        end_time: str,
        period_type: str = "lecture",
    ) -> Dict[str, Any]:
        """
        Create a timetable record.

        The production timetable schema is flat. period_type is accepted from
        old callers and kept as optional metadata only when it carries useful
        non-default meaning for the current UI.
        """
        normalized_type = _infer_period_type(subject, period_type)
        normalized_subject = _clean_str(subject)
        if normalized_type in BREAK_SUBJECTS and not normalized_subject:
            normalized_subject = normalized_type.title()

        record = {
            "day": _clean_str(day),
            "period": _normalize_period(period),
            "subject": normalized_subject,
            "start_time": _format_time(start_time),
            "end_time": _format_time(end_time),
        }

        if normalized_type != "lecture":
            record["period_type"] = normalized_type

        return record


class ValidationHelpers:
    """Input validation functions for all production data records."""

    @staticmethod
    def validate_student(student: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        if not isinstance(student, dict):
            return False, "Student must be a dictionary"

        for field in ["roll_no", "name", "branch", "class", "created_at"]:
            if field not in student or student[field] in (None, ""):
                return False, f"Missing required field: {field}"

        for field in ["roll_no", "name", "branch", "class"]:
            if not isinstance(student[field], str) or not student[field].strip():
                return False, f"{field} must be a non-empty string"

        if not isinstance(student["created_at"], datetime):
            return False, "created_at must be a datetime"

        if "prn" in student and student["prn"] is not None:
            if not isinstance(student["prn"], str):
                return False, "prn must be string or None"

        if "photo" in student and student["photo"] is not None:
            if not isinstance(student["photo"], (bytes, str)):
                return False, "photo must be bytes, base64 string, or None"

        return True, None

    @staticmethod
    def validate_attendance_record(record: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        if not isinstance(record, dict):
            return False, "Attendance record must be a dictionary"

        required_fields = [
            "date",
            "roll_no",
            "name",
            "subject",
            "period",
            "status",
            "entry_time",
            "exit_time",
        ]
        for field in required_fields:
            if field not in record or record[field] is None:
                return False, f"Missing required field: {field}"

        try:
            datetime.strptime(record["date"], "%Y-%m-%d")
        except (TypeError, ValueError):
            return False, f"Invalid date format: {record.get('date')}. Use YYYY-MM-DD"

        if record["status"] not in VALID_STATUSES:
            return False, f"Invalid status: {record['status']}"

        for field in ["roll_no", "name", "subject", "period", "entry_time", "exit_time"]:
            if not isinstance(record[field], str):
                return False, f"{field} must be a string"

        for time_field in ["entry_time", "exit_time"]:
            value = record.get(time_field, "")
            if value:
                try:
                    datetime.strptime(value, "%H:%M")
                except ValueError:
                    return False, f"Invalid {time_field} format: {value}. Use HH:MM"

        return True, None

    @staticmethod
    def validate_timetable_period(period: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        if not isinstance(period, dict):
            return False, "Timetable period must be a dictionary"

        for field in ["day", "period", "subject", "start_time", "end_time"]:
            if field not in period or period[field] in (None, ""):
                return False, f"Missing required field: {field}"

        if period["day"] not in VALID_DAYS:
            return False, f"Invalid day: {period['day']}"

        for field in ["period", "subject"]:
            if not isinstance(period[field], str) or not period[field].strip():
                return False, f"{field} must be a non-empty string"

        for time_field in ["start_time", "end_time"]:
            try:
                datetime.strptime(period[time_field], "%H:%M")
            except (TypeError, ValueError):
                return False, f"Invalid {time_field} format: {period[time_field]}. Use HH:MM"

        if "period_type" in period:
            if period["period_type"] not in VALID_PERIOD_TYPES:
                return False, f"Invalid period_type: {period['period_type']}"

        return True, None


class DataMigration:
    """Migration utilities for converting legacy data into canonical lists."""

    @staticmethod
    def migrate_students_old_to_new(old_students: Any) -> List[Dict[str, Any]]:
        migrated = []
        seen_rolls = set()

        for old_student in _student_iter(old_students):
            try:
                new_student = StudentSchema.create(
                    roll_no=old_student.get("roll_no", ""),
                    name=old_student.get("name", "Unknown"),
                    branch=old_student.get("branch", "Unknown"),
                    class_name=old_student.get("class", old_student.get("class_name", "Unknown")),
                    prn=old_student.get("prn"),
                    photo=old_student.get("photo"),
                    created_at=old_student.get("created_at"),
                )

                roll_no = new_student.get("roll_no")
                if not roll_no or roll_no in seen_rolls:
                    continue

                is_valid, _ = ValidationHelpers.validate_student(new_student)
                if is_valid:
                    migrated.append(new_student)
                    seen_rolls.add(roll_no)
            except Exception:
                continue

        return migrated

    @staticmethod
    def migrate_period_attendance_old_to_new(
        old_attendance: Any,
        students: Optional[List[Dict[str, Any]]] = None,
        timetable: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """
        Migrate nested or already-flat attendance into flat records.

        Supported old formats:
        - {"attendance": {"101": "Present"}} nested per period
        - {"roll_no": "101", "status": "Present"} individual records
        """
        if isinstance(old_attendance, dict):
            records = [r for r in old_attendance.values() if isinstance(r, dict)]
        elif isinstance(old_attendance, list):
            records = [r for r in old_attendance if isinstance(r, dict)]
        else:
            return []

        name_by_roll = {
            _clean_str(student.get("roll_no")): _clean_str(student.get("name"), "Unknown")
            for student in (students or [])
            if isinstance(student, dict)
        }

        migrated_by_key: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}

        for source in records:
            date = source.get("date", datetime.now().strftime("%Y-%m-%d"))
            period = source.get("period", "1")
            subject = source.get("subject", "-")
            entry_time = source.get("entry_time", "")
            exit_time = source.get("exit_time", "")

            attendance_map = source.get("attendance")
            if isinstance(attendance_map, dict):
                names = source.get("attendance_by_name", {})
                for roll_no, status in attendance_map.items():
                    roll = _clean_str(roll_no)
                    name = (
                        _clean_str(names.get(roll), "")
                        if isinstance(names, dict)
                        else ""
                    )
                    name = name or name_by_roll.get(roll, "Unknown")
                    try:
                        new_record = AttendanceRecordSchema.create(
                            date=date,
                            roll_no=roll,
                            name=name,
                            subject=subject,
                            period=period,
                            status=status,
                            entry_time=entry_time,
                            exit_time=exit_time,
                        )
                        is_valid, _ = ValidationHelpers.validate_attendance_record(new_record)
                        if is_valid:
                            key = (
                                new_record["date"],
                                new_record["roll_no"],
                                new_record["subject"],
                                new_record["period"],
                            )
                            migrated_by_key[key] = new_record
                    except Exception:
                        continue
                continue

            if "roll_no" in source:
                roll = _clean_str(source.get("roll_no"))
                try:
                    new_record = AttendanceRecordSchema.create(
                        date=date,
                        roll_no=roll,
                        name=source.get("name") or name_by_roll.get(roll, "Unknown"),
                        subject=subject,
                        period=period,
                        status=source.get("status", "Absent"),
                        entry_time=entry_time,
                        exit_time=exit_time,
                    )
                    is_valid, _ = ValidationHelpers.validate_attendance_record(new_record)
                    if is_valid:
                        key = (
                            new_record["date"],
                            new_record["roll_no"],
                            new_record["subject"],
                            new_record["period"],
                        )
                        migrated_by_key[key] = new_record
                except Exception:
                    continue

        return list(migrated_by_key.values())

    @staticmethod
    def migrate_timetable_old_to_new(old_timetable: Any) -> List[Dict[str, Any]]:
        """
        Migrate timetable storage into a flat list.

        Supported old formats:
        - {"Monday": [{"type": "lecture", ...}]}
        - [{"day": "Monday", "period": "1", ...}]
        """
        source_rows: List[Dict[str, Any]] = []

        if isinstance(old_timetable, dict):
            for day, periods in old_timetable.items():
                if not isinstance(periods, list):
                    continue
                for idx, period_data in enumerate(periods, 1):
                    if not isinstance(period_data, dict):
                        continue
                    row = period_data.copy()
                    row["day"] = day
                    row.setdefault("period", str(idx))
                    source_rows.append(row)
        elif isinstance(old_timetable, list):
            counters = {day: 0 for day in VALID_DAYS}
            for item in old_timetable:
                if not isinstance(item, dict):
                    continue
                row = item.copy()
                day = row.get("day")
                if day in counters:
                    counters[day] += 1
                    row.setdefault("period", str(counters[day]))
                source_rows.append(row)
        else:
            return []

        migrated_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}

        for row in source_rows:
            try:
                period_type = row.get("period_type", row.get("type", "lecture"))
                subject = row.get("subject")
                if not subject and _infer_period_type(subject, period_type) in BREAK_SUBJECTS:
                    subject = _infer_period_type(subject, period_type).title()

                new_period = TimetableSchema.create(
                    day=row.get("day", ""),
                    period=row.get("period", "1"),
                    subject=subject or "-",
                    start_time=row.get("start_time", "09:00"),
                    end_time=row.get("end_time", "10:00"),
                    period_type=period_type,
                )

                is_valid, _ = ValidationHelpers.validate_timetable_period(new_period)
                if is_valid:
                    migrated_by_key[(new_period["day"], new_period["period"])] = new_period
            except Exception:
                continue

        return sorted(
            migrated_by_key.values(),
            key=lambda item: (
                VALID_DAYS.index(item["day"]) if item["day"] in VALID_DAYS else 999,
                int(item["period"]) if item["period"].isdigit() else 999,
                item["period"],
            ),
        )


class BackwardCompatibility:
    """Temporary adapters for legacy UI/reporting code."""

    @staticmethod
    def convert_new_attendance_to_period_format(flat_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convert flat attendance into the old nested period view."""
        period_records: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

        for record in flat_records or []:
            if not isinstance(record, dict):
                continue

            date = record.get("date")
            period = record.get("period", "1")
            subject = record.get("subject", "-")
            key = (date, period, subject)

            if key not in period_records:
                period_records[key] = {
                    "date": date,
                    "period": period,
                    "subject": subject,
                    "attendance": {},
                    "attendance_by_name": {},
                }

            roll_no = record.get("roll_no")
            if roll_no:
                period_records[key]["attendance"][roll_no] = record.get("status", "Absent")
                period_records[key]["attendance_by_name"][roll_no] = record.get("name", "Unknown")

        return list(period_records.values())

    @staticmethod
    def convert_new_timetable_to_dict_format(timetable_records: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Convert the flat timetable list into a day-keyed view for old callers."""
        timetable_dict: Dict[str, List[Dict[str, Any]]] = {day: [] for day in VALID_DAYS}

        records = sorted(
            [r for r in (timetable_records or []) if isinstance(r, dict)],
            key=lambda item: (
                VALID_DAYS.index(item.get("day")) if item.get("day") in VALID_DAYS else 999,
                int(item.get("period", "999")) if str(item.get("period", "")).isdigit() else 999,
                str(item.get("period", "")),
            ),
        )

        for record in records:
            day = record.get("day")
            if day not in timetable_dict:
                continue

            period_type = _infer_period_type(record.get("subject"), record.get("period_type"))
            timetable_dict[day].append(
                {
                    "period": record.get("period", str(len(timetable_dict[day]) + 1)),
                    "type": period_type,
                    "subject": record.get("subject", "-"),
                    "start_time": record.get("start_time", ""),
                    "end_time": record.get("end_time", ""),
                }
            )

        return timetable_dict


SCHEMA_REFERENCE = {
    "student": {
        "description": "List-based student record",
        "fields": {
            "roll_no": {"type": "str", "required": True},
            "name": {"type": "str", "required": True},
            "branch": {"type": "str", "required": True},
            "class": {"type": "str", "required": True},
            "created_at": {"type": "datetime", "required": True},
        },
    },
    "attendance_record": {
        "description": "Flat attendance record per student per period",
        "fields": {
            "date": {"type": "str (YYYY-MM-DD)", "required": True},
            "roll_no": {"type": "str", "required": True},
            "name": {"type": "str", "required": True},
            "subject": {"type": "str", "required": True},
            "period": {"type": "str", "required": True},
            "status": {"type": "str (Present|Absent|Late)", "required": True},
            "entry_time": {"type": "str (HH:MM or blank)", "required": True},
            "exit_time": {"type": "str (HH:MM or blank)", "required": True},
        },
    },
    "timetable": {
        "description": "Flat timetable period record",
        "fields": {
            "day": {"type": "str", "required": True},
            "period": {"type": "str", "required": True},
            "subject": {"type": "str", "required": True},
            "start_time": {"type": "str (HH:MM)", "required": True},
            "end_time": {"type": "str (HH:MM)", "required": True},
        },
    },
}
