"""Role -> permission matrix. Row-level limits (own classes / children / self) live in scope.py."""
ROLES = {
    "super_admin": "Super Administrator", "school_admin": "School Administrator", "director": "Director",
    "teacher": "Teacher", "accountant": "Accountant", "parent": "Parent", "student": "Student",
}

_ADMIN = {
    "students:read", "students:write", "teachers:read", "teachers:write", "parents:read", "parents:write",
    "classes:read", "classes:write", "subjects:read", "subjects:write", "users:manage", "years:write", "settings:write",
    "timetable:read", "timetable:write", "attendance:read", "attendance:write", "grades:read", "grades:write",
    "reportcards:read", "reportcards:write", "finance:read", "finance:write", "messages:use", "announcements:read",
    "announcements:write", "communication:track", "bi:read", "risk:read", "audit:read", "workload:read",
}

PERMISSIONS = {
    "super_admin": _ADMIN | {"schools:manage", "platform:read"},
    "school_admin": _ADMIN,
    "director": {
        "students:read", "teachers:read", "classes:read", "subjects:read", "timetable:read", "attendance:read",
        "grades:read", "reportcards:read", "finance:read", "messages:use", "announcements:read",
        "communication:track", "bi:read", "risk:read", "workload:read",
    },
    "teacher": {
        "students:read", "classes:read", "subjects:read", "timetable:read", "attendance:read", "attendance:write",
        "grades:read", "grades:write", "reportcards:read", "reportcards:comment", "messages:use",
        "announcements:read", "risk:read",
    },
    "accountant": {
        "students:read", "parents:read", "classes:read", "finance:read", "finance:write", "bi:finance",
        "messages:use", "announcements:read",
    },
    "parent": {
        "students:read", "attendance:read", "grades:read", "reportcards:read", "timetable:read", "finance:read",
        "subjects:read", "messages:use", "announcements:read",
    },
    "student": {
        "students:read", "attendance:read", "grades:read", "reportcards:read", "timetable:read", "subjects:read",
        "announcements:read",
    },
}


def can(role, permission):
    return permission in PERMISSIONS.get(role, set())
