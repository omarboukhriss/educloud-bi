# Test and demo guide
**Run tests**: `cd backend && pytest` (61 tests). **Browser smoke test**: with the server on :5000 run a Playwright script that logs in as each demo role and opens every menu entry (all roles pass with no failing API calls except the expected 403 for unpublished report cards).

**Demo flow (admin@demo.edu, password EduDemo#2026)**
1. Sign in; sidebar shows role-specific entries.  2. General dashboard; apply filters (term, class).  3. Academic and attendance dashboards; export PDF/CSV.
4. Students: search, create, edit, CSV export, import.  5. Classes: open a class (subjects, students, occupancy).  6. Timetable: add a session; a clash shows under "Conflicts detected".
7. Attendance: take roll for today, save.  8. Grades: create an evaluation, open it, enter scores, save.  9. Report cards: view, edit comment, publish, download PDF.
10. Fees: create a fee and generate invoices.  11. Invoices: record a payment; download the invoice PDF.  12. Financial dashboard.
13. At-risk students: filter by level; read reasons.  14. Forecasts: run a what-if (e.g. 50,100,-50).  15. Recommendations.
16. Announcements and messages (send, reply).  17. Notifications bell.  18. Sign in as parent / teacher / student to confirm scoped access.  19. Super admin: choose a school, view platform stats, audit log.
