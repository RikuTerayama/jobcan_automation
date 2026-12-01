# Jobcan PC correction UI compatibility

## Evidence

The reported run logged in successfully, then stopped on the first date before
either time was confirmed. The deployed code waited for a button named exactly
`打刻`, which is absent from the current PC correction page.

Read-only inspection of the authenticated correction page on 2026-12-01 found:

- `新規打刻` opens `#modifyModal` (`role=dialog`, class `modal`).
- Its `#modifyForm` contains labelled `#ter_time` and an `input[type=button]`
  named `申請`. An unrelated sidebar button is also named `申請`.
- An empty day's `#logs-table` contains only
  `<div class="text-center jbc-text-muted">打刻一覧</div>`, with no table headers.
- The dialog was opened and closed without entering or submitting attendance.

Official instructions independently describe the new-dialog flow:
https://jobcan.zendesk.com/hc/ja/articles/200773369

## Changes

- Accept the new dialog and the legacy inline punch form.
- Scope the application button and time field to the visible dialog/form.
- Recognize the observed empty-list placeholder; unknown layouts still stop.
- Limit recorded-time inspection to `#logs-table` when present, excluding dialogs.
- Select start/end direction when an explicit direction dropdown is present.
- Retain exactly one submission and require the time to appear in the list.
- Report the failing stage without exposing raw Playwright call logs or secrets.

## Validation and limits

- `python -m pytest tests -q -p no:cacheprovider`: 23 passed.
- `python scripts/verify_jobcan_dialog.py`: offline reproduction of the old
  selector failure, new dialog, empty day, two punches, existing skip, overnight,
  unrelated sidebar button, unknown result, unknown layout, ambiguous fields.
- `python scripts/verify_recovery_browser.py`: existing browser regression passed.
- Browser tests use intercepted fixtures and Chrome, not a real Jobcan submission.
  Local Playwright is 1.65.2; deployment remains pinned to 1.40.0.
- Actual registration and the populated current table still need verification
  with an authorized real attendance entry. No claim of end-to-end success yet.
- Existing time comparison does not verify manager approval or resolve every
  historical correction/deletion state. Unknown results are not retried.
