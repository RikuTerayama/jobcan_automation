"""Confirmed, single-submission attendance entry for the Jobcan correction page.

Never retry a mutation when its outcome is unknown. Registration is confirmed
from the correction table's time column, including pending approval entries.
"""
import re
from urllib.parse import urlparse

READ_TIMES = r"""() => {
    const visible = el => !!(el.getClientRects().length);
    const times = [];
    let found = false;
    const logs = document.querySelector('#logs-table');
    // Observed on the current PC page: an empty day has this placeholder,
    // not an empty table. Do not mistake an arbitrary missing table for empty.
    if (logs && visible(logs) && logs.children.length === 1 &&
        logs.firstElementChild.matches('div.text-center.jbc-text-muted') &&
        logs.firstElementChild.innerText.trim() === '打刻一覧') {
        return {found: true, times: []};
    }
    for (const table of (logs || document).querySelectorAll('table')) {
        if (!visible(table)) continue;
        if (table.closest('[role="dialog"], dialog, .modal, .ui-dialog')) continue;
        const rows = Array.from(table.rows);
        const header = rows.find(row => Array.from(row.cells).some(
            cell => /^(打刻)?時刻$/.test(cell.innerText.trim().replace(/\s/g, ''))));
        if (!header) continue;
        const column = Array.from(header.cells).findIndex(
            cell => /^(打刻)?時刻$/.test(cell.innerText.trim().replace(/\s/g, '')));
        found = true;
        for (const row of rows.slice(rows.indexOf(header) + 1)) {
            if (!visible(row)) continue;
            const cell = row.cells[column];
            if (!cell) continue;
            const match = cell.innerText.trim().match(/^(\d{1,2}):(\d{2})(?::\d{2})?(?:\s|$)/);
            if (match) times.push(match[1].padStart(2, '0') + match[2]);
        }
    }
    return {found, times};
}"""

class AttendanceInputError(RuntimeError):
    """Safe-to-display failure without credentials, raw DOM or request bodies."""


def require_correction_page(page):
    url = urlparse(page.url)
    if url.hostname != 'ssl.jobcan.jp' or url.path.rstrip('/') != '/employee/adit/modify':
        raise AttendanceInputError('打刻修正画面を確認できません。ログイン状態と操作権限を確認してください。')


def recorded_times(page):
    require_correction_page(page)
    state = page.evaluate(READ_TIMES)
    if not state['found']:
        raise AttendanceInputError('打刻一覧の時刻列を確認できません。画面仕様または操作権限を確認してください。')
    return state['times']


def visible_matches(locator):
    return [item for item in locator.all() if item.is_visible()]


def named_controls(scope, name):
    return scope.get_by_role('button', name=name, exact=True).or_(
        scope.get_by_role('link', name=name, exact=True))


def wait_for_correction_controls(page, timeout=15000):
    """Both the legacy inline form and the new application dialog are supported."""
    require_correction_page(page)
    try:
        page.wait_for_function(r"""() => Array.from(document.querySelectorAll(
            'button, input[type=submit], input[type=button], a, [role=button]'
        )).some(el => el.getClientRects().length && ['打刻', '新規打刻'].includes(
            (el.getAttribute('aria-label') || el.value || el.innerText || '').trim()))""",
            timeout=timeout)
    except Exception as exc:
        raise AttendanceInputError(
            '打刻修正画面の「新規打刻」または「打刻」を確認できません。'
            'この日の打刻は送信していません。画面表示・締め状態・操作権限を確認してください。'
        ) from exc


def input_controls(page, check_active):
    """Opening 新規打刻 is separate from the one allowed mutation (申請)."""
    openers = visible_matches(named_controls(page, '新規打刻'))
    if openers:
        if len(openers) != 1 or not openers[0].is_enabled():
            raise AttendanceInputError('操作可能な「新規打刻」を一意に特定できません。送信していません。')
        check_active()
        openers[0].click(timeout=10000, no_wait_after=True)
        try:
            # The sidebar also has an unrelated "申請" button. Only the new
            # punch dialog may supply the mutation control.
            page.wait_for_function(r"""() => Array.from(document.querySelectorAll(
                '[role=dialog] button, [role=dialog] input[type=button], .modal input[type=button], .modal button, dialog button, .ui-dialog button, [role=dialog] input[type=submit]'
            )).some(el => el.getClientRects().length &&
                (el.getAttribute('aria-label') || el.value || el.innerText || '').trim() === '申請')""",
                timeout=10000)
        except Exception as exc:
            raise AttendanceInputError('「新規打刻」の入力画面を開けません。打刻は送信していません。') from exc
        dialogs = visible_matches(page.locator('[role="dialog"], dialog, .modal, .ui-dialog'))
        # Nested modal wrappers are common. Pick the innermost wrapper containing
        # the submit control, but never select among separate active dialogs.
        dialogs = [d for d in dialogs if visible_matches(named_controls(d, '申請'))]
        scopes = [d for d in dialogs if not visible_matches(d.locator('[role="dialog"], dialog, .modal, .ui-dialog'))]
        if len(scopes) != 1:
            raise AttendanceInputError('新規打刻の申請画面を一意に特定できません。打刻は送信していません。')
        scope = scopes[0]
        buttons = visible_matches(named_controls(scope, '申請'))
    else:
        scope = page
        buttons = visible_matches(named_controls(scope, '打刻'))
    if len(buttons) != 1 or not buttons[0].is_enabled():
        raise AttendanceInputError('操作可能な送信ボタンを一意に特定できません。打刻は送信していません。')
    button = buttons[0]
    forms = button.locator('xpath=ancestor::form[1]')
    if forms.count() == 1:
        scope = forms
    return scope, button


def punch_once(page, value, check_active, confirmation_timeout=15000, punch_kind=None):
    """Return existing/registered, or stop on an ambiguous submission."""
    check_active()
    if value in recorded_times(page):
        return 'existing'

    scope, button = input_controls(page, check_active)

    # Some organizations show an explicit direction selector. Never leave the
    # default "出勤" selected when entering an end time.
    kinds = visible_matches(scope.locator('select').filter(
        has=page.locator('option', has_text=re.compile(r'^出勤$'))).filter(
        has=page.locator('option', has_text=re.compile(r'^退勤$'))))
    if kinds:
        if len(kinds) != 1 or punch_kind not in ('出勤', '退勤'):
            raise AttendanceInputError('打刻区分を安全に選択できません。打刻は送信していません。')
        kinds[0].select_option(label=punch_kind, timeout=5000)

    # Prefer the labelled field. Legacy pages can omit labels; only accept an
    # unambiguous editable field in the punch form, never an arbitrary first input.
    fields = visible_matches(scope.get_by_label(re.compile(r'^(?:打刻)?時刻[：:]?$')))
    if len(fields) != 1:
        fields = visible_matches(scope.locator('input[type="text"]:not([readonly]):not([disabled]), input[type="time"]:not([readonly]):not([disabled]), input:not([type]):not([readonly]):not([disabled])'))
    if len(fields) != 1:
        raise AttendanceInputError('時刻入力欄を一意に特定できません。打刻は送信していません。')
    field = fields[0]
    entry = value if field.get_attribute('type') != 'time' else f'{value[:2]}:{value[2:]}'
    field.fill(entry, timeout=10000)
    if field.input_value(timeout=3000).replace(':', '') != value:
        raise AttendanceInputError('時刻入力の確認に失敗しました。打刻は送信していません。')
    check_active()
    try:
        # Exactly one click. In particular, a post-click timeout is not permission
        # to try a second selector and submit the same time again.
        button.click(timeout=10000, no_wait_after=True)
        page.wait_for_function(
            f"target => {{ const result = ({READ_TIMES})(); return result.found && result.times.includes(target); }}",
            arg=value, timeout=confirmation_timeout,
        )
        if value not in recorded_times(page):
            raise AttendanceInputError('送信後の時刻を確認できません。')
    except Exception as exc:
        raise AttendanceInputError(
            f'{value[:2]}:{value[2:]} の登録結果を確認できないため停止しました。'
            '再送信の前にJobcanの打刻一覧を確認してください。'
        ) from exc
    return 'registered'
