# Shift scheduling copilot — notes forwarded by the client's ops director (synthetic)

- Warehouse managers spend hours building weekly shift rosters in spreadsheets. We want an AI copilot that drafts
  the roster for them.
- It should respect labour rules: no one works more than 5 consecutive days, minimum 11 hours between shifts,
  and forklift shifts only for certified staff.
- Roster changes must sync to the time-and-attendance system in real time so payroll is always right.
- (from the IT lead, same thread) The time-and-attendance system only accepts a nightly CSV import.
- Staff availability comes from the HR system.
- Go-live before peak season.
