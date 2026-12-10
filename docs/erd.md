# Entity-relationship diagram
Every school-owned table carries `school_id`; references use composite FKs `(school_id, x_id)`, so a row can never point into another tenant.
```mermaid
erDiagram
  schools ||--o{ users : has
  schools ||--o{ academic_years : has
  schools ||--o{ classes : has
  schools ||--o{ students : has
  schools ||--o{ teachers : has
  schools ||--o{ parents : has
  schools ||--o{ rooms : has
  schools ||--o{ subjects : has
  parents ||--o{ students : "guardian of"
  classes ||--o{ enrollments : ""
  students ||--o{ enrollments : ""
  academic_years ||--o{ enrollments : ""
  classes ||--o{ class_subjects : ""
  subjects ||--o{ class_subjects : ""
  teachers ||--o{ teacher_assignments : ""
  classes ||--o{ timetables : ""
  teachers ||--o{ timetables : ""
  rooms ||--o{ timetables : ""
  students ||--o{ attendance : ""
  evaluations ||--o{ grades : ""
  students ||--o{ grades : ""
  students ||--o{ report_cards : ""
  fees ||--o{ invoices : ""
  students ||--o{ invoices : ""
  invoices ||--o{ payments : ""
  users ||--o{ messages : sends
  users ||--o{ notifications : receives
  schools ||--o{ audit_logs : ""
  students ||--o{ risk_scores : ""
  schools ||--o{ analytics_snapshots : ""
```
Other tables: `roles`, `sessions`, `password_resets`, `login_attempts`, `teacher_subjects`, `teacher_absences`, `announcements`, `announcement_reads`. Full DDL: `backend/app/schema.sql`.
