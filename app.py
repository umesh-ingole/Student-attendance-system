"""
AI Smart Attendance System - MVP (Data-Driven)
A fully functional Streamlit application for attendance management.
Uses Streamlit session_state for real data management.

PRODUCTION REFACTOR (v2.2):
- Standardized data schemas for all data types
- Validation helpers for input data
- Migration utilities for old→new format conversion
- Backward compatibility wrappers for transition
"""

import streamlit as st
from datetime import datetime
import json
import base64
import os
import pandas as pd
from io import BytesIO
from typing import List, Dict, Optional, Tuple, Any
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# Import new standardized data models
from data_models import (
    StudentSchema,
    AttendanceRecordSchema,
    TimetableSchema,
    ValidationHelpers,
    DataMigration,
    BackwardCompatibility,
    SCHEMA_REFERENCE,
    VALID_DAYS
)


# ============================================================================
# A. PAGE CONFIGURATION & STYLING
# ============================================================================

st.set_page_config(
    page_title="AI Smart Attendance System",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for modern, clean UI
st.markdown("""
    <style>
        .metric-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            border-radius: 10px;
            color: white;
            text-align: center;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
        }
        .metric-value {
            font-size: 36px;
            font-weight: bold;
            margin: 10px 0;
        }
        .metric-label {
            font-size: 14px;
            opacity: 0.9;
        }
        .dashboard-header {
            text-align: center;
            padding: 20px 0;
            border-bottom: 2px solid #667eea;
            margin-bottom: 30px;
        }
        .student-item {
            padding: 10px;
            margin: 5px 0;
            background: #f0f0f0;
            border-radius: 5px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
    </style>
""", unsafe_allow_html=True)


# ============================================================================
# B.5 DATA PERSISTENCE FUNCTIONS
# ============================================================================

DATA_FILE = "data.json"
DAY_NAMES = VALID_DAYS


def normalize_period_id(period):
    """Normalize period IDs like P1 to 1."""
    text = str(period or "1").strip()
    if len(text) > 1 and text[0].upper() == "P" and text[1:].isdigit():
        return str(int(text[1:]))
    if text.isdigit():
        return str(int(text))
    return text


def get_period_number(period_index):
    """Convert a zero-based period index to the canonical period string."""
    return str(period_index + 1)


def get_period_type(period):
    """Return a legacy period type for UI labels from a canonical period record."""
    if not period:
        return "lecture"
    period_type = str(period.get("type") or period.get("period_type") or "").lower().strip()
    if period_type:
        return period_type
    subject = str(period.get("subject", "")).lower().strip()
    if subject in ["break", "recess"]:
        return subject
    return "lecture"


def get_period_label(period):
    """Get readable label for a period."""
    if not period:
        return ""
    period_type = get_period_type(period).capitalize()
    subject = period.get("subject", "-")
    start = period.get("start_time", "")
    end = period.get("end_time", "")
    return f"{period_type}: {subject} ({start}-{end})"


def get_timetable_days():
    """Return stable day choices for timetable UI."""
    existing_days = []
    for record in st.session_state.get("timetable", []):
        day = record.get("day") if isinstance(record, dict) else None
        if day and day not in existing_days:
            existing_days.append(day)
    return [day for day in DAY_NAMES if day in DAY_NAMES or day in existing_days]


def get_timetable_by_day():
    """Return a temporary day-keyed timetable view for legacy UI code."""
    return BackwardCompatibility.convert_new_timetable_to_dict_format(
        st.session_state.get("timetable", [])
    )


def get_periods_for_day(day):
    """Return period records for a day using the canonical timetable list."""
    return get_timetable_by_day().get(day, [])


def set_periods_for_day(day, periods):
    """Replace one day's periods while keeping st.session_state.timetable flat."""
    remaining = [
        record for record in st.session_state.get("timetable", [])
        if isinstance(record, dict) and record.get("day") != day
    ]
    new_records = []
    for idx, period in enumerate(periods or [], 1):
        new_records.append(
            TimetableSchema.create(
                day=day,
                period=period.get("period", str(idx)),
                subject=period.get("subject", "-"),
                start_time=period.get("start_time", ""),
                end_time=period.get("end_time", ""),
                period_type=get_period_type(period),
            )
        )
    st.session_state.timetable = DataMigration.migrate_timetable_old_to_new(
        remaining + new_records
    )


def add_timetable_period(day, period_type, subject, start_time, end_time):
    """Append a period to the canonical timetable list."""
    existing = get_periods_for_day(day)
    subject_value = subject if period_type not in ["Break", "Recess"] else period_type
    new_period = TimetableSchema.create(
        day=day,
        period=str(len(existing) + 1),
        subject=subject_value,
        start_time=start_time,
        end_time=end_time,
        period_type=period_type.lower(),
    )
    st.session_state.timetable = DataMigration.migrate_timetable_old_to_new(
        st.session_state.get("timetable", []) + [new_period]
    )


def remove_timetable_period(day, index):
    """Remove a period from one day and renumber that day's periods."""
    periods = get_periods_for_day(day)
    if 0 <= index < len(periods):
        periods.pop(index)
        for idx, period in enumerate(periods, 1):
            period["period"] = str(idx)
        set_periods_for_day(day, periods)


def get_record_day(record):
    """Derive the day for an attendance record without storing nested data."""
    if record.get("day"):
        return record.get("day")
    try:
        return datetime.strptime(record.get("date", ""), "%Y-%m-%d").strftime("%A")
    except (TypeError, ValueError):
        return ""


def get_attendance_period_key(record):
    """Build a stable duplicate-detection key for flat attendance records."""
    return (
        record.get("date"),
        record.get("roll_no"),
        record.get("subject"),
        normalize_period_id(record.get("period")),
    )


def migrate_attendance_to_new_format():
    """Backward-compatible wrapper that now normalizes to the flat schema."""
    st.session_state.period_attendance = DataMigration.migrate_period_attendance_old_to_new(
        st.session_state.get("period_attendance", []),
        students=st.session_state.get("students", []),
        timetable=st.session_state.get("timetable", []),
    )


def convert_bytes_to_base64(photo_bytes):
    """Convert image bytes to base64 string for JSON serialization."""
    if photo_bytes is None or not isinstance(photo_bytes, bytes):
        return None
    return base64.b64encode(photo_bytes).decode('utf-8')


def convert_base64_to_bytes(base64_string):
    """Convert base64 string back to image bytes."""
    if base64_string is None or not isinstance(base64_string, str):
        return None
    try:
        return base64.b64decode(base64_string.encode('utf-8'))
    except Exception:
        return None


def load_data():
    """
    Load data from JSON file with automatic migration to new schema.
    
    MIGRATION:
    - Validates all loaded records
    - Automatically converts old format to new standardized format
    - Logs any records that fail validation
    
    SAFETY:
    - No data loss on migration
    - Invalid records are skipped with warning
    - Session state initialized with valid data only
    """
    try:
        if not os.path.exists(DATA_FILE):
            return  # File doesn't exist yet, use defaults
        
        with open(DATA_FILE, 'r') as f:
            data = json.load(f)
        
        # ===== STUDENTS MIGRATION =====
        st.session_state.students = DataMigration.migrate_students_old_to_new(
            data.get("students", [])
        )

        # Restore photos from base64 if they exist.
        for student in st.session_state.students:
            if student.get("photo") and isinstance(student["photo"], str):
                try:
                    student["photo"] = convert_base64_to_bytes(student["photo"])
                except Exception:
                    student["photo"] = None

        # ===== TIMETABLE MIGRATION =====
        timetable_source = data.get("timetable", [])
        timetable_v2 = data.get("timetable_v2")
        if isinstance(timetable_source, dict) and timetable_v2:
            timetable_source = timetable_v2
        st.session_state.timetable = DataMigration.migrate_timetable_old_to_new(
            timetable_source
        )

        # ===== ATTENDANCE MIGRATION =====
        st.session_state.period_attendance = DataMigration.migrate_period_attendance_old_to_new(
            data.get("period_attendance", []),
            students=st.session_state.students,
            timetable=st.session_state.timetable,
        )

        if "timetable_records" in st.session_state:
            del st.session_state["timetable_records"]

    except Exception as e:
        st.error(f"❌ Error loading data: {str(e)}")


def _json_safe_student(student):
    """Convert a session student record to JSON-safe data."""
    student_copy = student.copy()
    created_at = student_copy.get("created_at")
    if isinstance(created_at, datetime):
        student_copy["created_at"] = created_at.isoformat()
    elif created_at is None:
        student_copy["created_at"] = datetime.now().isoformat()

    if student_copy.get("photo"):
        student_copy["photo"] = convert_bytes_to_base64(student_copy["photo"])
    return student_copy


def normalize_session_state_data():
    """Normalize all canonical session_state collections in place."""
    st.session_state.students = DataMigration.migrate_students_old_to_new(
        st.session_state.get("students", [])
    )
    st.session_state.timetable = DataMigration.migrate_timetable_old_to_new(
        st.session_state.get("timetable", [])
    )
    st.session_state.period_attendance = DataMigration.migrate_period_attendance_old_to_new(
        st.session_state.get("period_attendance", []),
        students=st.session_state.students,
        timetable=st.session_state.timetable,
    )
    if "timetable_records" in st.session_state:
        del st.session_state["timetable_records"]


def save_data():
    """
    Save session state data to JSON file with base64-encoded images.
    
    MIGRATION:
    - Saves in new standardized format
    - Also maintains old format for backward compatibility
    - Photos encoded as base64 for JSON serialization
    """
    try:
        normalize_session_state_data()
        data_to_save = {
            "students": [_json_safe_student(student) for student in st.session_state.students],
            "period_attendance": st.session_state.period_attendance,
            "timetable": st.session_state.timetable,
        }

        # Write to JSON file
        with open(DATA_FILE, 'w') as f:
            json.dump(data_to_save, f, indent=2)
    except Exception as e:
        st.error(f"❌ Error saving data: {str(e)}")


# ============================================================================
# SCHEMA DETECTION HELPERS
# ============================================================================

def _is_new_schema_students(students: List[Dict]) -> bool:
    """Check if students list is in new schema format."""
    if not students or not isinstance(students[0], dict):
        return False
    
    first = students[0]
    # New schema requires created_at field
    return "created_at" in first and "roll_no" in first and "class" in first


def _is_new_schema_attendance(records: List[Dict]) -> bool:
    """Check if attendance records are in new flat schema format."""
    if not records or not isinstance(records[0], dict):
        return False
    
    first = records[0]
    # New schema has individual records per student
    # Old schema has nested attendance dict
    return "roll_no" in first and "status" in first and isinstance(first.get("status"), str)


def _is_new_schema_timetable(records: Optional[List[Dict]]) -> bool:
    """Check if timetable is in new schema format."""
    if not records or not isinstance(records, list):
        return False
    
    if not records or not isinstance(records[0], dict):
        return False
    
    first = records[0]
    # New schema has period and day fields
    return "period" in first and "day" in first and isinstance(records, list)


# ============================================================================
# B. SESSION STATE INITIALIZATION (MVP - Real Data Structures)
# ============================================================================

def initialize_session_state():
    """
    Initialize session state with standardized data structures for production.
    
    NEW SCHEMA (v2.2):
    - students: List[Dict] with standardized schema
    - period_attendance: List[Dict] with flattened records (new format)
    - timetable: List[Dict] with standardized periods
    - attendance: Deprecated (kept for backward compatibility)
    """
    
    # Load persisted data first (includes migration)
    load_data()
    
    # Page navigation state
    if 'page' not in st.session_state:
        st.session_state.page = "Dashboard"
    
    # ===== STUDENTS: Standardized Schema =====
    if 'students' not in st.session_state:
        st.session_state.students = []
        # Schema:
        # {
        #     "roll_no": str,
        #     "name": str,
        #     "branch": str,
        #     "class": str,
        #     "prn": str | None,
        #     "photo": bytes | None,
        #     "created_at": str (ISO format)
        # }
    
    # ===== ATTENDANCE: Deprecated (for backward compatibility) =====
    if 'attendance' not in st.session_state:
        st.session_state.attendance = []
    
    # ===== TIMETABLE: Standardized Flat Schema =====
    if 'timetable' not in st.session_state:
        st.session_state.timetable = []
    else:
        st.session_state.timetable = DataMigration.migrate_timetable_old_to_new(
            st.session_state.timetable
        )
    
    # ===== PERIOD-BASED ATTENDANCE: Standardized Flat Format =====
    if 'period_attendance' not in st.session_state:
        st.session_state.period_attendance = []
        # Schema:
        # {
        #     "date": "YYYY-MM-DD",
        #     "roll_no": str,
        #     "name": str,
        #     "subject": str,
        #     "period": str,
        #     "status": "Present | Absent | Late",
        #     "entry_time": str,
        #     "exit_time": str
        # }
    else:
        st.session_state.period_attendance = DataMigration.migrate_period_attendance_old_to_new(
            st.session_state.period_attendance,
            students=st.session_state.students,
            timetable=st.session_state.timetable,
        )
    
    # Selected period for attendance marking
    if 'selected_day' not in st.session_state:
        st.session_state.selected_day = "Monday"
    if 'selected_period' not in st.session_state:
        st.session_state.selected_period = None
    
    # Active students for display (optional tracking)
    if 'active_students' not in st.session_state:
        st.session_state.active_students = {}
    
    if "timetable_records" in st.session_state:
        del st.session_state["timetable_records"]


initialize_session_state()


# ============================================================================
# C. HELPER FUNCTIONS (MVP Logic)
# ============================================================================

def get_attendance_stats():
    """Calculate real attendance statistics from session state."""
    total_students = len(st.session_state.students)
    
    # Get today's attendance records
    today = datetime.now().strftime("%Y-%m-%d")
    today_attendance = [
        a for a in st.session_state.period_attendance
        if isinstance(a, dict) and a.get("date") == today
    ]
    
    present_count = sum(1 for a in today_attendance if a.get("status") == "Present")
    absent_count = sum(1 for a in today_attendance if a.get("status") == "Absent")
    
    attendance_rate = (present_count / total_students * 100) if total_students > 0 else 0
    
    return {
        "total": total_students,
        "present": present_count,
        "absent": absent_count,
        "late": sum(1 for a in today_attendance if a.get("status") == "Late"),
        "rate": attendance_rate
    }


def get_student_by_roll_no(roll_no):
    """Find student by roll number."""
    for student in st.session_state.students:
        if student.get("roll_no") == roll_no:
            return student
    return None


def get_student_by_prn(prn):
    """Find student by PRN (unique identifier)."""
    for student in st.session_state.students:
        if student.get("prn") == prn:
            return student
    return None


def check_overlapping_periods(day, new_start, new_end):
    """Check if new period overlaps with existing periods on the day."""
    periods = get_periods_for_day(day)
    for period in periods:
        existing_start = period.get("start_time")
        existing_end = period.get("end_time")
        
        # Simple string comparison for time (works for HH:MM format)
        if not (new_end <= existing_start or new_start >= existing_end):
            return True  # Overlap found
    return False  # No overlap


def is_break_period(day, start_time):
    """Check if a given time slot is a break/recess on the day."""
    periods = get_periods_for_day(day)
    for period in periods:
        if period.get("start_time") == start_time:
            period_type = get_period_type(period)
            return period_type in ["break", "recess"]
    return False


def add_period_attendance(day, period, roll_no, name, status):
    """
    Add or update period-based attendance record using new flat schema.
    
    NEW SCHEMA (v2.2):
    Instead of storing nested attendance dict per period, each record is flattened
    with one record per student per period.
    
    Args:
        day: Day of week
        period: Period object with type, subject, start_time, end_time
        roll_no: Student roll number
        name: Student name
        status: "Present", "Absent", or "Late"
        
    Returns:
        bool: Success status
    """
    today = datetime.now().strftime("%Y-%m-%d")
    
    # Extract period details
    subject = period.get("subject", "-")
    period_type = get_period_type(period)
    
    # Find period index to generate period ID
    day_periods = get_periods_for_day(day)
    period_id = normalize_period_id(period.get("period", "1"))
    for idx, p in enumerate(day_periods):
        if get_period_label(p) == get_period_label(period):
            period_id = get_period_number(idx)
            break
    
    # Create attendance record using new standardized schema
    attendance_record = AttendanceRecordSchema.create(
        date=today,
        roll_no=roll_no,
        name=name,
        subject=subject,
        period=period_id,
        status=status,
        day=day,
        entry_time=datetime.now().strftime("%H:%M") if status in ["Present", "Late"] else "",
        exit_time="",
        period_type=period_type
    )
    
    # Validate record
    is_valid, error_msg = ValidationHelpers.validate_attendance_record(attendance_record)
    if not is_valid:
        return False  # Validation failed
    
    # Check if record already exists and update it
    for record in st.session_state.period_attendance:
        if (record.get("date") == today and
            record.get("roll_no") == roll_no and
            normalize_period_id(record.get("period")) == period_id and
            record.get("subject") == subject):
            # Update existing record
            record.update(attendance_record)
            return True
    
    # Add new record
    st.session_state.period_attendance.append(attendance_record)
    return True


def add_attendance_record(roll_no, name, status):
    """Add attendance record for a student."""
    today = datetime.now().strftime("%Y-%m-%d")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Check if record already exists for today
    for record in st.session_state.attendance:
        if record.get("roll_no") == roll_no and record.get("date") == today:
            record["status"] = status
            record["timestamp"] = timestamp
            return True
    
    # Add new record
    st.session_state.attendance.append({
        "roll_no": roll_no,
        "name": name,
        "status": status,
        "date": today,
        "timestamp": timestamp
    })
    return True


def get_today_attendance():
    """Get all attendance records for today."""
    today = datetime.now().strftime("%Y-%m-%d")
    return [a for a in st.session_state.attendance if a.get("date") == today]


def calculate_attendance_percentage(student_roll):
    """
    Calculate attendance percentage for a student using new flat attendance schema.
    
    Works with the new standardized period_attendance format where each record
    is a separate attendance entry per student per period.
    
    Args:
        student_roll: Roll number of the student
        
    Returns:
        float: Attendance percentage (0-100), or 0 if no records
    """
    if not student_roll:
        return 0.0
    
    # Get all attendance records for this student
    attendance_records = []
    
    for record in st.session_state.period_attendance:
        # Check if this is the student and count relevant periods
        if record.get("roll_no") == student_roll:
            subject = str(record.get("subject", "")).lower().strip()
            status = record.get("status", "Absent")
            
            # Only count real class periods (ignore break/recess if old data had them)
            if subject not in ["break", "recess"]:
                attendance_records.append({
                    "subject": record.get("subject", "-"),
                    "status": status
                })
    
    if not attendance_records:
        return 0.0
    
    # Count present status
    present_count = sum(1 for r in attendance_records if r.get("status") == "Present")
    
    # Calculate percentage
    attendance_percentage = (present_count / len(attendance_records)) * 100
    return round(attendance_percentage, 2)


def get_subject_wise_attendance(student_roll):
    """
    Get subject-wise attendance breakdown for a student using new flat attendance schema.
    
    Groups attendance records by subject and calculates statistics.
    
    Args:
        student_roll: Roll number of the student
        
    Returns:
        dict: Subject-wise attendance summary with format:
            {
                "Subject1": { "total": int, "present": int, "percentage": float },
                "Subject2": { "total": int, "present": int, "percentage": float }
            }
            Returns empty dict if no records found or student_roll is None.
    """
    # Handle missing or invalid input
    if not student_roll:
        return {}
    
    # Dictionary to store subject-wise stats
    subject_stats = {}
    
    # Iterate through all attendance records for this student
    for record in st.session_state.period_attendance:
        # Skip if not the right student
        if record.get("roll_no") != student_roll:
            continue
        
        # Get subject name
        subject = record.get("subject")
        if not subject or subject == "-":
            continue
        if str(subject).lower().strip() in ["break", "recess"]:
            continue
        
        # Initialize subject stats if not present
        if subject not in subject_stats:
            subject_stats[subject] = {
                "total": 0,
                "present": 0
            }
        
        # Increment total classes count
        subject_stats[subject]["total"] += 1
        
        # Increment present count if status is "Present"
        status = record.get("status", "Absent")
        if status == "Present":
            subject_stats[subject]["present"] += 1
    
    # Calculate percentage for each subject
    result = {}
    for subject, stats in subject_stats.items():
        total = stats["total"]
        present = stats["present"]
        
        # Calculate percentage safely
        percentage = (present / total * 100) if total > 0 else 0.0
        
        result[subject] = {
            "total": total,
            "present": present,
            "percentage": round(percentage, 1)
        }
    
    return result


def get_student_attendance_summary():
    """
    Get attendance summary for all students using new flat attendance schema.
    
    Works with standardized period_attendance records where each record is
    a separate entry per student per period.
    
    Returns:
        list: List of dictionaries with format:
            {
                "roll_no": "",
                "name": "",
                "total_classes": 0,
                "present": 0,
                "attendance_percentage": 0
            }
    """
    summary = []
    
    # Iterate through all students
    for student in st.session_state.students:
        student_roll = student.get("roll_no")
        student_name = student.get("name")
        
        # Get all attendance records for this student from new flat format
        total_classes = 0
        present_count = 0
        
        for record in st.session_state.period_attendance:
            # Only count records for this student
            if record.get("roll_no") != student_roll:
                continue
            
            subject = str(record.get("subject", "")).lower().strip()
            if subject in ["break", "recess"]:
                continue
            
            total_classes += 1
            if record.get("status") == "Present":
                present_count += 1
        
        # Calculate percentage
        attendance_percentage = (
            (present_count / total_classes * 100) 
            if total_classes > 0 
            else 0
        )
        
        # Add to summary
        summary.append({
            "roll_no": student_roll,
            "name": student_name,
            "total_classes": total_classes,
            "present": present_count,
            "attendance_percentage": round(attendance_percentage, 2)
        })
    
    return summary


def export_student_report_to_excel(student_roll):
    """
    Generate and return an Excel report for a student with 3 sheets:
    - Summary: Student info and overall attendance
    - Subject-wise: Attendance breakdown by subject
    - Detailed Logs: Complete attendance history
    
    Args:
        student_roll: Roll number of the student
        
    Returns:
        bytes: Excel file as BytesIO object (in-memory), or None if student not found
        
    Features:
        - Handles missing data gracefully
        - Creates empty structured sheets if no data exists
        - Returns in-memory bytes for direct download
        - Does not save to disk
    """
    try:
        # Import pandas for Excel writing
        import pandas as pd
        from io import BytesIO
        
        # Get student info
        student = get_student_by_roll_no(student_roll)
        if not student:
            return None
        
        student_name = student.get("name", "Unknown")
        
        # Calculate overall attendance percentage
        overall_attendance = calculate_attendance_percentage(student_roll)
        
        # Get subject-wise attendance
        subject_wise_data = get_subject_wise_attendance(student_roll)
        
        # Create Excel file in memory
        output = BytesIO()
        
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            # ===== SHEET 1: SUMMARY =====
            summary_data = {
                "Name": [student_name],
                "Roll No": [student_roll],
                "Overall Attendance %": [overall_attendance]
            }
            summary_df = pd.DataFrame(summary_data)
            summary_df.to_excel(writer, sheet_name="Summary", index=False)
            
            # Format Summary sheet
            summary_sheet = writer.sheets["Summary"]
            for cell in summary_sheet[1]:  # Header row
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Auto-adjust column widths for summary
            for column in summary_sheet.columns:
                max_length = 20
                column_letter = column[0].column_letter
                summary_sheet.column_dimensions[column_letter].width = max_length
            
            # ===== SHEET 2: SUBJECT-WISE =====
            if subject_wise_data:
                # Convert subject-wise dict to DataFrame
                subject_rows = []
                for subject, stats in subject_wise_data.items():
                    subject_rows.append({
                        "Subject": subject,
                        "Total Classes": stats.get("total", 0),
                        "Present": stats.get("present", 0),
                        "Attendance %": stats.get("percentage", 0.0)
                    })
                subject_df = pd.DataFrame(subject_rows)
            else:
                # Empty structure if no data
                subject_df = pd.DataFrame({
                    "Subject": [],
                    "Total Classes": [],
                    "Present": [],
                    "Attendance %": []
                })
            
            subject_df.to_excel(writer, sheet_name="Subject-wise", index=False)
            
            # Format Subject-wise sheet
            subject_sheet = writer.sheets["Subject-wise"]
            for cell in subject_sheet[1]:  # Header row
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Auto-adjust column widths and format data
            for column in subject_sheet.columns:
                max_length = 20
                column_letter = column[0].column_letter
                subject_sheet.column_dimensions[column_letter].width = max_length
            
            # Format percentage column
            for row in subject_sheet.iter_rows(min_row=2, max_row=subject_sheet.max_row, 
                                               min_col=4, max_col=4):
                for cell in row:
                    if cell.value is not None:
                        cell.number_format = '0.0"%"'
            
            # ===== SHEET 3: DETAILED LOGS =====
            # Extract detailed attendance logs for this student
            detailed_logs = []
            for record in st.session_state.period_attendance:
                if record.get("roll_no") != student_roll:
                    continue
                
                detailed_logs.append({
                    "Date": record.get("date", "-"),
                    "Day": get_record_day(record),
                    "Period": record.get("period", "-"),
                    "Subject": record.get("subject", "-"),
                    "Status": record.get("status", "-"),
                })
            
            if detailed_logs:
                detailed_df = pd.DataFrame(detailed_logs)
            else:
                # Empty structure if no data
                detailed_df = pd.DataFrame({
                    "Date": [],
                    "Day": [],
                    "Period": [],
                    "Subject": [],
                    "Status": []
                })
            
            detailed_df.to_excel(writer, sheet_name="Detailed Logs", index=False)
            
            # Format Detailed Logs sheet
            logs_sheet = writer.sheets["Detailed Logs"]
            for cell in logs_sheet[1]:  # Header row
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Auto-adjust column widths
            for column in logs_sheet.columns:
                max_length = 18
                column_letter = column[0].column_letter
                logs_sheet.column_dimensions[column_letter].width = max_length
            
            # Center align Status column
            for row in logs_sheet.iter_rows(min_row=2, max_row=logs_sheet.max_row, 
                                            min_col=5, max_col=5):
                for cell in row:
                    cell.alignment = Alignment(horizontal="center")
        
        # Return bytes
        output.seek(0)
        return output.getvalue()
        
    except Exception as e:
        st.error(f"❌ Error generating Excel report: {str(e)}")
        return None


# ============================================================================
# C.5 MONTHLY ATTENDANCE REPORT (ERP-Level Analytics)
# ============================================================================

def get_monthly_attendance_report():
    """
    Generate comprehensive monthly attendance report using new flat attendance schema.
    
    Optimized for Excel export and ERP-level analytics dashboard.
    Performance: Single-pass aggregation with pre-indexed subject stats.
    Suitable for large datasets (1000+ students, 10000+ records).
    
    Returns:
        dict: {
            "rows": List[dict] - Student attendance data ready for DataFrame/Excel,
            "subject_columns": List[str] - Dynamic subject column names for UI
        }
        
    Features:
        - Extracts subjects dynamically (no hardcoding)
        - Skips break/recess periods
        - Missing subject data treated as 0%
        - ALL students included (even without attendance data)
        - Sorted by roll_no for stable output
        - Strict validation for dict/list safety
    """
    
    try:
        # ===== EXTRACT ALL UNIQUE SUBJECTS =====
        subjects_set = set()
        
        for record in st.session_state.period_attendance:
            # Validate record structure
            if not isinstance(record, dict):
                continue
            
            # Add subject if present and valid
            subject = record.get("subject")
            if subject and subject != "-":
                if str(subject).lower().strip() not in ["break", "recess"]:
                    subjects_set.add(subject)
        
        # Sort subjects for consistent column ordering
        subject_columns = sorted(list(subjects_set))
        
        # ===== PRE-AGGREGATE ATTENDANCE DATA BY STUDENT AND SUBJECT =====
        # New structure: {roll_no: {subject: {"total": int, "present": int}}}
        student_subject_stats = {}
        
        for record in st.session_state.period_attendance:
            # Validate record structure
            if not isinstance(record, dict):
                continue
            
            subject = record.get("subject")
            if not subject or subject == "-":
                continue
            if str(subject).lower().strip() in ["break", "recess"]:
                continue
            
            roll_no = record.get("roll_no")
            status = record.get("status", "Absent")
            
            # Initialize student if not exists
            if roll_no not in student_subject_stats:
                student_subject_stats[roll_no] = {}
            
            # Initialize subject if not exists
            if subject not in student_subject_stats[roll_no]:
                student_subject_stats[roll_no][subject] = {"total": 0, "present": 0}
            
            # Increment counters (only count Present status)
            student_subject_stats[roll_no][subject]["total"] += 1
            if status == "Present":
                student_subject_stats[roll_no][subject]["present"] += 1
        
        # ===== BUILD REPORT ROWS FOR ALL STUDENTS =====
        rows = []
        
        for student in st.session_state.students:
            roll_no = student.get("roll_no")
            name = student.get("name", "-")
            branch = student.get("branch", "-")
            class_name = student.get("class", "-")
            
            # Get subject-wise attendance for this student
            student_subjects = student_subject_stats.get(roll_no, {})
            
            # Build row with static columns
            row = {
                "id": None,  # Will be set after sorting
                "roll_no": roll_no,
                "name": name,
                "branch": branch,
                "class": class_name
            }
            
            # Add subject-wise attendance columns dynamically
            total_attendance_list = []
            for subject in subject_columns:
                subject_col_name = f"{subject} (Attendance %)"
                
                # Get subject stats or default to 0% if missing
                subject_stats = student_subjects.get(subject, {"total": 0, "present": 0})
                total = subject_stats.get("total", 0)
                present = subject_stats.get("present", 0)
                
                # Calculate percentage safely
                if total > 0:
                    percentage = round((present / total) * 100, 1)
                else:
                    percentage = 0.0
                
                row[subject_col_name] = f"{percentage}%"
                total_attendance_list.append(percentage)
            
            # Calculate overall monthly attendance percentage
            if total_attendance_list:
                month_attendance_percentage = round(
                    sum(total_attendance_list) / len(total_attendance_list),
                    1
                )
            else:
                month_attendance_percentage = 0.0
            
            row["month_attendance_percentage"] = f"{month_attendance_percentage}%"
            
            # Determine status based on numeric value
            if month_attendance_percentage >= 75:
                row["status"] = "OK"
            else:
                row["status"] = "Defaulter"
            
            rows.append(row)
        
        # ===== SORT BY ROLL_NO AND RE-INDEX =====
        rows.sort(key=lambda x: str(x.get("roll_no", "")))
        
        # Re-index IDs after sorting
        for idx, row in enumerate(rows, 1):
            row["id"] = idx
        
        # ===== BUILD FORMATTED SUBJECT COLUMNS LIST =====
        formatted_subject_columns = [
            f"{subject} (Attendance %)" 
            for subject in subject_columns
        ]
        
        return {
            "rows": rows,
            "subject_columns": formatted_subject_columns
        }
        
    except Exception as e:
        st.error(f"❌ Error generating monthly attendance report: {str(e)}")
        return {
            "rows": [],
            "subject_columns": []
        }


# ============================================================================
# C.6 MONTHLY STUDENT MATRIX REPORT (Dashboard Ready)
# ============================================================================

def get_monthly_student_matrix_report(month=None):
    """
    Generate monthly student matrix report with dynamic subject columns.
    Optimized for Streamlit dashboard display as interactive matrix.
    
    Args:
        month: Optional month filter (YYYY-MM format). If None, uses current month.
        
    Returns:
        dict: {
            "data": DataFrame with student x subject matrix,
            "summary": Overall statistics,
            "subject_list": List of subjects,
            "defaulters": List of defaulter students
        }
        
    Matrix Structure:
        - Rows: Students (sorted by roll_no)
        - Columns: ID, Roll No, Name, Branch, Class, [Subject]..., Avg %, Status
        - Cell values: Attendance % or status
        
    Features:
        - Auto-extracts subjects dynamically
        - Color-coded status indicators
        - Summary statistics (total students, defaulters, avg attendance)
        - Ready for Excel export and dashboard display
    """
    
    try:
        # Get base report data
        report_data = get_monthly_attendance_report()
        rows = report_data.get("rows", [])
        subject_columns = report_data.get("subject_columns", [])
        
        if not rows:
            return {
                "data": pd.DataFrame(),
                "summary": {
                    "total_students": 0,
                    "defaulters_count": 0,
                    "average_attendance": 0.0
                },
                "subject_list": [],
                "defaulters": []
            }
        
        # Convert to DataFrame for easier manipulation
        df = pd.DataFrame(rows)
        
        # Calculate summary statistics
        total_students = len(df)
        defaulters = df[df["status"] == "Defaulter"]
        defaulters_count = len(defaulters)
        
        # Extract numeric average attendance percentage (remove % sign)
        df["numeric_attendance"] = df["month_attendance_percentage"].str.rstrip('%').astype(float)
        average_attendance = df["numeric_attendance"].mean()
        
        summary = {
            "total_students": total_students,
            "defaulters_count": defaulters_count,
            "average_attendance": round(average_attendance, 1),
            "ok_count": total_students - defaulters_count
        }
        
        # Build defaulters list with detail
        defaulters_list = []
        for _, row in defaulters.iterrows():
            defaulters_list.append({
                "roll_no": row["roll_no"],
                "name": row["name"],
                "attendance_percentage": row["month_attendance_percentage"],
                "branch": row["branch"],
                "class": row["class"]
            })
        
        return {
            "data": df,
            "summary": summary,
            "subject_list": subject_columns,
            "defaulters": defaulters_list
        }
        
    except Exception as e:
        st.error(f"❌ Error generating matrix report: {str(e)}")
        return {
            "data": pd.DataFrame(),
            "summary": {
                "total_students": 0,
                "defaulters_count": 0,
                "average_attendance": 0.0
            },
            "subject_list": [],
            "defaulters": []
        }


# ============================================================================
# D. DASHBOARD PAGE
# ============================================================================

def show_dashboard():
    """Display the main dashboard with college attendance metrics."""
    
    st.markdown("""
        <div class="dashboard-header">
            <h1>📊 Attendance Dashboard</h1>
            <p>College Attendance Management System</p>
        </div>
    """, unsafe_allow_html=True)
    
    # Get current stats
    stats = get_attendance_stats()
    
    # Display date/time and system info
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("📅 Today's Date", datetime.now().strftime("%B %d, %Y"))
    with col2:
        today_name = datetime.now().strftime("%A")
        st.metric("📋 Day", today_name)
    with col3:
        today_periods = get_periods_for_day(today_name)
        lecture_count = sum(1 for p in today_periods if get_period_type(p) == "lecture")
        st.metric("🎓 Lectures Today", lecture_count)
    with col4:
        st.metric("🕐 Current Time", datetime.now().strftime("%H:%M:%S"))
    
    st.markdown("---")
    
    # ===== SELECTED PERIOD SECTION =====
    st.subheader("📌 Selected Period for Attendance")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        selected_day = st.selectbox(
            "Select Day",
            get_timetable_days(),
            key="dashboard_day"
        )
        st.session_state.selected_day = selected_day
    
    with col2:
        day_periods = get_periods_for_day(selected_day)
        period_options = [get_period_label(p) for p in day_periods]
        
        if period_options:
            selected_period_label = st.selectbox(
                "Select Period",
                period_options,
                key="dashboard_period"
            )
            # Find the period object
            for p in day_periods:
                if get_period_label(p) == selected_period_label:
                    st.session_state.selected_period = p
                    break
        else:
            st.info("No periods for selected day")
    
    with col3:
        if st.session_state.selected_period:
            period_type = get_period_type(st.session_state.selected_period).upper()
            st.metric("Period Type", period_type)
        else:
            st.info("No period selected")
    
    st.markdown("---")
    
    # ===== PERIOD-WISE ATTENDANCE SUMMARY =====
    st.subheader("📊 Period-wise Attendance Summary")
    
    col1, col2, col3, col4 = st.columns(4)
    
    # Total Students Card
    with col1:
        st.markdown(f"""
            <div class="metric-card">
                <div class="metric-label">Total Students</div>
                <div class="metric-value">{stats['total']}</div>
            </div>
        """, unsafe_allow_html=True)
    
    # Present Today Card
    with col2:
        st.markdown(f"""
            <div class="metric-card" style="background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);">
                <div class="metric-label">Present Today</div>
                <div class="metric-value">{stats['present']}</div>
            </div>
        """, unsafe_allow_html=True)
    
    # Absent Today Card
    with col3:
        st.markdown(f"""
            <div class="metric-card" style="background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);">
                <div class="metric-label">Absent Today</div>
                <div class="metric-value">{stats['absent']}</div>
            </div>
        """, unsafe_allow_html=True)
    
    # Attendance Rate Card
    with col4:
        st.markdown(f"""
            <div class="metric-card" style="background: linear-gradient(135deg, #43e97b 0%, #38f9d7 100%);">
                <div class="metric-label">Attendance Rate</div>
                <div class="metric-value">{stats['rate']:.1f}%</div>
            </div>
        """, unsafe_allow_html=True)
    
    st.markdown("---")
    
    # Quick Stats and Session Info
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("📌 Quick Stats")
        st.info(f"✅ Present: {stats['present']}/{stats['total']}")
        st.warning(f"❌ Absent: {stats['absent']}/{stats['total']}")
        st.metric("⏱️ Late", stats['late'])
    
    with col2:
        st.subheader("📊 Summary")
        if stats['total'] == 0:
            st.warning("No students added yet. Go to 'Add Student' to get started!")
        else:
            if stats['present'] > stats['absent']:
                st.success(f"Good attendance rate: {stats['rate']:.1f}%")
            elif stats['rate'] >= 75:
                st.info(f"Attendance rate is acceptable: {stats['rate']:.1f}%")
            else:
                st.error(f"Low attendance rate: {stats['rate']:.1f}%")
    
    st.markdown("---")
    
    # ===== PERIOD-WISE ATTENDANCE SECTION =====
    if st.session_state.period_attendance:
        st.subheader("📈 Period-wise Attendance Breakdown")
        
        # Group attendance by period
        period_summary = {}
        today = datetime.now().strftime("%Y-%m-%d")
        
        for record in st.session_state.period_attendance:
            if record.get("date") == today:
                period_key = f"{get_record_day(record)} - {record.get('period')}"
                if period_key not in period_summary:
                    period_summary[period_key] = {"Present": 0, "Absent": 0, "Late": 0}
                
                status = record.get("status", "Absent")
                period_summary[period_key][status] = period_summary[period_key].get(status, 0) + 1
        
        if period_summary:
            cols = st.columns(min(3, len(period_summary)))
            for idx, (period, counts) in enumerate(sorted(period_summary.items())):
                with cols[idx % len(cols)]:
                    total_marked = sum(counts.values())
                    st.metric(f"📌 {period.split(' - ')[1][:20]}", 
                             f"{counts['Present']}/{total_marked}")
                    st.caption(f"✅ {counts['Present']} | ❌ {counts['Absent']} | ⏱️ {counts['Late']}")
        else:
            st.info("No period-wise attendance marked yet. Go to 'Live Attendance' to mark attendance by period.")



# ============================================================================
# E. ADD STUDENT PAGE
# ============================================================================

def show_add_student():
    """Add Student page - Collect student details and add to session state."""
    st.title("➕ Add Student")
    
    st.write("Add new students to the college system. Each student must have unique roll number and PRN.")
    st.markdown("---")
    
    # ===== STUDENT DETAILS SECTION =====
    st.subheader("👤 Student Details")
    col1, col2 = st.columns(2)
    
    with col1:
        student_name = st.text_input(
            "Student Name",
            placeholder="Enter full name",
            key="add_student_name"
        )
    
    with col2:
        roll_number = st.text_input(
            "Roll Number",
            placeholder="e.g., 101",
            key="add_student_roll"
        )
    
    col3, col4 = st.columns(2)
    
    with col3:
        prn = st.text_input(
            "PRN (Permanent Registration Number)",
            placeholder="e.g., 2024001",
            key="add_student_prn"
        )
    
    with col4:
        st.text("")  # Spacer
        st.text("")
    
    # ===== ACADEMIC DETAILS SECTION =====
    st.subheader("📚 Academic Details")
    col5, col6 = st.columns(2)
    
    with col5:
        branch = st.selectbox(
            "Branch",
            ["Computer Science", "Electronics", "Mechanical", "Civil", "Electrical", "Other"],
            key="add_student_branch"
        )
    
    with col6:
        class_name = st.text_input(
            "Class/Semester",
            placeholder="e.g., FE (First Year), SE, TE, BE",
            key="add_student_class"
        )
    
    # ===== PHOTO UPLOAD SECTION =====
    st.subheader("📷 Photo Upload")
    uploaded_file = st.file_uploader(
        "Upload Student Photo (Optional)",
        type=["jpg", "jpeg", "png"],
        key="add_student_photo"
    )
    
    photo_bytes = None
    if uploaded_file is not None:
        photo_bytes = uploaded_file.read()
        if isinstance(photo_bytes, bytes):
            st.image(photo_bytes, width=150, caption="Uploaded Photo")
        else:
            st.warning("⚠️ Old image format not supported. Please re-upload.")
    
    # Validation and Add button
    st.markdown("---")
    if st.button("➕ Add Student", key="btn_add_student"):
        # Validation
        if not student_name or not roll_number or not prn or not branch or not class_name:
            st.error("❌ Please fill in all required fields (Name, Roll, PRN, Branch, Class)")
        elif get_student_by_roll_no(roll_number):
            st.error(f"❌ Roll number '{roll_number}' already exists!")
        elif get_student_by_prn(prn):
            st.error(f"❌ PRN '{prn}' already exists!")
        else:
            # Create student using new standardized schema
            new_student = StudentSchema.create(
                roll_no=roll_number,
                name=student_name,
                branch=branch,
                class_name=class_name,
                prn=prn,
                photo=photo_bytes,
                created_at=datetime.now()
            )
            
            # Validate using new validation helper
            is_valid, error_msg = ValidationHelpers.validate_student(new_student)
            if not is_valid:
                st.error(f"❌ Validation failed: {error_msg}")
            else:
                st.session_state.students.append(new_student)
                save_data()  # Persist changes
                st.success(f"✅ Student '{student_name}' (Roll: {roll_number}, PRN: {prn}) added successfully!")

    
    st.markdown("---")
    st.subheader(f"📋 All Students ({len(st.session_state.students)})")
    
    if len(st.session_state.students) == 0:
        st.info("No students added yet. Add a student using the form above.")
    else:
        # Display students in a table-like format
        for i, student in enumerate(st.session_state.students, 1):
            col1, col2, col3 = st.columns([2, 3, 1])
            
            with col1:
                st.write(f"**{student['name']}**")
                st.caption(f"Roll: {student['roll_no']} | PRN: {student.get('prn', '-')}")
            
            with col2:
                st.write(f"**{student['branch']}** | {student['class']}")
            
            with col3:
                if student.get('photo'):
                    st.caption("📷 Photo")




# ============================================================================
# E.5 STUDENT DIRECTORY PAGE (NEW)
# ============================================================================

def show_student_directory():
    """Display all students in a hybrid table + detail panel layout."""
    st.title("📖 Student Directory")
    
    st.write("View and manage all students in the system with their complete information and attendance analytics.")
    st.markdown("---")
    
    # ===== ADD STUDENT BUTTON =====
    col1, col2 = st.columns([0.15, 0.85])
    with col1:
        if st.button("➕ Add Student", use_container_width=True):
            st.session_state.page = "Add Student"
            st.rerun()
    
    st.markdown("---")
    
    # ===== EMPTY STATE =====
    if len(st.session_state.students) == 0:
        st.info("📌 No students in the system yet. Click the 'Add Student' button above to get started.")
        return
    
    # ===== STATS SECTION =====
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("👥 Total Students", len(st.session_state.students))
    with col2:
        unique_branches = len(set(s.get('branch', 'Unknown') for s in st.session_state.students))
        st.metric("🏢 Branches", unique_branches)
    with col3:
        students_with_photo = sum(1 for s in st.session_state.students if s.get('photo'))
        st.metric("📷 With Photos", students_with_photo)
    
    st.markdown("---")
    
    # ===== PRIMARY TABLE VIEW =====
    st.subheader("📊 Student Directory Table")
    st.write("Click on a row number below to view detailed information:")
    
    # Create table data with all required columns
    table_data = []
    for idx, student in enumerate(st.session_state.students):
        attendance_pct = calculate_attendance_percentage(student.get('roll_no'))
        table_data.append({
            "Index": idx,
            "Roll No": student.get('roll_no'),
            "Name": student.get('name'),
            "PRN": student.get('prn'),
            "Branch": student.get('branch'),
            "Class": student.get('class'),
            "Photo": "✅" if student.get('photo') else "❌",
            "Attendance %": f"{attendance_pct}%"
        })
    
    # Display as professional dataframe
    st.dataframe(
        table_data,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Index": st.column_config.NumberColumn("ID", width="small"),
            "Roll No": st.column_config.TextColumn("Roll No", width="small"),
            "Name": st.column_config.TextColumn("Name", width="medium"),
            "PRN": st.column_config.TextColumn("PRN", width="medium"),
            "Branch": st.column_config.TextColumn("Branch", width="medium"),
            "Class": st.column_config.TextColumn("Class", width="small"),
            "Photo": st.column_config.TextColumn("Photo", width="small"),
            "Attendance %": st.column_config.TextColumn("Attendance %", width="small")
        }
    )
    
    st.markdown("---")
    
    # ===== ROW SELECTION & DETAIL PANEL =====
    st.subheader("🔍 Student Details & Management")
    
    col1, col2 = st.columns([0.3, 0.7])
    
    with col1:
        selected_index = st.number_input(
            "Select Student (by ID):",
            min_value=0,
            max_value=len(st.session_state.students) - 1,
            value=0,
            step=1,
            key="dir_student_index"
        )
    
    # Get selected student
    selected_student = st.session_state.students[int(selected_index)]
    attendance_pct = calculate_attendance_percentage(selected_student.get('roll_no'))
    
    # Display detail panel
    detail_col1, detail_col2, detail_col3 = st.columns([0.35, 0.35, 0.3])
    
    with detail_col1:
        st.write("### � Student Photo")
        if selected_student.get('photo'):
            if isinstance(selected_student.get('photo'), bytes):
                st.image(selected_student.get('photo'), width=200, caption=f"{selected_student['name']}'s Photo")
            else:
                st.warning("⚠️ Old image format not supported. Please re-upload.")
        else:
            st.info("📌 No photo uploaded")
    
    with detail_col2:
        st.write("### 📋 Student Information")
        st.write(f"**Name:** {selected_student['name']}")
        st.write(f"**Roll No:** {selected_student['roll_no']}")
        st.write(f"**PRN:** {selected_student.get('prn', '-')}")
        st.write(f"**Branch:** {selected_student['branch']}")
        st.write(f"**Class:** {selected_student['class']}")
    
    with detail_col3:
        st.write("### 📊 Attendance")
        st.metric("Attendance %", f"{attendance_pct}%")
        
        # Get total and present counts
        summary = get_student_attendance_summary()
        for record in summary:
            if record['roll_no'] == selected_student['roll_no']:
                st.write(f"**Total:** {record['total_classes']}")
                st.write(f"**Present:** {record['present']}")
                st.write(f"**Absent:** {record['total_classes'] - record['present']}")
                break
    
    st.markdown("---")
    
    # ===== ACTION BUTTONS =====
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("🔄 View Full Attendance", use_container_width=True):
            st.info(f"📌 Attendance records for {selected_student['name']} (Roll: {selected_student['roll_no']})")
            # Display period-based attendance for this student
            student_attendance = []
            for record in st.session_state.period_attendance:
                if record.get("roll_no") == selected_student["roll_no"]:
                    student_attendance.append({
                        "date": record.get("date"),
                        "day": get_record_day(record),
                        "period": record.get("period"),
                        "subject": record.get("subject"),
                        "type": get_period_type(record),
                        "status": record.get("status"),
                    })
            
            if student_attendance:
                for record in student_attendance:
                    st.write(f"**{record['date']}** | {record['day']} | {record['period']} ({record['subject']}) | {record['type'].upper()} | Status: **{record['status']}**")
            else:
                st.write("No attendance records found.")
    
    with col2:
        st.write("")  # Spacer
    
    with col3:
        if st.button("🗑️ Remove Student", use_container_width=True, key="dir_remove_btn"):
            # Remove student from list
            removed_student = st.session_state.students.pop(int(selected_index))
            removed_name = removed_student["name"]
            removed_roll = removed_student["roll_no"]
            st.session_state.period_attendance = [
                record for record in st.session_state.period_attendance
                if record.get("roll_no") != removed_roll
            ]
            save_data()  # Persist changes
            st.success(f"✅ Student '{removed_name}' removed successfully!")
            st.rerun()



# ============================================================================
# F. REMOVE STUDENT PAGE



# ============================================================================
# F. REMOVE STUDENT PAGE
# ============================================================================

def show_remove_student():
    """Remove Student page - Remove students with college details."""
    st.title("➖ Remove Student")
    
    st.write("Remove students from the system. All related attendance records will also be removed.")
    st.markdown("---")
    
    if len(st.session_state.students) == 0:
        st.info("No students to remove. Add students first using the 'Add Student' page.")
        return
    
    # Display current students
    st.subheader(f"Current Students ({len(st.session_state.students)})")
    
    # Create roll number options
    roll_numbers = [s["roll_no"] for s in st.session_state.students]
    
    selected_roll = st.selectbox(
        "Select student to remove:",
        roll_numbers,
        format_func=lambda x: f"{x} - {get_student_by_roll_no(x)['name']}"
    )
    
    # Show selected student details
    if selected_roll:
        student = get_student_by_roll_no(selected_roll)
        st.info(f"""
        **Student to Remove:**
        - Name: {student['name']}
        - Roll: {student['roll_no']}
        - PRN: {student.get('prn', '-')}
        - Branch: {student['branch']}
        - Class: {student['class']}
        """)
    
    if st.button("🗑️ Remove Selected Student"):
        # Find and remove student
        for i, student in enumerate(st.session_state.students):
            if student["roll_no"] == selected_roll:
                removed_student = st.session_state.students.pop(i)
                st.session_state.attendance = [
                    a for a in st.session_state.attendance 
                    if a.get("roll_no") != selected_roll
                ]
                st.session_state.period_attendance = [
                    a for a in st.session_state.period_attendance
                    if a.get("roll_no") != selected_roll
                ]
                save_data()  # Persist changes
                st.success(f"✅ Student '{removed_student['name']}' (PRN: {removed_student.get('prn', '-')}) removed successfully!")
                st.info("✓ All related attendance records also removed.")
                break
    
    st.markdown("---")
    st.subheader("📋 Remaining Students")
    if st.session_state.students:
        for i, student in enumerate(st.session_state.students, 1):
            st.write(f"{i}. **{student['name']}** (Roll: {student['roll_no']}, PRN: {student.get('prn', '-')}) - {student['branch']}")


# ============================================================================
# G. TIMETABLE PAGE
# ============================================================================

def show_timetable():
    """Timetable page - Display and manage class schedule with period types."""
    st.title("📅 Timetable Management")
    
    st.write("Manage your college class schedule. Add lectures, breaks, and recess periods.")
    st.markdown("---")
    
    # ===== RESET OPTIONS =====
    st.subheader("🔄 Reset Timetable Options")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("🗑️ Reset Day Timetable", key="btn_reset_day"):
            st.warning("⚠️ Select the day to reset in the form below, then click this button again.")
    
    with col2:
        if st.button("🗑️ Reset Full Timetable", key="btn_reset_all"):
            if st.session_state.get("confirm_reset_all"):
                st.session_state.timetable = []
                save_data()  # Persist changes
                st.success("✅ Full timetable reset successfully!")
                st.session_state.confirm_reset_all = False
                st.rerun()
            else:
                st.error("⚠️ Click the 'Confirm Reset' button below to reset the full timetable.")
    
    col1, col2 = st.columns(2)
    with col1:
        reset_day = st.selectbox("Day to Reset", get_timetable_days(), key="reset_day_select")
        if st.button("✅ Reset Selected Day", key="btn_confirm_reset_day"):
            set_periods_for_day(reset_day, [])
            save_data()  # Persist changes
            st.success(f"✅ {reset_day} timetable reset successfully!")
            st.rerun()
    
    with col2:
        st.session_state.confirm_reset_all = st.checkbox("I confirm to reset the entire timetable", key="confirm_reset_check")
    
    st.markdown("---")
    
    # ===== ADD PERIOD SECTION =====
    st.subheader("➕ Add New Period")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        day = st.selectbox("Day", get_timetable_days(), key="tt_day")
    
    with col2:
        period_type = st.selectbox(
            "Period Type",
            ["Lecture", "Break", "Recess", "Lab", "Practical"],
            key="tt_type"
        )
    
    with col3:
        subject = st.text_input(
            "Subject",
            placeholder="e.g., Mathematics",
            key="tt_subject"
        )
    
    col4, col5, col6 = st.columns(3)
    
    with col4:
        start_time = st.text_input("Start Time", placeholder="09:00", key="tt_start")
    
    with col5:
        end_time = st.text_input("End Time", placeholder="10:00", key="tt_end")
    
    with col6:
        st.text("")  # Spacer
    
    # Add Period Button
    if st.button("➕ Add Period", key="btn_add_period"):
        if not start_time or not end_time:
            st.error("❌ Please fill in start and end times")
        elif period_type in ["Lecture", "Lab", "Practical"] and not subject:
            st.error("❌ Subject is required for lecture, lab, and practical periods")
        elif check_overlapping_periods(day, start_time, end_time):
            st.error(f"❌ Period overlaps with existing period on {day}")
        else:
            add_timetable_period(day, period_type, subject, start_time, end_time)
            save_data()  # Persist changes
            st.success(f"✅ {period_type} period added for {day} ({start_time}-{end_time})!")
            st.rerun()
    
    st.markdown("---")
    
    # ===== WEEKLY SCHEDULE SECTION =====
    st.subheader("📊 Weekly Schedule")
    
    # Display timetable by day
    timetable_by_day = get_timetable_by_day()
    for day, periods in timetable_by_day.items():
        with st.expander(f"**{day}** ({len(periods)} periods)", expanded=False):
            if len(periods) == 0:
                st.info("No periods added yet")
            else:
                for idx, period in enumerate(periods):
                    col1, col2, col3 = st.columns([3, 1, 1])
                    
                    with col1:
                        period_type_display = get_period_type(period).capitalize()
                        subject = period.get("subject", "-")
                        start = period.get("start_time", "-")
                        end = period.get("end_time", "-")
                        
                        st.write(f"**{period_type_display}**: {subject} ({start} - {end})")
                    
                    with col2:
                        st.caption(f"#{idx + 1}")
                    
                    with col3:
                        if st.button("🗑️ Remove", key=f"btn_remove_period_{day}_{idx}"):
                            remove_timetable_period(day, idx)
                            save_data()  # Persist changes
                            st.success(f"✅ Period removed from {day}")
                            st.rerun()
    
    st.markdown("---")
    
    # ===== PERIOD TYPE LEGEND =====
    st.subheader("📌 Period Type Legend")
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        st.success("**Lecture**: Regular class (attendance required)")
    
    with col2:
        st.warning("**Break**: Short break (no attendance)")
    
    with col3:
        st.warning("**Recess**: Long recess (no attendance)")
    
    with col4:
        st.info("**Lab**: Practical lab session (attendance required)")
    
    with col5:
        st.info("**Practical**: Practical session (attendance required)")


# ============================================================================
# H. LIVE ATTENDANCE PAGE
# ============================================================================

def show_live_attendance():
    """Live Attendance page - Mark attendance linked to specific periods."""
    st.title("🎥 Live Attendance Management (Period-Based)")
    
    st.write("Mark attendance for students linked to specific lecture/lab/practical periods.")
    st.markdown("---")
    
    if len(st.session_state.students) == 0:
        st.warning("⚠️ No students in the system. Add students first!")
        return
    
    # ===== SELECT PERIOD SECTION =====
    st.subheader("📅 Select Period for Attendance")
    
    col1, col2 = st.columns(2)
    
    with col1:
        selected_day = st.selectbox(
            "Select Day",
            get_timetable_days(),
            index=0,
            key="att_day"
        )
    
    with col2:
        day_periods = get_periods_for_day(selected_day)
        # Filter out break and recess periods
        markable_periods = [p for p in day_periods if get_period_type(p) not in ["break", "recess"]]
        period_labels = [get_period_label(p) for p in markable_periods]
        
        if period_labels:
            selected_period_label = st.selectbox(
                "Select Period (Lectures/Labs/Practicals Only)",
                period_labels,
                key="att_period"
            )
            # Find the period object
            selected_period = None
            for p in markable_periods:
                if get_period_label(p) == selected_period_label:
                    selected_period = p
                    break
        else:
            st.error("❌ No lecture/lab/practical periods available for selected day!")
            selected_period = None
    
    if not selected_period:
        st.info("⏳ Please select a period with lectures, labs, or practicals to mark attendance.")
        return
    
    # Display selected period details
    st.info(f"📌 Selected: {selected_period_label}")
    
    st.markdown("---")
    
    # ===== MARK ATTENDANCE SECTION =====
    st.subheader("✅ Mark Attendance")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        selected_roll = st.selectbox(
            "Select Student",
            [s["roll_no"] for s in st.session_state.students],
            format_func=lambda x: f"{x} - {get_student_by_roll_no(x)['name']}",
            key="att_student"
        )
    
    with col2:
        status = st.selectbox("Status", ["Present", "Absent", "Late"], key="att_status")
    
    with col3:
        if st.button("✅ Mark Attendance", key="btn_mark_att"):
            student = get_student_by_roll_no(selected_roll)
            add_period_attendance(selected_day, selected_period, selected_roll, student["name"], status)
            save_data()  # Persist changes
            st.success(f"✅ Attendance marked: {student['name']} ({student['roll_no']}) - {status}")
            st.rerun()
    
    st.markdown("---")
    
    # ===== PERIOD ATTENDANCE STATISTICS =====
    st.subheader(f"📊 {selected_period_label} - Attendance Summary")
    
    today = datetime.now().strftime("%Y-%m-%d")
    period_index = 0
    day_periods = get_periods_for_day(selected_day)
    for idx, p in enumerate(day_periods):
        if get_period_label(p) == selected_period_label:
            period_index = idx
            break
    period_id = get_period_number(period_index)
    
    # Get attendance data from the new flat format
    today_attendance = [
        r for r in st.session_state.period_attendance
        if (
            r.get("date") == today
            and normalize_period_id(r.get("period")) == period_id
            and r.get("subject") == selected_period.get("subject")
        )
    ]
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Total Students", len(st.session_state.students))
    with col2:
        present_count = sum(1 for r in today_attendance if r.get("status") == "Present")
        st.metric("✅ Present", present_count)
    with col3:
        absent_count = sum(1 for r in today_attendance if r.get("status") == "Absent")
        st.metric("❌ Absent", absent_count)
    with col4:
        late_count = sum(1 for r in today_attendance if r.get("status") == "Late")
        st.metric("⏱️ Late", late_count)
    
    st.markdown("---")
    
    # ===== DETAILED ATTENDANCE LIST =====
    st.subheader("📋 Attendance Details for This Period")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.write("**✅ Present:**")
        present_list = [r for r in today_attendance if r.get("status") == "Present"]
        if present_list:
            for record in present_list:
                st.write(f"✅ {record.get('name')} ({record.get('roll_no')})")
        else:
            st.info("No present records yet")
    
    with col2:
        st.write("**❌ Absent / ⏱️ Late:**")
        absent_list = [r for r in today_attendance if r.get("status") in ["Absent", "Late"]]
        if absent_list:
            for record in absent_list:
                status_emoji = "❌" if record.get("status") == "Absent" else "⏱️"
                st.write(f"{status_emoji} {record.get('name')} ({record.get('roll_no')}) - {record.get('status')}")
        else:
            st.info("No absent/late records yet")
    
    st.markdown("---")
    
    # ===== UNMARKED STUDENTS =====
    st.subheader("⏳ Students Not Yet Marked for This Period")
    
    marked_rolls = set(r.get("roll_no") for r in today_attendance)
    unmarked_students = [s for s in st.session_state.students if s["roll_no"] not in marked_rolls]
    
    if unmarked_students:
        for s in unmarked_students:
            col1, col2 = st.columns([3, 1])
            with col1:
                st.write(f"⏳ {s['name']} ({s['roll_no']}) - {s['branch']}")
            with col2:
                st.caption(f"{s['class']}")
    else:
        st.success("✅ All students marked for this period!")


# ============================================================================
# I. SIDEBAR NAVIGATION
# ============================================================================

# ============================================================================
# H. REPORTS PAGE
# ============================================================================

def show_reports_page():
    """
    Monthly Matrix Report Dashboard.
    Displays comprehensive student attendance matrix with dynamic subject columns,
    KPI metrics, and export capabilities.
    """
    
    st.title("📊 Monthly Matrix Report")
    st.write("Comprehensive monthly attendance matrix for all students with subject-wise breakdown.")
    st.markdown("---")
    
    # ===== EMPTY STATE CHECK =====
    if len(st.session_state.students) == 0:
        st.warning("⚠️ No students in the system. Please add students first before viewing reports.")
        return
    
    if len(st.session_state.period_attendance) == 0:
        st.info("📭 No attendance data available yet. Start marking attendance to generate reports.")
        return
    
    # ===== FILTER SECTION =====
    col1, col2, col3 = st.columns([2, 1, 1])
    
    with col1:
        st.subheader("🔍 Report Filters")
    
    with col2:
        if st.button("🔄 Refresh Report", use_container_width=True):
            st.rerun()
    
    with col3:
        view_mode = st.radio(
            "View Mode",
            ["Matrix", "Table"],
            horizontal=True,
            label_visibility="collapsed"
        )
    
    st.markdown("---")
    
    # ===== GENERATE REPORT DATA =====
    report = get_monthly_student_matrix_report(month=None)
    
    df_matrix = report.get("data")
    summary = report.get("summary")
    subject_columns = report.get("subject_list")
    defaulters = report.get("defaulters")
    
    # ===== SECTION A: KEY PERFORMANCE INDICATORS =====
    st.subheader("🎯 Monthly Report Summary")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric(
            label="👥 Total Students",
            value=summary.get("total_students", 0),
            delta=None
        )
    
    with col2:
        st.metric(
            label="✅ Students (OK)",
            value=summary.get("ok_count", 0),
            delta=None
        )
    
    with col3:
        st.metric(
            label="⚠️ Defaulters",
            value=summary.get("defaulters_count", 0),
            delta=None,
            delta_color="inverse"
        )
    
    with col4:
        st.metric(
            label="📈 Avg Attendance %",
            value=f"{summary.get('average_attendance', 0):.1f}%",
            delta=None
        )
    
    st.markdown("---")
    
    # ===== SECTION B: STUDENT ATTENDANCE MATRIX =====
    st.subheader("📋 Student Attendance Matrix")
    
    if df_matrix.empty:
        st.info("📭 No attendance data to display")
        return
    
    if view_mode == "Matrix":
        # ===== MATRIX VIEW =====
        # Prepare display dataframe with formatted columns
        display_df = df_matrix.copy()
        
        # Select columns for display: id, roll_no, name, branch, class, subjects, avg %, status
        base_cols = ["id", "roll_no", "name", "branch", "class"]
        final_cols = base_cols + subject_columns + ["month_attendance_percentage", "status"]
        
        # Filter to only available columns
        available_cols = [col for col in final_cols if col in display_df.columns]
        display_df = display_df[available_cols]
        
        # Rename columns for display
        column_mapping = {
            "id": "ID",
            "roll_no": "Roll No",
            "name": "Name",
            "branch": "Branch",
            "class": "Class",
            "month_attendance_percentage": "Avg Attendance %",
            "status": "Status"
        }
        
        display_df = display_df.rename(columns=column_mapping)
        
        # Display with custom formatting
        st.dataframe(
            display_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "ID": st.column_config.NumberColumn(width="small"),
                "Roll No": st.column_config.TextColumn(width="small"),
                "Name": st.column_config.TextColumn(width="medium"),
                "Branch": st.column_config.TextColumn(width="small"),
                "Class": st.column_config.TextColumn(width="small"),
                "Avg Attendance %": st.column_config.TextColumn(width="small"),
                "Status": st.column_config.TextColumn(width="small")
            }
        )
        
    else:
        # ===== TABLE VIEW (SIMPLIFIED) =====
        table_display = df_matrix[["id", "roll_no", "name", "branch", "class", "month_attendance_percentage", "status"]].copy()
        table_display = table_display.rename(columns={
            "id": "ID",
            "roll_no": "Roll No",
            "name": "Name",
            "branch": "Branch",
            "class": "Class",
            "month_attendance_percentage": "Avg Attendance %",
            "status": "Status"
        })
        
        st.dataframe(
            table_display,
            use_container_width=True,
            hide_index=True
        )
    
    st.markdown("---")
    
    # ===== SECTION C: SUBJECT-WISE PERFORMANCE =====
    if subject_columns:
        st.subheader("📊 Subject-wise Attendance Summary")
        
        # Calculate average attendance per subject
        subject_stats = []
        for subject_col in subject_columns:
            # Extract numeric value from percentage strings
            df_matrix["numeric_" + subject_col] = (
                df_matrix[subject_col]
                .str.rstrip('%')
                .astype(float, errors='ignore')
            )
            
            avg_attendance = df_matrix["numeric_" + subject_col].mean()
            
            # Count students above 75%
            above_threshold = (df_matrix["numeric_" + subject_col] >= 75).sum()
            
            subject_stats.append({
                "Subject": subject_col.replace(" (Attendance %)", ""),
                "Avg Attendance %": f"{avg_attendance:.1f}%",
                "Students (≥75%)": above_threshold,
                "Students (<75%)": len(df_matrix) - above_threshold
            })
        
        subject_df = pd.DataFrame(subject_stats)
        st.dataframe(
            subject_df,
            use_container_width=True,
            hide_index=True
        )
    
    st.markdown("---")
    
    # ===== SECTION D: DEFAULTERS LIST =====
    if defaulters:
        st.subheader("⛔ Defaulters List (< 75% Attendance)")
        
        defaulters_display = []
        for defaulter in sorted(defaulters, key=lambda x: float(x["attendance_percentage"].rstrip('%'))):
            defaulters_display.append({
                "Roll No": defaulter["roll_no"],
                "Name": defaulter["name"],
                "Branch": defaulter["branch"],
                "Class": defaulter["class"],
                "Attendance %": defaulter["attendance_percentage"]
            })
        
        defaulters_df = pd.DataFrame(defaulters_display)
        st.dataframe(
            defaulters_df,
            use_container_width=True,
            hide_index=True
        )
        
        st.warning(
            f"⚠️ {len(defaulters)} student(s) below 75% attendance threshold. "
            "Immediate intervention recommended."
        )
    else:
        st.success("✅ No defaulters! All students have ≥ 75% attendance.")
    
    st.markdown("---")
    
    # ===== SECTION E: EXPORT OPTIONS =====
    st.subheader("💾 Export Report")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Export full matrix to Excel
        excel_buffer = BytesIO()
        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
            # Main Matrix sheet
            df_export = df_matrix.copy()
            df_export.to_excel(writer, sheet_name="Student Matrix", index=False)
            
            # Format header row
            matrix_sheet = writer.sheets["Student Matrix"]
            for cell in matrix_sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Auto-adjust column widths
            for column in matrix_sheet.columns:
                max_length = 15
                column_letter = column[0].column_letter
                matrix_sheet.column_dimensions[column_letter].width = max_length
            
            # Defaulters sheet
            if defaulters:
                defaulters_export_df = pd.DataFrame(defaulters_display)
                defaulters_export_df.to_excel(writer, sheet_name="Defaulters", index=False)
                
                defaulters_sheet = writer.sheets["Defaulters"]
                for cell in defaulters_sheet[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill(start_color="C65911", end_color="C65911", fill_type="solid")
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                
                for column in defaulters_sheet.columns:
                    max_length = 15
                    column_letter = column[0].column_letter
                    defaulters_sheet.column_dimensions[column_letter].width = max_length
            
            # Summary sheet
            summary_rows = [
                ["Metric", "Value"],
                ["Total Students", summary.get("total_students", 0)],
                ["Students (OK)", summary.get("ok_count", 0)],
                ["Defaulters", summary.get("defaulters_count", 0)],
                ["Average Attendance %", summary.get("average_attendance", 0)]
            ]
            summary_df = pd.DataFrame(summary_rows[1:], columns=summary_rows[0])
            summary_df.to_excel(writer, sheet_name="Summary", index=False)
            
            summary_sheet = writer.sheets["Summary"]
            for cell in summary_sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
        
        excel_buffer.seek(0)
        
        st.download_button(
            label="📥 Download Matrix Report (Excel)",
            data=excel_buffer.getvalue(),
            file_name=f"monthly_matrix_report_{datetime.now().strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
    
    with col2:
        # Export as CSV
        csv_buffer = df_matrix.to_csv(index=False).encode('utf-8')
        
        st.download_button(
            label="📋 Download as CSV",
            data=csv_buffer,
            file_name=f"monthly_matrix_report_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True
        )
    
    st.markdown("---")
    
    # ===== SECTION F: QUICK STATISTICS =====
    st.subheader("📈 Additional Statistics")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        # Extract numeric attendance for sorting
        df_matrix["numeric_attendance"] = (
            df_matrix["month_attendance_percentage"]
            .str.rstrip('%')
            .astype(float)
        )
        
        max_attendance = df_matrix["numeric_attendance"].max()
        st.metric("Highest Attendance %", f"{max_attendance:.1f}%")
    
    with col2:
        min_attendance = df_matrix["numeric_attendance"].min()
        st.metric("Lowest Attendance %", f"{min_attendance:.1f}%")
    
    with col3:
        median_attendance = df_matrix["numeric_attendance"].median()
        st.metric("Median Attendance %", f"{median_attendance:.1f}%")


def render_sidebar():
    """Render sidebar navigation and update session state page."""
    st.sidebar.title("📚 Navigation")
    st.sidebar.markdown("---")
    
    # Page selection using selectbox
    page_options = [
        "Dashboard",
        "Add Student",
        "All Students",
        "Remove Student",
        "Timetable",
        "Live Attendance",
        "📊 Reports"
    ]
    
    # Get current page from session state (default to Dashboard)
    current_page = st.session_state.get('page', 'Dashboard')
    
    # Find the index of current page in options
    try:
        current_index = page_options.index(current_page)
    except ValueError:
        current_index = 0
    
    # Create selectbox with current page as default
    def on_page_change():
        """Callback function when page selection changes."""
        st.session_state.page = st.session_state.page_navigation
    
    selected_page = st.sidebar.selectbox(
        "Select a page:",
        page_options,
        index=current_index,
        on_change=on_page_change,
        key="page_navigation"
    )
    
    # Ensure session state is updated
    st.session_state.page = selected_page
    
    st.sidebar.markdown("---")
    
    # Summary stats in sidebar
    stats = get_attendance_stats()
    st.sidebar.info(f"""
    **📊 Quick Stats**
    
    Total Students: {stats['total']}
    Present Today: {stats['present']}
    Absent Today: {stats['absent']}
    """)
    
    st.sidebar.markdown("---")
    st.sidebar.caption("🔧 AI Smart Attendance System v2.1 (College-Grade)")
    
    return st.session_state.page


# ============================================================================
# J. PAGE ROUTING & MAIN APP
# ============================================================================

def main():
    """Main application entry point with page routing."""
    
    # Render sidebar and get selected page
    selected_page = render_sidebar()
    
    # Route to the selected page
    page_routing = {
        "Dashboard": show_dashboard,
        "Add Student": show_add_student,
        "All Students": show_student_directory,
        "Remove Student": show_remove_student,
        "Timetable": show_timetable,
        "Live Attendance": show_live_attendance,
        "📊 Reports": show_reports_page,
    }
    
    # Use session state page if available (respects button navigation)
    current_page = st.session_state.get('page', selected_page)
    
    # Execute the selected page function
    page_function = page_routing.get(current_page, show_dashboard)
    page_function()


# ============================================================================
# K. APPLICATION ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    main()
