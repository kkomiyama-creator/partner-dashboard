# -*- coding: utf-8 -*-
"""GitHub Actions用の5分おき自動更新スクリプト(2026-08-20新設)。

小宮山さんのローカルセッション(Claude Codeアプリ)に依存しない、本当の意味での無人自動更新を
実現するために作成。Claude Codeのスケジュールタスク機能が実際には発火しないバグを踏まえ、
GitHub Actionsのcronで完全に独立して動かす。

対象は data/partner_dashboard_latest.html (パートナー実績ダッシュボード) のみ。
Cyzen 営業実績ダッシュボード(dashboard.html)側は対象外(スポット台帳・行動履歴などブラウザ
手動エクスポート依存のデータが多く、API化されていないため)。

スポット作成数・ルート自動記録数(稼働人員数の別指標)・対面率は、このCI版では意図的に省略する
(--spot-csv/--route-history-jsonを渡さない)。理由: これらはブラウザ手動エクスポート由来の
静的スナップショットで、5分おき自動化の対象外にしても実害が小さい一方、CIにこれらの大きい
バイナリ的データを持ち込むと運用が複雑になるため。この2指標はローカルの
refresh_shodan_and_dashboards.py(引き続きこちらが正)を小宮山さんが手動/セッション内で
実行した時だけ埋まる。

使い方: python3 ci_refresh.py
"""
import datetime
import json
import os
import subprocess
import sys

AUTOMATION_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(AUTOMATION_DIR)
DATA_DIR = os.path.join(AUTOMATION_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

sys.path.insert(0, AUTOMATION_DIR)


def jst_now():
    return datetime.datetime.utcnow() + datetime.timedelta(hours=9)


def in_business_window(now):
    # 水木金土日7:00-23:59 JST のみ実行する(2026-10-18: 土日夜の商談・成約報告が20時以降にも
    # 入るため、20:59打ち切りを23:59まで拡張。従来は日曜21時以降に一切更新されなかった)(パートナー稼働日=月・火休みに合わせる。
    # 2026-09-13 小宮山さん承認: 従来の「平日のみ」判定だと稼働日である土日に
    # 一切更新されなくなるため、パートナーの実際の稼働日基準に修正)。
    return now.weekday() not in (0, 1) and 7 <= now.hour <= 23


def run(cmd, cwd=None):
    print("+", " ".join(cmd))
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    print(r.stdout[-3000:])
    if r.returncode != 0:
        print(r.stderr[-3000:], file=sys.stderr)
        raise SystemExit(f"failed: {' '.join(cmd)}")


def apply_closing_supplement(closing_csv):
    """獲得報告データ(Googleフォーム回答シート)に未入力の獲得報告を、Cyzen「クローザー：獲得（成約）」報告
    を根拠にした補完行(data/closing_supplement.csv・人手管理)で補う(2026-10-08追加)。
    シート側に同じお客様名(空白除去)の行が既にあれば重複追加しない(後からクローザーがフォーム入力しても二重計上しない)。"""
    import csv
    sup_path = os.path.join(DATA_DIR, "closing_supplement.csv")
    if not os.path.exists(sup_path) or not os.path.exists(closing_csv):
        return
    norm = lambda x: "".join((x or "").split()).replace("様", "")
    with open(closing_csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return
    # 除外行(data/closing_exclude.csv): 未成約のまま入力された行など、Cyzen報告を正として外す行
    ex_path = os.path.join(DATA_DIR, "closing_exclude.csv")
    if os.path.exists(ex_path):
        with open(ex_path, encoding="utf-8-sig", newline="") as f:
            ex = {(norm(r[0]), r[1].strip()) for r in list(csv.reader(f))[1:] if len(r) >= 2}
        kept = [rows[0]] + [r for r in rows[1:] if not (r and (norm(r[0]), r[8].strip()) in ex)]
        if len(kept) != len(rows):
            print(f"closing除外行を{len(rows) - len(kept)}件除外")
            rows = kept
            with open(closing_csv, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows(rows)
    existing = {norm(r[0]) for r in rows[1:] if r}
    with open(sup_path, encoding="utf-8-sig", newline="") as f:
        sup = list(csv.reader(f))[1:]
    add = [r for r in sup if r and norm(r[0]) not in existing]
    if not add:
        return
    width = len(rows[0])
    with open(closing_csv, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        for r in add:
            w.writerow((r + [""] * width)[:width])
    print(f"closing補完行を{len(add)}件追加: " + ", ".join(r[0] for r in add))


def kakuho_is_stale(path, hours=3):
    """通過案件JSONの生成時刻(JST)が hours 以上前、または読めなければ True。"""
    try:
        with open(path, encoding="utf-8") as f:
            made = datetime.datetime.strptime(json.load(f)["generated"], "%Y-%m-%d %H:%M")
    except (OSError, ValueError, KeyError):
        return True
    now = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
    return now - made >= datetime.timedelta(hours=hours)


def month_add(d, delta):
    y, m = d.year, d.month + delta
    while m < 1:
        m += 12
        y -= 1
    while m > 12:
        m -= 12
        y += 1
    return datetime.date(y, m, 1)


def main():
    now = jst_now()
    print(f"JST now: {now.isoformat()}")
    # 2026-09-01追加: 法人開拓・折衝ログのGoogleフォーム送信時、Apps Scriptが即座に
    # workflow_dispatchでこのパイプラインを起動する仕組みを追加した(数分おきのschedule
    # 発火を待たずに反映するため)。schedule(5分おきの自動実行)は引き続きパートナー稼働日
    # (水木金土日)8-20時のみに絞るが、workflow_dispatch(Apps Scriptからの起動・小宮山さんの
    # 手動`gh workflow run`双方を含む)は「今すぐ反映してほしい」という明示的な意図なので、
    # 時間帯に関わらず実行する。
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    if event_name != "workflow_dispatch" and not in_business_window(now):
        print(f"パートナー稼働日(水木金土日)7-23時の対象時間外のためスキップします（トリガー: {event_name or '不明'}）。")
        return

    today = now.date()
    start = month_add(today, -1)
    end_month = month_add(today, 1)
    import calendar
    end = datetime.date(end_month.year, end_month.month,
                         calendar.monthrange(end_month.year, end_month.month)[1])

    shodan_json = os.path.join(DATA_DIR, "cyzen_shodan.json")
    attendance_csv = os.path.join(DATA_DIR, "attendance_merged.csv")
    clockout_csv = os.path.join(DATA_DIR, "clockout_merged.csv")

    print("--- build_shodan_api.py ---")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_shodan_api.py"),
         "--start", start.isoformat(), "--end", end.isoformat(), "--out", shodan_json])

    print("--- build_attendance_api.py ---")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_attendance_api.py"),
         "--start", start.isoformat(), "--end", today.isoformat(),
         "--attendance-out", attendance_csv, "--clockout-out", clockout_csv])

    # スポット台帳(2026-10-18追加): 当月分をAPIで取得し、スポット作成数・対面率・稼働人員数(スポット作成)に使う。
    # 失敗してもダッシュボード更新は止めない(その場合は従来通りスポット系が空欄になるだけ)。
    spot_csv = os.path.join(DATA_DIR, "spot_merged.csv")
    # 2026-12-02: 先月分の対面率・スポット作成数も月次ピッカーで見られるよう、前月初から取得する。
    month_start = start
    try:
        print("--- build_spots_api.py ---")
        run(["python3", os.path.join(AUTOMATION_DIR, "build_spots_api.py"),
             "--start", month_start.isoformat(), "--end", today.isoformat(), "--out", spot_csv])
    except SystemExit as e:
        print(f"スポット取得に失敗したためスキップします: {e}")
        spot_csv = None

    # アポ獲得報告の記載内容(2026-10-18追加): 傾向分析⑥・責任者会議ヒートマップ用。直近8日分を再取得して
    # 既存のautomation/data/apo_report_records.json(git管理・過去分を保持)にマージする。失敗しても止めない。
    apo_report_json = os.path.join(DATA_DIR, "apo_report_records.json")
    try:
        print("--- build_apo_report_content_api.py ---")
        # CIはindex.htmlしかコミットしないため、このjsonは毎回リポジトリの保存版から始まる。保存版の最終日の
        # 1日前から再取得して穴を作らない(保存版を新しく置き直すと取得範囲も自然に短くなる)。
        import json as _json
        _start = today - datetime.timedelta(days=8)
        try:
            with open(apo_report_json, encoding="utf-8") as _f:
                _last = max(r["date"] for r in _json.load(_f))
            _start = min(_start, datetime.date.fromisoformat(_last) - datetime.timedelta(days=1))
        except Exception:
            pass
        _start = max(_start, today - datetime.timedelta(days=60))
        run(["python3", os.path.join(AUTOMATION_DIR, "build_apo_report_content_api.py"),
             "--start", _start.isoformat(), "--end", today.isoformat(),
             "--out", apo_report_json])
    except SystemExit as e:
        print(f"アポ獲得報告の記載内容の取得に失敗したため前回分を使います: {e}")

    print("--- Google Sheets API (roster/closing/status/shift) ---")
    from gsheets_client_ci import fetch_all
    sheet_paths = fetch_all(DATA_DIR)
    apply_closing_supplement(sheet_paths["closing"])

    # ファネル月次推移(2026-10-18追加): hamakomiシートの「ファネルまとめ」を取得。build_dashboard.pyは
    # リポジトリ直下のdata/funnel_monthly.jsonを読む。取得に失敗しても前回分(git管理)が残る。
    try:
        print("--- fetch_funnel_monthly.py (CI版Sheets API) ---")
        import runpy
        import types
        import gsheets_client_ci as _g
        from googleapiclient.discovery import build as _build
        _svc = _build("sheets", "v4", credentials=_g.get_credentials())
        _shim = types.ModuleType("gsheets_client")
        _shim.fetch_sheet_rows = lambda sid, gid: _g.fetch_sheet_rows(_svc, sid, gid=gid)
        sys.modules["gsheets_client"] = _shim
        os.makedirs(os.path.join(REPO_DIR, "data"), exist_ok=True)
        _argv = sys.argv
        sys.argv = ["fetch_funnel_monthly.py", "--out", os.path.join(REPO_DIR, "data", "funnel_monthly.json")]
        try:
            runpy.run_path(os.path.join(AUTOMATION_DIR, "fetch_funnel_monthly.py"), run_name="__main__")
        finally:
            sys.argv = _argv
    except BaseException as e:  # SystemExit含む。ダッシュボード更新自体は止めない
        print(f"ファネル月次の取得に失敗したため前回分を使います: {e}")

    print("--- build_shift_status.py ---")
    shift_status_json = os.path.join(DATA_DIR, "shift_status.json")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_shift_status.py"),
         "--shift-csv", sheet_paths["shift"], "--attendance-csv", attendance_csv,
         "--clockout-csv", clockout_csv, "--today", today.isoformat(), "--out", shift_status_json])

    print("--- build_attendance_alert.py ---")
    attendance_alert_csv = os.path.join(DATA_DIR, "cyzen_dashboard_master.csv")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_attendance_alert.py"),
         "--clock-in-csv", attendance_csv, "--clock-out-csv", clockout_csv,
         "--now", now.strftime("%Y-%m-%d %H:%M:%S"), "--out", attendance_alert_csv]
        + (["--spot-csv", spot_csv, "--spot-start", month_start.isoformat(), "--spot-end", today.isoformat()] if spot_csv else []))

    print("--- build_tenure_api.py ---")
    tenure_json = os.path.join(DATA_DIR, "tenure.json")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_tenure_api.py"),
         "--as-of", today.isoformat(), "--out", tenure_json])

    # 新規・増員者の立ち上がり(2026-10-11追加)。登録日(tenure.json)×出勤打刻×アポ台帳×獲得報告データ。
    # CIの出勤打刻は前月頭からしか取れないので、7・8月分は固定の履歴CSV(newstarter_attendance_history.csv)を併用する。
    print("--- build_newstarter.py ---")
    newstarter_json = os.path.join(DATA_DIR, "newstarter.json")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_newstarter.py"),
         "--tenure-json", tenure_json, "--attendance-csv", attendance_csv,
         "--history-csv", os.path.join(DATA_DIR, "newstarter_attendance_history.csv"),
         "--roster-csv", sheet_paths["roster"], "--closing-csv", sheet_paths["closing"], "--out", newstarter_json])

    # 企業別の月次目標値(2026-08-31追加)。人手で編集する小さいファイルで、CIが生成するもの
    # ではない(automation/data/company_targets.json としてgit管理・毎回チェックアウトされる)。
    company_targets_json = os.path.join(AUTOMATION_DIR, "data", "company_targets.json")
    personal_targets_json = os.path.join(AUTOMATION_DIR, "data", "personal_targets.json")
    terakoya_targets_json = os.path.join(AUTOMATION_DIR, "data", "terakoya_targets.json")

    # 法人開拓・折衝ログ(2026-09-01追加)。gsheets_client_ci.fetch_allが取得したCSVを
    # build_houjin_crm.pyで会社別に集計する。除外リスト・名寄せエイリアスも人手編集ファイル
    # (company_targets.jsonと同じくgit管理・毎回チェックアウトされる)。
    print("--- build_houjin_crm.py ---")
    houjin_crm_json = os.path.join(DATA_DIR, "houjin_crm.json")
    run(["python3", os.path.join(AUTOMATION_DIR, "build_houjin_crm.py"),
         "--csv", sheet_paths["houjin_crm"],
         "--exclude-json", os.path.join(AUTOMATION_DIR, "data", "houjin_crm_exclude.json"),
         "--alias-json", os.path.join(AUTOMATION_DIR, "data", "houjin_company_alias.json"),
         "--today", today.isoformat(), "--out", houjin_crm_json])

    # 折衝ログの「対応済」チェックをダッシュボードから書き込むためのApps Script WebアプリURL
    # (2026-09-01追加)。company_targets.json等と同じく人手管理の小さいファイルで、CIが生成
    # するものではない。ファイルが無い/空なら未設定として扱い、ダッシュボード側のチェック操作は無効になる。
    houjin_writeback_url = None
    writeback_url_file = os.path.join(AUTOMATION_DIR, "data", "houjin_writeback_url.txt")
    if os.path.exists(writeback_url_file):
        with open(writeback_url_file) as f:
            houjin_writeback_url = f.read().strip() or None

    # 山中湖合宿(2026/09/14)前後比較(2026-09-23追加)。参加者名簿は人手管理の静的ファイル
    # (company_targets.json等と同じくgit管理・毎回チェックアウトされる。CIが生成するものではない)。
    camp_roster_json = os.path.join(AUTOMATION_DIR, "data", "camp_20260914_roster.json")

    # FF寺子屋（隔週アポインター向け研修）累計参加者名簿（2026-09-24追加）。camp_roster_jsonと同じく
    # 人手管理の静的ファイル（新しい回の参加者が確定したら追記して更新する。CIが生成するものではない）。
    terakoya_json = os.path.join(AUTOMATION_DIR, "data", "terakoya_roster.json")

    # 通過案件（kintone「アポ後確」完了×Cyzen）。トークンがある環境では最新を作り直し、無い/失敗時は
    # コミット済みの automation/data/kakuho_cases.json を使う（画面の「更新」時刻で鮮度が分かる）。
    kakuho_json = os.path.join(AUTOMATION_DIR, "data", "kakuho_cases.json")
    # 作り直しは数分かかるので、前回分が3時間以上古いときだけ行う（結果はworkflowがコミットする）。
    if os.environ.get("KINTONE_406_API_TOKEN") and kakuho_is_stale(kakuho_json):
        print("--- build_kakuho_cases.py ---")
        since = "2026-09-01"  # 9月分から（小宮山さん指示 2026-11-06）
        r = subprocess.run(["python3", os.path.join(AUTOMATION_DIR, "build_kakuho_cases.py"),
                            "--since", since, "--closing-csv", sheet_paths["closing"],
                            "--out", kakuho_json], capture_output=True, text=True)
        print(r.stdout[-800:])
        if r.returncode != 0:
            print("[kakuho] 通過案件の更新に失敗。前回分を使います:", r.stderr[-300:], file=sys.stderr)

    print("--- build_dashboard.py ---")
    out_html = os.path.join(DATA_DIR, "partner_dashboard_latest_raw.html")
    build_dashboard_cmd = ["python3", os.path.join(AUTOMATION_DIR, "build_dashboard.py"),
         "--roster-csv", sheet_paths["roster"], "--closing-csv", sheet_paths["closing"],
         "--status-csv", sheet_paths["status"], "--shift-status-json", shift_status_json,
         "--clockout-csv", clockout_csv, "--attendance-csv", attendance_csv,
         "--attendance-alert-csv", attendance_alert_csv, "--shodan-json", shodan_json,
         "--tenure-json", tenure_json, "--company-targets-json", company_targets_json,
         "--personal-targets-json", personal_targets_json,
         "--terakoya-targets-json", terakoya_targets_json,
         "--houjin-crm-json", houjin_crm_json,
         "--camp-roster-json", camp_roster_json,
         "--terakoya-json", terakoya_json,
         "--newstarter-json", newstarter_json,
         "--kakuho-json", kakuho_json,
         "--completion-dir", os.path.join(AUTOMATION_DIR, "data", "completion_data"),
         "--out", out_html]
    if spot_csv:
        build_dashboard_cmd += ["--spot-csv", spot_csv]
    if os.path.exists(apo_report_json):
        build_dashboard_cmd += ["--apo-report-json", apo_report_json]
    if houjin_writeback_url:
        build_dashboard_cmd += ["--houjin-writeback-url", houjin_writeback_url]
    # 着地見込みの毎日の記録（予定の状態・新旧の見込み）を定期更新のときだけ書き出す
    os.environ["FORECAST_WRITE_LEDGER"] = "1"
    run(build_dashboard_cmd, cwd=AUTOMATION_DIR)

    print("--- パスワードゲート付与 -> index.html ---")
    from deploy_gate import inject_gate
    index_path = os.path.join(REPO_DIR, "index.html")
    inject_gate(out_html, index_path)
    print(f"wrote {index_path}")

    # ワークフローの「git add index.html」と同じコミットに記録も載せる（ワークフロー自体は変更しない）
    if os.environ.get("GITHUB_ACTIONS") == "true":
        ledger_dir = os.path.join(AUTOMATION_DIR, "data", "forecast_ledger")
        if os.path.isdir(ledger_dir):
            subprocess.run(["git", "add", ledger_dir], cwd=REPO_DIR, check=False)


if __name__ == "__main__":
    main()
