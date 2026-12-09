# -*- coding: utf-8 -*-
"""GitHub Actions 單列執行版。請配合 .github/workflows/run-row.yml 與 README 使用。
每次工作只查一次 IP；歷史重複最多額外重試 10 次，仍重複則跳過，不送出。
原有網頁定位及操作邏輯保留。操作完成不等同網站已確認受理。
"""
import os
import time

_raw_url = os.environ.get("TARGET_URL", "")
TARGET_URL = _raw_url.strip()

print("網址設定檢查：", {
    "有讀到內容": bool(_raw_url),
    "前後有空白或換行": _raw_url != TARGET_URL,
    "以https開頭": TARGET_URL.startswith("https://"),
    "包含預設提示文字": "請填入" in TARGET_URL,
})
EXCEL_PATH = os.environ.get("EXCEL_PATH", "data.xlsx")
SHEET_NAME = os.environ.get("SHEET_NAME") or None
DROPDOWN1_OPTION = "中部汽車"
SUBMIT_TEXT = "送出"
WAIT_AFTER_SUBMIT = 5
DUPLICATE_IP_RETRIES = 10  # 額外重試上限；獨立於舊批次 max_retries，保留原設定相容性。
DROPDOWN1_SELECTOR = ""
DROPDOWN2_SELECTOR = ""
FIELD_SELECTOR = ""
FIELD_PLACEHOLDER = "請填入文字"

CUSTOM_DROPDOWN_CSS = (
    '[role="listbox"][aria-expanded], '
    "[role=combobox], [aria-haspopup=listbox], .el-select, .ant-select, "
    ".select2-selection, .v-select, .dropdown-toggle"
)


def _select_native(sel, label, wait=15):
    """一般下拉選單：只接受完整名稱一致的選項。"""
    label = str(label).strip()
    deadline = time.monotonic() + wait

    while time.monotonic() < deadline:
        texts = [
            t.strip()
            for t in sel.locator("option").all_inner_texts()
        ]
        matches = [
            index for index, text in enumerate(texts)
            if text == label
        ]

        if len(matches) > 1:
            raise RuntimeError(f"選單中有多個同名選項「{label}」")

        if len(matches) == 1:
            sel.select_option(index=matches[0], force=True)
            return True

        time.sleep(0.5)

    return False


def _select_custom(page, nth, label):
    """自製選單：只點擊完整名稱一致且可見的唯一選項。"""
    label = str(label).strip()
    page.locator(CUSTOM_DROPDOWN_CSS).nth(nth).click()
    deadline = time.monotonic() + 15

    while time.monotonic() < deadline:
        options = page.get_by_role("option", name=label, exact=True)
        visible = [
            options.nth(i)
            for i in range(options.count())
            if options.nth(i).is_visible()
        ]

        if not visible:
            texts = page.get_by_text(label, exact=True)
            visible = [
                texts.nth(i)
                for i in range(texts.count())
                if texts.nth(i).is_visible()
            ]

        if len(visible) > 1:
            raise RuntimeError(f"找到多個可見的同名項目「{label}」，不自動選取")

        if len(visible) == 1:
            visible[0].click()
            return

        time.sleep(0.5)

    raise RuntimeError(f"找不到完整名稱一致的選項「{label}」")
    
def choose(page, nth, label, selector=""):
    """選第 nth 個下拉選單（0＝第一個、1＝第二個）的指定項目。"""
    if selector:
        if not _select_native(page.locator(selector).first, label):
            raise RuntimeError(f"選單 {selector} 裡找不到「{label}」")
        return
    selects = page.locator("select")
    if selects.count() > nth and _select_native(selects.nth(nth), label):
        time.sleep(1)   # 讓網站有時間載入下一個選單的選項
        return
    _select_custom(page, nth, label)
    time.sleep(1)


TEXT_INPUT_CSS = (
    "input:not([type]), input[type=text], input[type=tel], input[type=email], "
    "input[type=number], input[type=search], textarea, [contenteditable=true]"
)


def _find_text_box(page, wait=15):
    """找出真正要打字的欄位：排除唯讀、停用、以及下拉選單內部的輸入框。"""
    deadline = time.time() + wait
    while time.time() < deadline:
        boxes = page.locator(TEXT_INPUT_CSS)
        for k in range(boxes.count()):
            box = boxes.nth(k)
            try:
                if not box.is_visible() or not box.is_editable():
                    continue
                inside_dropdown = box.evaluate(
                    """(el, css) => !!el.closest(css) || el.getAttribute('role') === 'combobox'
                         || el.hasAttribute('aria-autocomplete')
                         || el.getAttribute('aria-hidden') === 'true'
                         || el.getAttribute('tabindex') === '-1'
                         || /nativeInput/i.test(el.className)""",
                    CUSTOM_DROPDOWN_CSS + ", .select2-container, [role=listbox]",
                )
                if not inside_dropdown:
                    return box
            except Exception:
                continue
        time.sleep(0.5)
    raise RuntimeError("找不到可以輸入文字的欄位")


def fill_field(page, value):
    """模擬真人點欄位、清空、逐字輸入，讓網站確實收到內容。"""
    if FIELD_SELECTOR:
        box = page.locator(FIELD_SELECTOR).first
    elif FIELD_PLACEHOLDER and page.get_by_placeholder(FIELD_PLACEHOLDER).count() > 0:
        box = page.get_by_placeholder(FIELD_PLACEHOLDER).first
    else:
        box = _find_text_box(page)
    box.scroll_into_view_if_needed()
    box.click()
    box.press("Control+A")
    box.press("Delete")
    box.press_sequentially(value, delay=60)
    box.dispatch_event("change")
    box.press("Tab")          # 離開欄位，觸發網站的檢查
    time.sleep(0.5)
    try:
        got = box.input_value()
    except Exception:
        got = box.inner_text()
    if got.strip() != value.strip():
        raise RuntimeError(f"輸入欄位內容不符（預期「{value}」，實際「{got}」）")


def report_page(page, row_no):
    """失敗時印出網頁上的選單資訊並截圖，方便判斷原因。"""
    try:
        page.screenshot(path=f"錯誤畫面_第{row_no}列.png", full_page=True)
        selects = page.locator("select")
        print(f"  網頁上找到 {selects.count()} 個標準下拉選單：")
        for k in range(selects.count()):
            opts = [t.strip() for t in selects.nth(k).locator("option").all_inner_texts()][:8]
            print(f"   第 {k + 1} 個選項：{opts}")
        print(f"  自製選單數量：{page.locator(CUSTOM_DROPDOWN_CSS).count()}")
        boxes = page.locator(TEXT_INPUT_CSS)
        print(f"  找到 {boxes.count()} 個文字欄位：")
        for k in range(boxes.count()):
            b = boxes.nth(k)
            info = b.evaluate("e => [e.tagName, e.id, e.name, e.placeholder, e.readOnly, e.className].join(' | ')")
            print(f"   第 {k + 1} 個：{info}，看得到={b.is_visible()}")
        print(f"  已存截圖：錯誤畫面_第{row_no}列.png")
    except Exception:
        pass


def click_submit(page):
    """按下送出按鈕。"""
    btn = page.get_by_role("button", name=SUBMIT_TEXT)
    if btn.count() > 0:
        btn.first.click()
    else:
        page.locator(f"input[type=submit][value='{SUBMIT_TEXT}'], text={SUBMIT_TEXT}").first.click()


# ---------------- GitHub 工作排程與跨次紀錄 ----------------
import base64
import csv
import hashlib
import ipaddress
import json
import re
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import secrets

STATE_PATH = '.automation/state.json'
WORKFLOW_FILE = 'run-row.yml'
STOP_PATH = '.automation/STOP'


class StopRequested(Exception):
    pass


class SchedulePause(StopRequested):
    pass


TAIPEI = ZoneInfo('Asia/Taipei')


def local_now():
    return datetime.now(TAIPEI)


def advance_round(batch):
    if batch['status'] not in ('complete', 'limit_reached'):
        return False
    if batch['round'] >= batch['max_rounds']:
        batch['status'] = 'all_rounds_complete'
        return False
    batch['round'] += 1
    batch['index'] = 0
    batch['runs'] = 0
    batch['retries'] = 0
    batch['status'] = 'ready'
    return True


def now():
    return datetime.now(timezone.utc).isoformat()


def valid_ip(value):
    ip = ipaddress.ip_address(value.strip())
    if not ip.is_global:
        raise ValueError('查詢結果不是公開 IP')
    return str(ip)


def legacy_ips(path):
    """匯入舊 CSV 所有有效 IPv4/IPv6，包含失敗列與附註。"""
    result = set()
    if Path(path).exists():
        with open(path, encoding='utf-8-sig', newline='') as f:
            for row in csv.reader(f):
                if len(row) < 5:
                    continue
                value = re.split(r'[（(\s]', row[4].strip(), maxsplit=1)[0]
                try:
                    result.add(valid_ip(value))
                except ValueError:
                    pass
    return result


class GitHubStore:
    def __init__(self):
        self.repo = os.environ['GITHUB_REPOSITORY']
        self.branch = os.environ['DEFAULT_BRANCH']
        self.token = os.environ['GH_TOKEN']
        self.api = os.environ.get('GITHUB_API_URL', 'https://api.github.com')
        self.sha = None

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.api + '/repos/' + self.repo + path,
            data=data, method=method, headers={
                'Authorization': 'Bearer ' + self.token,
                'Accept': 'application/vnd.github+json',
                'Content-Type': 'application/json',
                'User-Agent': 'single-row-automation'})
        with urllib.request.urlopen(req, timeout=45) as response:
            raw = response.read()
            return json.loads(raw) if raw else None

    def load(self):
        from urllib.parse import quote
        try:
            response = self.request('GET', '/contents/' + STATE_PATH + '?ref=' + quote(self.branch, safe=''))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return {'version': 1, 'used_ips': [], 'batches': {}}
        self.sha = response['sha']
        if not response.get('content'):
            response = self.request('GET', '/git/blobs/' + self.sha)
        state = json.loads(base64.b64decode(response['content']))
        if state.get('version') != 1:
            raise RuntimeError('不支援的狀態檔版本')
        return state

    def save(self, state):
        import http.client

        def temporary(exc):
            if isinstance(exc, urllib.error.HTTPError):
                return exc.code in (408, 409, 429, 500, 502, 503, 504)
            return isinstance(exc, (
                urllib.error.URLError, TimeoutError, ConnectionError,
                http.client.IncompleteRead, http.client.RemoteDisconnected))

        raw = json.dumps(state, ensure_ascii=False, indent=2).encode()
        original_sha = self.sha
        body = {
            'message': 'Save automation progress',
            'branch': self.branch,
            'content': base64.b64encode(raw).decode()
        }
        if original_sha:
            body['sha'] = original_sha

        for attempt in range(5):
            try:
                response = self.request('PUT', '/contents/' + STATE_PATH, body)
                self.sha = response['content']['sha']
                return
            except Exception as exc:
                if not temporary(exc):
                    raise
                print(f'進度儲存未確認，第 {attempt + 1}/5 次；準備核對遠端。',
                      flush=True)

            # 必須成功讀回並核對，才允許再次 PUT。
            for read_attempt in range(5):
                time.sleep(min(2 ** (read_attempt + 1), 16))
                self.sha = None
                try:
                    remote = self.load()
                    remote_sha = self.sha
                    break
                except Exception as exc:
                    if not temporary(exc) or read_attempt == 4:
                        raise
                finally:
                    self.sha = original_sha

            if remote == state and remote_sha is not None:
                self.sha = remote_sha
                print('已確認進度寫入成功，不重做網站操作。', flush=True)
                return
            if remote_sha != original_sha:
                raise RuntimeError('遠端進度已被其他工作更新，停止以免覆寫。')
            if attempt == 4:
                raise RuntimeError('進度儲存重試仍失敗，請查詢狀態並核對網站結果。')
            time.sleep(min(2 ** (attempt + 1), 16))


    def check_stop(self):
        from urllib.parse import quote
        try:
            self.request('GET', '/contents/' + STOP_PATH + '?ref=' + quote(self.branch, safe=''))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return
            raise  # 無法確認停止旗標時，停止操作。
        raise StopRequested('偵測到 .automation/STOP，停止後續操作。')

    def dispatch(self, inputs):
        self.request('POST', '/actions/workflows/' + WORKFLOW_FILE + '/dispatches',
                     {'ref': self.branch, 'inputs': inputs})


def read_data(start, end):
    from openpyxl import load_workbook
    wb = load_workbook(EXCEL_PATH, data_only=True, read_only=True)
    try:
        ws = wb[SHEET_NAME] if SHEET_NAME else wb.worksheets[0]
        result = []
        for r, (a, b) in enumerate(ws.iter_rows(min_row=start, max_row=end or ws.max_row,
                                               max_col=2, values_only=True), start):
            if a is None or not str(a).strip():
                break
            result.append((r, str(a).strip(), '' if b is None else str(b).strip()))
        return result
    finally:
        wb.close()


def lookup_ip(page):
    response = page.goto('https://api.ipify.org', timeout=60000)
    if response is None or not response.ok:
        raise RuntimeError('IP 查詢服務回應失敗')
    return valid_ip(page.inner_text('body'))


def apply_row(page, row, check_stop=lambda: None):
    started = time.monotonic()
    target_seconds = 8 + secrets.randbelow(7001) / 1000

    row_no, a, b = row
    print(f'第 {row_no} 列：本筆目標提交時間 {target_seconds:.1f} 秒',
          flush=True)

    page.goto(TARGET_URL, timeout=90000)
    page.wait_for_load_state('networkidle', timeout=60000)
    choose(page, 0, DROPDOWN1_OPTION, DROPDOWN1_SELECTOR)
    choose(page, 1, a, DROPDOWN2_SELECTOR)
    fill_field(page, b)

    while True:
        check_stop()
        remaining = target_seconds - (time.monotonic() - started)
        if remaining <= 0:
            break
        time.sleep(min(2, remaining))

    check_stop()
    click_submit(page)
    time.sleep(WAIT_AFTER_SUBMIT)


def skip_current(batch, rows, reason, event=None):
    """跳過只代表已消耗此列，不代表網站成功收到。"""
    if not 0 <= batch['index'] < len(rows):
        raise RuntimeError('無法跳過：目前列號超出資料範圍。')
    row_no = rows[batch['index']][0]
    if event is None:
        event = {'round': batch['round'], 'time': now(), 'row': row_no,
                 'run_id': os.environ.get('GITHUB_RUN_ID', ''), 'ip': ''}
        batch['events'].append(event)
        batch['step'] += 1  # 舊接續請求失效；不重複扣除原嘗試的 runs。
    event['result'] = 'skipped_uncertain'
    event['error'] = reason
    batch.setdefault('skipped_rows', []).append({
        'round': batch['round'], 'row': row_no, 'reason': reason,
        'time': now(), 'run_id': event['run_id']})
    batch['total_skipped'] = batch.get('total_skipped', 0) + 1
    batch['index'] += 1
    batch['total_processed'] += 1
    batch['retries'] = 0
    batch.pop('pause_reason', None)
    batch['status'] = 'complete' if batch['index'] == len(rows) else 'ready'
    if batch['status'] == 'ready' and batch['runs'] >= batch['max_runs']:
        batch['status'] = 'limit_reached'
    print(f'第 {row_no} 列已跳過（不代表送出成功）：{reason}', flush=True)
    return batch['status'] == 'ready'


def process_attempt(state, batch, rows, get_ip, operate, save):
    """每次查一次 IP，歷史重複不操作網站；回傳 True 才接續新工作。"""
    if batch['status'] != 'ready':
        return False
    if batch['index'] >= len(rows):
        batch['status'] = 'complete'
        save(state)
        return False
    if batch['runs'] >= batch['max_runs']:
        batch['status'] = 'limit_reached'
        save(state)
        return False
    batch['runs'] += 1
    batch['step'] += 1
    row = rows[batch['index']]
    event = {'round': batch['round'], 'time': now(), 'row': row[0], 'run_id': os.environ.get('GITHUB_RUN_ID', ''),
             'result': 'checking', 'ip': ''}
    batch['events'].append(event)
    try:
        ip = valid_ip(get_ip())
    except Exception as exc:
        event['result'] = 'ip_lookup_failed'
        event['error'] = str(exc)
        more = skip_current(batch, rows, 'IP 查詢失敗：' + str(exc), event)
        save(state)
        return more
    event['ip'] = ip
    event['ip_seen_before'] = ip in state['used_ips']
    if event['ip_seen_before']:
        event['result'] = 'duplicate_ip'
        previous_retries = batch.get('retries', 0)
        if previous_retries >= DUPLICATE_IP_RETRIES:
            more = skip_current(batch, rows,
                f'初次及額外 {DUPLICATE_IP_RETRIES} 次均為重複 IP，未操作網站。', event)
            event['result'] = 'skipped_duplicate_ip'
            save(state)
            return more
        batch['retries'] = previous_retries + 1
        print(f'第 {row[0]} 列 IP 重複，未操作網站；準備額外重試 '
              f"{batch['retries']}/{DUPLICATE_IP_RETRIES}。", flush=True)
        if batch['runs'] >= batch['max_runs']:
            batch['status'] = 'limit_reached'
            print('已達本輪工作上限，依原規則處理輪次，不再追加重試。', flush=True)
        save(state)
        return batch['status'] == 'ready'
    state['used_ips'].append(ip)
    batch['retries'] = 0
    # 操作前仍先儲存 in_flight，保留中斷恢復機制。
    batch['status'] = 'in_flight'
    event['result'] = 'in_flight'
    save(state)
    try:
        operate(row)
    except SchedulePause as exc:
        batch['pause_reason'] = str(exc)
        event['result'] = 'paused_before_submit'
        batch['status'] = 'waiting_window'
        # 尚未送出，歸還本輪預算，確保隔日仍從同一列續做。step 不回退。
        batch['runs'] -= 1
        save(state)
        return False
    except StopRequested:
        event['result'] = 'stopped_before_submit'
        batch['status'] = 'stopped'
        batch['runs'] -= 1
        save(state)
        return False
    except Exception as exc:
        event['result'] = 'operation_uncertain'
        event['error'] = str(exc)
        more = skip_current(batch, rows, '網站操作失敗或結果不確定：' + str(exc), event)
        save(state)
        return more
    event['result'] = '操作完成（沿用原程式判定）'
    batch['index'] += 1
    batch['total_processed'] += 1
    batch['retries'] = 0
    batch['status'] = 'complete' if batch['index'] == len(rows) else 'ready'
    if batch['status'] == 'ready' and batch['runs'] >= batch['max_runs']:
        batch['status'] = 'limit_reached'
    save(state)
    return batch['status'] == 'ready'



def write_result(batch):
    Path('本次結果.json').write_text(json.dumps(batch, ensure_ascii=False, indent=2), encoding='utf-8')
    print('輪次：', batch['round'], '/', batch['max_rounds'],
          '本輪已處理：', batch['index'], '累計：', batch['total_processed'], '狀態：', batch['status'])
    print('累計跳過：', batch.get('total_skipped', 0), '（已處理筆數包含跳過，不等於成功送出）')
    if batch.get('pause_reason'):
        print('暫停原因：', batch['pause_reason'])
    print('執行時段：全天；保留 STOP、每輪上限與總輪數。')


def inputs_for(batch_id, batch):
    return {'mode': 'execute', 'batch_id': batch_id,
            'start_row': str(batch['start']), 'end_row': str(batch['end']),
            'max_retries': str(batch['max_retries']), 'max_runs': str(batch['max_runs']),
            'max_rounds': str(batch['max_rounds']), 'expected_step': str(batch['step']),
            'expected_date': ''}


# 僅針對人工確認取消失敗的工作；不要加入正常排隊工作。
KNOWN_STUCK_RUN_IDS = frozenset({'47899785007'})
STUCK_QUEUE_MIN_SECONDS = 30 * 60


def known_stuck_queue(store, run):
    """只略過指定且長時間 queued 的紀錄；查詢失敗則保守阻擋。"""
    run_id = str(run['id'])
    if run_id not in KNOWN_STUCK_RUN_IDS or run.get('status') != 'queued':
        return False
    try:
        fresh = store.request('GET', '/actions/runs/' + run_id)
        if fresh.get('status') != 'queued':
            return False
        created = datetime.fromisoformat(fresh['created_at'].replace('Z', '+00:00'))
        if created.tzinfo is None:
            return False
        age = (datetime.now(timezone.utc) - created).total_seconds()
        if age < STUCK_QUEUE_MIN_SECONDS:
            return False
    except Exception as exc:
        schedule_message('異常排隊複查失敗，保留阻擋：', run_id, type(exc).__name__)
        return False
    schedule_message('略過已人工確認的異常排隊紀錄：', run_id,
                     '已排隊約', round(age / 3600, 1), '小時。')
    schedule_message('仍保留單工限制；若新工作也卡在排隊，需 GitHub Support 清除平台阻塞。')
    return True


def recover_queued_run(store, run):
    """回傳 True 僅表示已確認結束；取消受理本身不算完成。"""
    run_id = str(run['id'])
    path = '/actions/runs/' + run_id
    try:
        fresh = store.request('GET', path)
        if fresh.get('status') == 'completed':
            return True
        if fresh.get('status') != 'queued':
            return False
        # 僅處理可辨識的 worker；未知舊工作保守保留。
        if not fresh.get('display_title', '').startswith('worker |'):
            schedule_message('未辨識的工作，不自動取消：', run_id)
            return False
        # 重跑工作沿用原 created_at，不能拿原日期當本次排隊起點。
        if fresh.get('run_attempt', 1) != 1:
            schedule_message('重跑工作需人工檢查排隊時間：', run_id)
            return False
        created = datetime.fromisoformat(fresh['created_at'].replace('Z', '+00:00'))
        if created.tzinfo is None:
            return False
        age = (datetime.now(timezone.utc) - created).total_seconds()
        if age < STUCK_QUEUE_MIN_SECONDS:
            return False
        schedule_message('工作排隊超過 30 分鐘，開始取消檢查：', run_id)
        for action in ('cancel', 'force-cancel'):
            store.check_stop()
            fresh = store.request('GET', path)
            if fresh.get('status') == 'completed':
                return True
            if fresh.get('status') != 'queued':
                schedule_message('狀態已改變，不再取消：', run_id, fresh.get('status'))
                return False
            try:
                store.request('POST', path + '/' + action)
                schedule_message('已送出取消要求：', run_id, action)
            except urllib.error.HTTPError as exc:
                schedule_message('取消 API 回應：', run_id, action, 'HTTP', exc.code)
                if exc.code not in (409, 500, 502, 503, 504):
                    return False
            # API 受理後等 5 秒再次確認；未確認結束不補開。
            time.sleep(5)
            fresh = store.request('GET', path)
            if fresh.get('status') == 'completed':
                schedule_message('已確認工作結束，可檢查接續：', run_id)
                return True
            if fresh.get('status') != 'queued':
                return False
        schedule_message('仍無法解除排隊，暫不補開；需人工／GitHub 協助：', run_id)
    except StopRequested:
        raise
    except Exception as exc:
        schedule_message('排隊恢復檢查失敗，保留阻擋：', run_id, type(exc).__name__)
    return False


def worker_active(store):
    """先收集再取消，避免取消改變分頁而漏查其他工作。"""
    candidates = {}
    for status in ('in_progress', 'waiting', 'pending', 'requested', 'queued'):
        page = 1
        while True:
            query = urllib.parse.urlencode({'status': status, 'per_page': 100, 'page': page})
            result = store.request('GET', '/actions/workflows/' + WORKFLOW_FILE + '/runs?' + query)
            runs = result['workflow_runs']
            for run in runs:
                if str(run['id']) == os.environ.get('GITHUB_RUN_ID'):
                    continue
                if run.get('display_title', '').startswith(('watchdog |', 'inspect |')):
                    continue
                candidates[str(run['id'])] = run
            if len(runs) < 100:
                break
            page += 1
    # 有執行中或其他等待狀態時，不處理後方正常排隊工作。
    for run in candidates.values():
        if run['status'] != 'queued':
            schedule_message('已有執行或等待工作：', run['id'], run['status'])
            return True
    # 每次檢查最多處理 3 筆，避免大量異常造成 watchdog 超時。
    handled = 0
    for run in candidates.values():
        if known_stuck_queue(store, run):
            continue
        if handled >= 3:
            schedule_message('本次排隊檢查已達上限，下次繼續。')
            return True
        handled += 1
        if recover_queued_run(store, run):
            continue
        schedule_message('接續工作尚未結束，不重複啟動：', run['id'])
        return True
    return False


def schedule_message(*parts):
    text = ' '.join(str(part) for part in parts)
    print(text, flush=True)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as stream:
            stream.write(text + '\n\n')


def show_today_plan(batch_id, batch, clock):
    schedule_message('批次：', batch_id)
    schedule_message('目前台灣時間：', clock.isoformat(timespec='seconds'))
    schedule_message('執行時段：全天，無每日開始／停止時間限制。')
    schedule_message('仍遵守 STOP、批次停止狀態、每輪上限與總輪數。')


def watchdog(store, state):
    """只喚醒既有批次，不操作網站、不修改進度。"""
    clock = local_now()
    active = state.get('daily_schedule', {})
    if not active.get('enabled'):
        schedule_message('備援檢查：沒有啟用中的每日排程。')
        return
    batch_id = active['batch_id']
    batch = state['batches'][batch_id]
    show_today_plan(batch_id, batch, clock)
    if batch['status'] not in ('ready', 'waiting_window', 'complete', 'limit_reached',
                                'in_flight', 'operation_uncertain', 'ip_lookup_failed', 'retry_limit'):
        schedule_message('備援檢查：不自動啟動此狀態：', batch['status'])
        return
    store.check_stop()
    if worker_active(store):
        schedule_message('備援檢查：接續工作仍在，不重複啟動。')
        return
    # 取消檢查期間進度或 STOP 可能改變，接續前重新讀取。
    state = store.load()
    active = state.get('daily_schedule', {})
    if not active.get('enabled') or active.get('batch_id') != batch_id:
        schedule_message('排程已停用或切換批次，本次不接續。')
        return
    batch = state['batches'][batch_id]
    if batch['status'] not in ('ready', 'waiting_window', 'complete', 'limit_reached',
                              'in_flight', 'operation_uncertain', 'ip_lookup_failed', 'retry_limit'):
        schedule_message('批次狀態已改變，不接續：', batch['status'])
        return
    store.check_stop()
    inputs = inputs_for(batch_id, batch)
    inputs.update(mode='resume')
    store.dispatch(inputs)
    schedule_message('備援檢查：已要求沿用批次', batch_id, '的原進度續跑。')


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('請透過 GitHub Actions 執行。')
    scheduled = os.environ.get('GITHUB_EVENT_NAME') == 'schedule'
    mode = 'schedule' if scheduled else os.environ.get('MODE', 'check_ip')
    if mode not in ('check_ip', 'execute', 'execute_now', 'status', 'schedule', 'resume', 'watchdog'):
        raise ValueError('未知模式')
    store = GitHubStore()
    print('執行模式：', mode, '工作：', os.environ.get('GITHUB_RUN_ID', ''))
    state = store.load()
    if scheduled or mode == 'watchdog':
        watchdog(store, state)
        return
    state['used_ips'] = sorted(set(state['used_ips']) | legacy_ips('送出紀錄.csv'))
    if mode == 'status':
        batch_id = os.environ.get('BATCH_ID', '').strip() or state.get('daily_schedule', {}).get('batch_id')
        batch = state['batches'].get(batch_id)
        print('每日排程設定：', state.get('daily_schedule', {}))
        if batch is None:
            print('找不到指定批次，請確認 batch_id。')
            return
        print('批次：', batch_id)
        write_result(batch)
        print('原設定：', {k: batch.get(k) for k in ('start', 'end', 'max_retries', 'max_runs', 'max_rounds')})
        if batch['status'] != 'all_rounds_complete':
            print('下一筆 Excel 列號：', batch['start'] + batch['index'])
        try:
            store.check_stop()
            print('STOP 檔案：不存在')
        except StopRequested:
            print('STOP 檔案：存在，會阻止送出')
        print('僅檢視：未操作網站、未更改進度、未接續下一個 Action。')
        return
    if mode == 'check_ip':
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                ip = lookup_ip(browser.new_page())
                print('出口 IP：', ip, '歷史重複：', ip in state['used_ips'])
                print('僅查 IP，不登記排程、不操作網站。')
            finally:
                browser.close()
        return
    if '請填入' in TARGET_URL or not TARGET_URL.startswith('https://'):
        raise ValueError('請先設定 TARGET_URL Secret（HTTPS 網址）。')
    expected = os.environ.get('EXPECTED_STEP', '').strip() if not scheduled else ''
    continuation = bool(expected)
    resuming = mode == 'resume'
    if resuming and not continuation:
        raise ValueError('resume 僅供自動備援使用，必須附帶原進度與日期。')
    if mode == 'execute_now' and (continuation or os.environ.get('EXPECTED_DATE', '').strip()):
        raise ValueError('立即續跑請將 expected_step 與 expected_date 留空。')
    registration = not scheduled and not continuation
    if registration:
        batch_id = os.environ.get('BATCH_ID', '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', batch_id):
            raise ValueError('批次名稱只能含英數字、底線、連字號，1–64 字。')
        start = int(os.environ.get('START_ROW') or '2')
        end = int(os.environ.get('END_ROW') or '0')
        retries = int(os.environ.get('MAX_RETRIES') or '5')
        max_runs = int(os.environ.get('MAX_RUNS') or '100')
        rounds = int(os.environ.get('MAX_ROUNDS') or '1')
        if start < 2 or (end and end < start) or not 0 <= retries <= 20 or not 1 <= max_runs <= 5000 or not 1 <= rounds <= 100:
            raise ValueError('列號／上限／輪數設定不正確。')
        rows = read_data(start, end)
        if not rows:
            raise ValueError('選定範圍沒有資料。')
        config = dict(start=start, end=end, max_retries=retries, max_runs=max_runs, max_rounds=rounds,
                      fingerprint=hashlib.sha256(json.dumps([TARGET_URL, SHEET_NAME, rows], ensure_ascii=False).encode()).hexdigest())
        batch = state['batches'].get(batch_id)
        if batch is None:
            if mode == 'execute_now':
                raise ValueError('立即續跑僅適用已登記批次；請填原批次名稱，避免從頭重做。')
            batch = dict(config, round=1, total_processed=0, index=0, runs=0, retries=0, step=0, status='ready', events=[])
            state['batches'][batch_id] = batch
        elif any(batch.get(k) != v for k, v in config.items()):
            raise RuntimeError('批次設定／資料不同。延續循環版請沿用原參數；舊版無輪數批次不自動轉換。')
        active = state.get('daily_schedule', {})
        if active.get('enabled') and active.get('batch_id') != batch_id:
            raise RuntimeError('已有其他每日排程。先將 state.json 的 daily_schedule.enabled 改為 false，再登記新批次。')
        store.check_stop()
        if batch['status'] == 'stopped':
            batch['status'] = 'ready'
        if batch['status'] not in ('ready', 'waiting_window', 'complete', 'limit_reached', 'all_rounds_complete', 'in_flight', 'operation_uncertain', 'ip_lookup_failed', 'retry_limit'):
            raise RuntimeError('批次需人工核對：' + batch['status'])
        state['daily_schedule'] = {'batch_id': batch_id, 'enabled': batch['status'] != 'all_rounds_complete'}
        store.save(state)
    else:
        active = state.get('daily_schedule', {})
        if not active.get('enabled'):
            print('沒有啟用中的每日排程。')
            return
        batch_id = active['batch_id']
        batch = state['batches'][batch_id]
        if continuation:
            if os.environ.get('BATCH_ID') != batch_id or int(expected) != batch['step']:
                print('過期或不同批次的接續工作，略過。')
                return
        rows = read_data(batch['start'], batch['end'])
        fingerprint = hashlib.sha256(json.dumps([TARGET_URL, SHEET_NAME, rows], ensure_ascii=False).encode()).hexdigest()
        if not rows or fingerprint != batch['fingerprint']:
            raise RuntimeError('資料／網址／工作表已改變，停止自動續跑，請還原。')
    try:
        store.check_stop()
    except StopRequested:
        if batch['status'] in ('ready', 'waiting_window'):
            batch['status'] = 'stopped'
            store.save(state)
        write_result(batch)
        print('手動停止開關生效。')
        return
    if batch['status'] in ('in_flight', 'operation_uncertain', 'ip_lookup_failed', 'retry_limit'):
        previous_status = batch['status']
        skip_current(batch, rows, '恢復中斷批次，原狀態：' + previous_status)
        store.save(state)
    if batch['status'] in ('complete', 'limit_reached'):
        advance_round(batch)
        store.save(state)
    if batch['status'] == 'all_rounds_complete':
        state['daily_schedule']['enabled'] = False
        store.save(state)
        write_result(batch)
        return
    if batch['status'] not in ('ready', 'waiting_window'):
        write_result(batch)
        print('不自動恢復需要人工核對或手動暫停的批次。')
        return
    print('全天執行模式：沿用原批次進度。')
    def guard():
        store.check_stop()
    try:
        guard()
    except SchedulePause as exc:
        batch['pause_reason'] = str(exc)
        batch['status'] = 'waiting_window'
        store.save(state)
        write_result(batch)
        return
    except StopRequested:
        batch['status'] = 'stopped'
        store.save(state)
        write_result(batch)
        return
    if batch['status'] == 'waiting_window':
        batch['status'] = 'ready'
    batch.pop('pause_reason', None)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            def operate(row):
                try:
                    apply_row(page, row, guard)
                    batch.setdefault('daily', {})['submitted'] = True
                except StopRequested:
                    raise
                except Exception:
                    report_page(page, row[0])
                    raise
            more = process_attempt(state, batch, rows, lambda: lookup_ip(page), operate, store.save)
        finally:
            browser.close()
    if batch['status'] in ('complete', 'limit_reached'):
        more = advance_round(batch)
        store.save(state)
    if batch['status'] == 'all_rounds_complete':
        state['daily_schedule']['enabled'] = False
        store.save(state)
    write_result(batch)
    if more:
        time.sleep(3)
        try:
            guard()
        except SchedulePause as exc:
            batch['pause_reason'] = str(exc)
            batch['status'] = 'waiting_window'
            store.save(state)
            write_result(batch)
            return
        except StopRequested:
            batch['status'] = 'stopped'
            store.save(state)
            write_result(batch)
            return
        store.dispatch(inputs_for(batch_id, batch))
        print('已要求下一個工作接續。')
    elif batch['status'] not in ('all_rounds_complete', 'stopped', 'waiting_window'):
        raise RuntimeError('批次已暫停：' + batch['status'])


if __name__ == '__main__':
    try:
        main()
    except StopRequested as exc:
        print(str(exc))
