# Decision support
- **Forecasts** (`/api/forecasts`): least-squares enrollment trend (with R2), revenue by year, next-month revenue as the mean of a moving average and a seasonal estimate. All labelled as estimates with their method.
- **What-if** (`POST /api/forecasts/simulate`): change in student count, class size, teacher hours -> required classes, rooms, teachers, weekly hours; no data is modified.
- **Recommendations** (`/api/recommendations`): rule-based items (overloaded classes, low attendance, overdue fees, workload, declining students) each with evidence, action and a link to the relevant page.
- **Alerts**: `sync_alerts` creates deduplicated notifications for staff.
