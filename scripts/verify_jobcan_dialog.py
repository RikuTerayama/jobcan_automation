"""Offline regression for the PC UI observed on 2026-12-01.

All requests are fulfilled locally. No real Jobcan session or data is used.
Run with Playwright and Chrome installed: python scripts/verify_jobcan_dialog.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright, TimeoutError
from lib.jobcan_attendance import (
    AttendanceInputError, punch_once, recorded_times, wait_for_correction_controls,
)

URL = 'https://ssl.jobcan.jp/employee/adit/modify?year=2026&month=11&day=2'
FIXTURE = '''<!doctype html><html lang="ja"><meta charset="utf-8">
<nav><button onclick="window.wrong++">申請</button></nav>
<button onclick="setTimeout(()=>document.querySelector('#modifyModal').style.display='block',80)">新規打刻</button>
<div id="logs-table"><div class="text-center jbc-text-muted">打刻一覧</div></div>
<div id="modifyModal" class="modal" role="dialog" style="display:none">
<h5>新規打刻追加</h5><form id="modifyForm">
<table><tr><td>打刻区分</td><td><select id="direction"><option>出勤</option><option>休憩開始</option><option>休憩終了</option><option>退勤</option></select></td></tr>
<tr><td><label for="ter_time">時刻</label></td><td><input id="ter_time" name="time" type="text"></td></tr>
<tr><td>備考</td><td><textarea name="notice"></textarea></td></tr></table>
<input id="insert_button" type="button" value="申請" onclick="submitPunch()">
</form></div>
<script>
window.submits=[]; window.wrong=0; window.fail=false;
function submitPunch(){
 const v=document.querySelector('#ter_time').value;
 const kind=document.querySelector('#direction').value;
 window.submits.push([v,kind]);
 if(window.fail)return;
 const logs=document.querySelector('#logs-table');
 if(!logs.querySelector('table'))logs.innerHTML='<table><tr><th>打刻区分</th><th>時刻</th><th>状態</th></tr></table>';
 const tr=document.createElement('tr');
 tr.innerHTML='<td>'+kind+'</td><td>'+v.slice(0,2)+':'+v.slice(2)+'</td><td>承認待ち</td>';
 logs.querySelector('table').append(tr);
 document.querySelector('#modifyModal').style.display='none';
 document.querySelector('#ter_time').value='';
}
</script></html>'''


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv('JOBCAN_TEST_CHANNEL', 'chrome'), headless=True)
        page = browser.new_page()
        page.route('**/*', lambda route: route.fulfill(body=FIXTURE, content_type='text/html'))
        page.goto(URL)
        try:
            page.get_by_role('button', name='打刻', exact=True).wait_for(timeout=100)
            raise AssertionError('Old production locator should fail on the new UI')
        except TimeoutError:
            pass
        wait_for_correction_controls(page, timeout=1000)
        assert recorded_times(page) == []
        assert punch_once(page, '0900', lambda: None, punch_kind='出勤') == 'registered'
        assert punch_once(page, '1800', lambda: None, punch_kind='退勤') == 'registered'
        assert punch_once(page, '0900', lambda: None, punch_kind='出勤') == 'existing'
        assert page.evaluate('window.submits') == [['0900', '出勤'], ['1800', '退勤']]
        assert page.evaluate('window.wrong') == 0
        assert punch_once(page, '2600', lambda: None, punch_kind='退勤') == 'registered'

        page.evaluate('window.fail=true')
        try:
            punch_once(page, '1900', lambda: None, confirmation_timeout=100, punch_kind='退勤')
            raise AssertionError('Unknown submission outcome must stop')
        except AttendanceInputError:
            assert len(page.evaluate('window.submits')) == 4

        page.goto(URL)
        page.evaluate("document.querySelector('#logs-table').innerHTML='<div>読み込み中</div>'")
        try:
            punch_once(page, '0900', lambda: None, punch_kind='出勤')
            raise AssertionError('Unknown empty state must not be treated as no records')
        except AttendanceInputError:
            assert page.evaluate('window.submits') == []

        page.goto(URL)
        page.evaluate("document.querySelector('#ter_time').remove();document.querySelector('label').remove();document.querySelector('#modifyForm').insertAdjacentHTML('afterbegin','<input type=text><input type=text>')")
        try:
            punch_once(page, '0900', lambda: None, punch_kind='出勤')
            raise AssertionError('Ambiguous input must not submit')
        except AttendanceInputError:
            assert page.evaluate('window.submits') == []
        browser.close()
    print('PASS: old failure reproduced; new dialog; empty day; start/end; existing skip; overnight; sidebar isolation; one submit; unknown layout; ambiguous input')


if __name__ == '__main__':
    main()
