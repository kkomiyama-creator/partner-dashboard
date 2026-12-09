#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日次パートナー実績ダッシュボード（HTML生成）。
自動取得可能なデータ（アポインター獲得履歴・獲得報告データ）のみを使い、月初〜当日で集計する。
KITONE(CO/キャンセル/否決)は現時点でMVPスコープ外（成約率の分母が粗い点に注意）。

使い方:
    python3 build_dashboard.py [--out /path/to/dashboard.html] [--downloads ~/Downloads]

--start/--end を省略すると「当月1日〜当日」を自動計算する。
標準出力に集計サマリー(JSON)を出す。
"""
import argparse
import html
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ranking_core import (aggregate, find_latest, aggregate_attendance, resolve_attendance_source,
                           prev_range, merge_diff, suggest_reinforcement, load_company_notes,
                           annotate_rankings, flag_attendance_mismatch,
                           aggregate_completion, aggregate_dow_hour, aggregate_apo_report_trends,
                           load_attendance_alert_master, augment_with_alert_master,
                           company_attendance_alert_counts, aggregate_visits, aggregate_closer_shodan)
from company_resolver import resolve_company, norm_name, master_by_company, canon_name
from build_declining_performers import build as build_declining_performers
from build_exec_weekly_csv import build as build_exec_weekly_raw
from build_workrate_apo_crosstab import build as build_workrate_crosstab_raw
from build_forecast import build_forecast, build_company_forecast, _prev_months, _days_in
from build_camp_analysis import build_camp_analysis
from build_terakoya_analysis import build_terakoya_analysis
import config

TEMPLATE = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>パートナー実績ダッシュボード</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{
  --navy:#0F1F3D; --ink:#0F1F3D; --blue:#1A56DB; --blue-light:#3B82F6; --blue-pale:#EFF4FF; --blue-border:#C7D7FD;
  --slate:#F8FAFF; --white:#FFFFFF; --text:#1E293B; --text-sub:#64748B; --text-xs:#94A3B8;
  --success:#059669; --success-bg:#ECFDF5; --warn:#D97706; --warn-bg:#FFFBEB;
  --danger:#DC2626; --danger-bg:#FEF2F2; --border:#E2E8F0;
  --radius:12px; --radius-sm:8px;
  --shadow:0 1px 3px rgba(15,31,61,.06), 0 4px 16px rgba(15,31,61,.09);
}
@media (prefers-color-scheme: dark){
  :root{
    --navy:#0B1730; --ink:#EAF0FF; --blue:#5B8CFF; --blue-light:#7AA2FF; --blue-pale:#152244; --blue-border:#25396B;
    --slate:#0B1220; --white:#121A2B; --text:#E7ECF7; --text-sub:#9FB0CE; --text-xs:#7488AC;
    --success:#34D399; --success-bg:#0E2A22; --warn:#FBBF24; --warn-bg:#332208;
    --danger:#F87171; --danger-bg:#33161A; --border:#22304C;
    --shadow:0 1px 3px rgba(0,0,0,.35), 0 4px 20px rgba(0,0,0,.4);
  }
}
:root[data-theme="dark"]{
  --navy:#0B1730; --ink:#EAF0FF; --blue:#5B8CFF; --blue-light:#7AA2FF; --blue-pale:#152244; --blue-border:#25396B;
  --slate:#0B1220; --white:#121A2B; --text:#E7ECF7; --text-sub:#9FB0CE; --text-xs:#7488AC;
  --success:#34D399; --success-bg:#0E2A22; --warn:#FBBF24; --warn-bg:#332208;
  --danger:#F87171; --danger-bg:#33161A; --border:#22304C;
}
:root[data-theme="light"]{
  --navy:#0F1F3D; --ink:#0F1F3D; --blue:#1A56DB; --blue-light:#3B82F6; --blue-pale:#EFF4FF; --blue-border:#C7D7FD;
  --slate:#F8FAFF; --white:#FFFFFF; --text:#1E293B; --text-sub:#64748B; --text-xs:#94A3B8;
  --success:#059669; --success-bg:#ECFDF5; --warn:#D97706; --warn-bg:#FFFBEB;
  --danger:#DC2626; --danger-bg:#FEF2F2; --border:#E2E8F0;
}
*{box-sizing:border-box;}
body{
  margin:0; background:var(--slate); color:var(--text);
  font-family:'Inter','Hiragino Sans','Yu Gothic UI',sans-serif;
  font-feature-settings:"tnum" 1; font-variant-numeric:tabular-nums;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:1180px; margin:0 auto; padding:28px 20px 64px;}
header.top{
  display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:12px;
  padding-bottom:18px; margin-bottom:22px; border-bottom:1px solid var(--border);
}
header.top h1{font-size:21px; font-weight:800; color:var(--ink); margin:0; letter-spacing:.01em;}
header.top .meta{font-size:12.5px; color:var(--text-sub); text-align:right; line-height:1.6;}
header.top .meta b{color:var(--text);}

.tiles{display:grid; grid-template-columns:repeat(7,1fr); gap:14px; margin-bottom:26px;}
@media (max-width:1300px){ .tiles{grid-template-columns:repeat(4,1fr);} }
@media (max-width:980px){ .tiles{grid-template-columns:repeat(3,1fr);} }
@media (max-width:760px){ .tiles{grid-template-columns:repeat(2,1fr);} }
.tile{
  background:var(--white); border:1px solid var(--border); border-radius:var(--radius);
  padding:16px 18px; box-shadow:var(--shadow); position:relative; overflow:hidden;
  transition:transform .15s, box-shadow .15s;
}
.tile::before{content:''; position:absolute; top:0; left:0; right:0; height:3px; background:var(--blue);}
.tile.t-warn::before{background:var(--warn);}
.tile.t-danger::before{background:var(--danger);}
.tile.t-success::before{background:var(--success);}
.tile .label{font-size:11.5px; color:var(--text-sub); font-weight:600; letter-spacing:.03em; text-transform:uppercase;}
.tile .value{font-size:26px; font-weight:800; color:var(--ink); margin-top:6px; letter-spacing:-.01em;}
.tile .unit{font-size:13px; font-weight:600; color:var(--text-sub); margin-left:3px;}
.tile .sub{font-size:11.5px; color:var(--text-xs); margin-top:4px;}
.tile .seisplit{display:flex; flex-direction:column; gap:3px; margin-top:6px;}
.tile .seisplit .row{display:flex; align-items:baseline; gap:8px; font-size:24px; font-weight:800; color:var(--ink); letter-spacing:-.01em; line-height:1.15;}
.tile .seisplit .row .k{font-size:12px; font-weight:700; color:var(--text-sub); letter-spacing:0; min-width:4.6em;}
.tile .seisplit .row .unit{font-size:13px; font-weight:600; color:var(--text-sub); margin-left:0;}
.tile.clickable{cursor:pointer;}
.tile.clickable:hover{box-shadow:0 4px 20px rgba(15,31,61,.13); transform:translateY(-2px);}

/* ============================================================
   BIコンポーネント用スタイル（2026-08-11・小宮山さんとの検討を経て「ロードマップ風ファネル
   （丸ノード＋点線の道＋各地点に実数バッジ）」＋「稼働人員数のみ人型ピクトグラム」の方向で確定）
   参照: dashboard.html の .quad-label（散布図の隅ラベル）は踏襲。ファネルは道のり表現に刷新。
   ============================================================ */
.bi-journey{display:flex; align-items:flex-start; padding:6px 0 0;}
.bi-journey-step{flex:0 0 auto; width:74px; display:flex; flex-direction:column; align-items:center; gap:2px;}
.bi-journey-node{
  width:50px; height:50px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  font-size:21px; color:#fff; box-shadow:0 0 0 4px var(--white); transition:transform .15s;
}
.bi-journey-node:hover{transform:scale(1.06);}
.bi-journey-num{font-size:17px; font-weight:900; color:var(--ink); margin-top:7px; letter-spacing:-.02em;}
.bi-journey-name{font-size:11px; color:var(--text-sub); font-weight:600;}
.bi-journey-link{flex:1; min-width:28px; display:flex; flex-direction:column; align-items:center; padding-top:25px;}
.bi-journey-track{
  width:100%; height:2px;
  background-image:linear-gradient(to right, var(--border-strong) 55%, transparent 0%);
  background-size:8px 2px; background-repeat:repeat-x;
}
.bi-journey-cvr{
  margin-top:-11px; font-size:10px; font-weight:700; color:var(--blue); background:var(--white);
  border:1px solid var(--blue-border); border-radius:20px; padding:2px 8px; white-space:nowrap;
}
.bi-journey-cvr.bad{color:var(--danger); border-color:#FECACA;}
.bi-progress-bar{height:6px; border-radius:3px; background:var(--border); overflow:hidden;}
.bi-progress-fill{height:100%; border-radius:3px; background:var(--blue);}
.bi-progress-fill.success{background:var(--success);}
.bi-progress-fill.warn{background:var(--warn);}
.bi-progress-fill.danger{background:var(--danger);}
.bi-quad-label{font-size:9px; font-weight:700; fill:var(--text-xs);}
.bi-pictogram{display:flex; align-items:center; gap:1px; margin-top:6px; flex-wrap:wrap;}
.bi-pictogram-icon{font-size:13px; line-height:1;}
.bi-pictogram-note{font-size:9.5px; color:var(--text-xs); margin-left:4px;}

.kpi-gauge-row{display:flex; gap:28px; flex-wrap:wrap; justify-content:flex-start;}
.kpi-gauge{display:flex; flex-direction:column; align-items:center; gap:6px; min-width:132px;}
.kpi-gauge.clickable{cursor:pointer; border-radius:var(--radius-sm); padding:6px; transition:background-color .12s;}
.kpi-gauge.clickable:hover{background:var(--border);}
.kpi-gauge-label{font-size:12px; font-weight:700; color:var(--text-sub);}
.kpi-gauge-target{font-size:11.5px; color:var(--text-xs); font-weight:600;}
@media (max-width:640px){
  .kpi-gauge-row{gap:16px; justify-content:space-around;}
  .kpi-gauge{min-width:104px;}
  .kpi-gauge svg{width:104px; height:104px;}
}

.tabbar{display:flex; align-items:flex-end; justify-content:space-between; gap:12px; margin-bottom:14px; border-bottom:1px solid var(--border); flex-wrap:wrap;}
.tabs{
  display:flex; gap:6px; flex-wrap:nowrap; overflow-x:auto; overflow-y:hidden; -webkit-overflow-scrolling:touch;
  scrollbar-width:thin; padding-bottom:2px; max-width:100%;
}
.tab{
  display:flex; align-items:center; gap:5px; flex:none; white-space:nowrap;
  padding:8px 14px; font-size:13px; font-weight:600; color:var(--text-sub); cursor:pointer;
  border:1px solid transparent; border-radius:999px; background:transparent;
  user-select:none; transition:color .12s, background-color .12s, border-color .12s;
}
.tab .tab-ico{font-size:14px; line-height:1;}
.tab:hover{color:var(--text); background:var(--border);}
.tab.active{color:var(--blue); background:var(--blue-pale); border-color:var(--blue-border);}
.printbtn{
  display:flex; align-items:center; gap:6px; margin-bottom:8px; padding:7px 13px;
  font-size:12.5px; font-weight:700; color:var(--blue); background:var(--blue-pale);
  border:1px solid var(--blue-border); border-radius:999px; cursor:pointer; white-space:nowrap;
  font-family:inherit; transition:filter .12s;
}
.printbtn:hover{filter:brightness(0.96);}
.printbtn svg{width:13px; height:13px; flex:none;}
.actionbar{display:flex; gap:8px; margin-bottom:8px;}
.csvbtn{
  display:flex; align-items:center; gap:6px; padding:7px 13px;
  font-size:12.5px; font-weight:700; color:var(--success); background:var(--success-bg);
  border:1px solid var(--success); border-radius:999px; cursor:pointer; white-space:nowrap;
  font-family:inherit; transition:filter .12s;
}
.csvbtn:hover{filter:brightness(0.96);}
.csvbtn svg{width:13px; height:13px; flex:none;}
.csvbtn:disabled{opacity:.5; cursor:default;}

tbody tr.clickable{cursor:pointer;}
tbody tr.clickable:hover{background:var(--blue-pale);}

.modal-overlay{
  display:none; position:fixed; inset:0; background:rgba(15,23,42,.45);
  align-items:center; justify-content:center; z-index:100; padding:24px;
}
.modal-overlay.show{display:flex;}
.modal-box{
  background:var(--white); border-radius:var(--radius); box-shadow:var(--shadow);
  max-width:720px; width:100%; max-height:80vh; display:flex; flex-direction:column; overflow:hidden;
}
.modal-header{
  display:flex; align-items:center; justify-content:space-between; gap:12px;
  padding:16px 20px; border-bottom:1px solid var(--border);
}
.modal-title{font-size:15px; font-weight:800; color:var(--ink);}
.modal-sub{font-size:11.5px; color:var(--text-sub); margin-top:2px; font-weight:400;}
.modal-close{
  border:none; background:none; font-size:16px; color:var(--text-sub); cursor:pointer;
  width:28px; height:28px; border-radius:8px; flex:none;
}
.modal-close:hover{background:var(--blue-pale); color:var(--text);}
.modal-body{overflow:auto; padding:0;}

.panel{display:none;}
.panel.active{display:block;}

.card{
  background:var(--white); border:1px solid var(--border); border-radius:var(--radius);
  box-shadow:var(--shadow); overflow:hidden;
}
.tablewrap{overflow-x:auto;}
table{width:100%; border-collapse:collapse; font-size:13px; min-width:560px;}
thead th{
  background:var(--blue-pale); color:var(--ink); font-weight:700; font-size:11.5px;
  text-align:left; padding:10px 14px; white-space:nowrap; letter-spacing:.02em;
  border-bottom:1px solid var(--blue-border); cursor:pointer; position:sticky; top:0;
}
thead th.num, td.num{text-align:right;}
thead th .arrow{opacity:.35; font-size:10px; margin-left:3px;}
thead th.sorted .arrow{opacity:1; color:var(--blue);}
tbody td{padding:9px 14px; border-bottom:1px solid var(--border); white-space:nowrap;}
tbody tr:last-child td{border-bottom:none;}
tbody tr:hover{background:var(--blue-pale);}
tbody tr.direct{background:var(--warn-bg);}
tbody tr.direct:hover{background:var(--warn-bg);}
/* 企業別ランキングの行の塗り分け（青=好調／黄=要注意／赤=要テコ入れ・2026-10-05追加）。直販行の黄色より優先する */
/* 半透明の色にして、ライト・ダークどちらの背景でも文字（既定の文字色）が読めるようにする */
tbody tr.sig-blue, tbody tr.direct.sig-blue{background:rgba(37,99,235,.16);}
tbody tr.sig-yellow, tbody tr.direct.sig-yellow{background:rgba(234,179,8,.24);}
tbody tr.sig-red, tbody tr.direct.sig-red{background:rgba(220,38,38,.18);}
tbody tr.sig-blue:hover{background:rgba(37,99,235,.28);}
tbody tr.sig-yellow:hover{background:rgba(234,179,8,.38);}
tbody tr.sig-red:hover{background:rgba(220,38,38,.3);}
td.rank{color:var(--text-sub); font-weight:700; width:40px;}
td.name{font-weight:600; color:var(--text);}
td.company{color:var(--text-sub);}
.pill{
  display:inline-block; padding:2px 9px; border-radius:999px; font-size:11px; font-weight:700;
}
.pill.good{background:var(--success-bg); color:var(--success);}
.pill.mid{background:var(--warn-bg); color:var(--warn);}
.pill.low{background:var(--danger-bg); color:var(--danger);}
.pill.flat{background:var(--border); color:var(--text-sub);}
.personal-kpi-rate{font-size:.9em; font-weight:700; margin-inline-start:3px;}
.personal-kpi-rate[data-signal="blue"]{color:#1e40af; background:#dbeafe;}
.personal-kpi-rate[data-signal="yellow"]{color:#92400e; background:#fef3c7;}
.personal-kpi-rate[data-signal="red"]{color:#991b1b; background:#fee2e2;}
.personal-kpi-rate[data-signal]:not([data-signal=""]){padding:1px 3px; border-radius:4px;}
.personal-kpi-target{color:var(--text-sub);}
.personal-kpi-cumulative{display:block; font-size:.85em; color:var(--text-sub);}
.personal-kpi-note{margin-bottom:6px;}
.personal-kpi-summary{margin:12px 14px; border:1px solid var(--border); border-radius:var(--radius-sm); overflow:hidden;}
.personal-kpi-summary h3{font-size:14px; margin:10px 12px 2px;}
.personal-kpi-summary .note{margin:0 12px 8px;}
.personal-kpi-summary table{min-width:0;}
.personal-kpi-summary th{cursor:default; position:static;}
.personal-kpi-no-answer{margin:12px 14px;}
.pill.candidate{background:transparent; color:var(--warn); border:1px dashed var(--warn);}
.pill.interview{background:transparent; color:var(--blue); border:1px dashed var(--blue);}
.pill.mismatch{background:var(--danger-bg); color:var(--danger); border:1px solid var(--danger);}
.pill.attendance-abandoned{background:var(--danger-bg); color:var(--danger); border:1px solid var(--danger);}
.pill.attendance-noclock{background:var(--border); color:var(--text-sub);}
.pill.attendance-ok{background:var(--success-bg); color:var(--success);}
tbody tr.houjin-overdue{background:var(--danger-bg);}
tbody tr.houjin-overdue:hover{background:var(--danger-bg);}
tbody tr.houjin-due-soon{background:var(--warn-bg);}
tbody tr.houjin-due-soon:hover{background:var(--warn-bg);}
.attfilter{
  font-family:inherit; font-size:12.5px; padding:6px 10px; border-radius:8px;
  border:1px solid var(--border); background:var(--white); color:var(--text); cursor:pointer;
}
.attfilter-bar{display:flex; align-items:center; gap:8px; margin-bottom:10px; font-size:12px; color:var(--text-sub);}
#personalCompanyFilter{min-width:0; max-width:100%;}
.reason-text{font-size:10.5px; color:var(--text-sub); margin-top:3px; max-width:230px; white-space:normal; line-height:1.4;}
.day-picker{
  font-family:inherit; font-size:12.5px; padding:6px 10px; border-radius:999px;
  border:1px solid var(--border); background:var(--white); color:var(--text); cursor:pointer;
}
.delta-up{color:var(--success); font-weight:700;}
.delta-down{color:var(--danger); font-weight:700;}
.hide-diff .diffcol{display:none;}
.diffToggle{display:flex; align-items:center; gap:6px; font-size:12px; color:var(--text-sub); cursor:pointer; user-select:none; margin-left:auto; white-space:nowrap; flex:none;}
.diffToggle input{cursor:pointer;}
.hide-target .targetcol{display:none;}

.topic-filters{display:flex; gap:10px; margin-bottom:14px; flex-wrap:wrap;}
.topic-filters select{
  font-family:inherit; font-size:12.5px; padding:6px 10px; border-radius:8px;
  border:1px solid var(--border); background:var(--white); color:var(--text);
}
.topic-card{
  background:var(--white); border:1px solid var(--border); border-radius:var(--radius-sm);
  padding:14px 16px; margin-bottom:10px;
}
.topic-card .topic-head{display:flex; justify-content:space-between; gap:10px; font-size:11.5px; color:var(--text-sub); margin-bottom:6px; flex-wrap:wrap;}
.topic-card .topic-head b{color:var(--text);}
.topic-card .topic-kind{
  display:inline-block; padding:1px 8px; border-radius:999px; font-size:10.5px; font-weight:700;
  background:var(--blue-pale); color:var(--blue);
}
.topic-card .topic-text{font-size:13px; line-height:1.7; white-space:pre-wrap; color:var(--text);}
.topic-card .topic-text.clamped{max-height:4.8em; overflow:hidden; position:relative; cursor:pointer;}
.topic-card .topic-text.clamped::after{
  content:'…続きを読む'; position:absolute; bottom:0; right:0; background:var(--white);
  color:var(--blue); font-size:11.5px; padding-left:6px;
}
.topic-card .topic-foot{display:flex; justify-content:space-between; margin-top:8px; font-size:11.5px;}
.topic-card .topic-foot a{color:var(--blue); text-decoration:none; font-weight:700;}
.topic-card .topic-foot a:hover{text-decoration:underline;}
.topic-empty{text-align:center; color:var(--text-sub); font-size:13px; padding:40px 0;}

.breakdown{display:flex; flex-wrap:wrap; gap:8px; margin-bottom:16px;}
.breakdown-item{
  background:var(--white); border:1px solid var(--border); border-radius:999px;
  padding:5px 13px; font-size:12px; color:var(--text-sub);
}
.breakdown-item b{color:var(--text); font-weight:700;}
.breakdown-item.clickable-chip{cursor:pointer; user-select:none; transition:background .12s, color .12s;}
.breakdown-item.clickable-chip:hover{background:var(--blue-pale);}
.breakdown-item.clickable-chip.active{background:var(--blue); border-color:var(--blue); color:#fff;}
.breakdown-item.clickable-chip.active b{color:#fff;}
button.printbtn.active{background:var(--blue); color:#fff; border-color:var(--blue);}
.table-caption{font-size:12px; color:var(--text-sub); margin-bottom:8px; font-weight:600;}

.ai-summary{
  background:linear-gradient(135deg, var(--blue-pale), var(--white));
  border:1px solid var(--blue-border); border-radius:var(--radius);
  padding:16px 20px; margin-bottom:22px; box-shadow:var(--shadow);
}
.ai-summary-head{display:flex; align-items:center; gap:10px; margin-bottom:12px; flex-wrap:wrap;}
.ai-summary-badge{
  display:inline-flex; align-items:center; gap:5px; background:var(--blue); color:#fff;
  font-size:11px; font-weight:800; letter-spacing:.03em; padding:3px 11px; border-radius:999px;
}
.ai-summary-meta{font-size:11.5px; color:var(--text-sub);}
.ai-summary-grid{display:grid; grid-template-columns:repeat(3,1fr); gap:18px;}
@media (max-width:980px){ .ai-summary-grid{grid-template-columns:1fr;} }
.ai-summary-label{font-size:11px; font-weight:700; color:var(--blue); text-transform:uppercase; letter-spacing:.03em; margin-bottom:6px;}
.ai-summary ul{margin:0; padding-left:18px; font-size:12.5px; line-height:1.6; color:var(--text);}
.ai-summary li{margin:3px 0;}
.ai-summary-note{margin-top:12px; padding-top:10px; border-top:1px solid var(--blue-border); font-size:11px; color:var(--text-xs); line-height:1.6;}
.clickable-name{cursor:pointer; color:var(--blue); text-decoration:underline dotted; text-underline-offset:2px;}
.clickable-name:hover{color:var(--blue-light);}

.note{
  margin-top:18px; font-size:11.5px; color:var(--text-xs); line-height:1.8;
  background:var(--white); border:1px solid var(--border); border-radius:var(--radius-sm); padding:12px 16px;
}
.note b{color:var(--text-sub);}
.footer-links{margin-top:10px; font-size:11.5px; color:var(--text-xs);}

.periodbar{display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin-bottom:18px;}
.periodbar .label{font-size:11.5px; color:var(--text-sub); font-weight:600; white-space:nowrap;}
.period-switch{display:flex; flex:none; gap:2px; background:var(--slate); border:1px solid var(--border); border-radius:999px; padding:3px; max-width:100%; overflow-x:auto;}
.period-btn{
  padding:6px 16px; font-size:12.5px; font-weight:700; color:var(--text-sub); background:transparent;
  border:none; border-radius:999px; cursor:pointer; font-family:inherit; transition:background .12s, color .12s;
  white-space:nowrap; flex:none;
}
.period-btn:hover{color:var(--text);}
.period-btn.active{background:var(--blue); color:#fff;}

#alertBanner{
  display:none; margin-bottom:18px; padding:12px 16px; border-radius:var(--radius-sm);
  background:var(--warn-bg); border:1px solid var(--warn); font-size:12.5px; color:var(--text);
}
#alertBanner.show{display:block;}
#alertBanner .title{font-weight:700; color:var(--warn); margin-bottom:6px;}
#alertBanner ul{margin:0; padding-left:18px;}
#alertBanner li{margin:2px 0;}

/* ============================================================
   モバイル対応（2026-08-31追加・小宮山さん依頼）
   ============================================================ */
@media (max-width:640px){
  .wrap{padding:18px 12px 48px;}
  header.top{flex-direction:column; align-items:flex-start; gap:6px;}
  header.top h1{font-size:18px;}
  header.top .meta{text-align:left; font-size:11.5px;}
  .actionbar{flex-wrap:wrap;}
  .actionbar .csvbtn, .actionbar .printbtn{flex:1 1 auto; justify-content:center;}
  .tile{padding:12px 14px;}
  .tile .value{font-size:21px;}
  .card{padding:14px !important;}
  .modal-box{max-width:none;}
  .ai-summary-grid{grid-template-columns:1fr;}
  .bi-journey{overflow-x:auto; -webkit-overflow-scrolling:touch;}
  .companyKpiGaugeCard, #companyKpiGaugeCard{padding:14px !important;}
  table{font-size:12px;}
}
@media (max-width:420px){
  .tiles{grid-template-columns:1fr 1fr;}
  .tile .value{font-size:19px;}
}

@page{ size:A4 landscape; margin:12mm; }
@media print{
  body{ background:#fff; color:#111; }
  .tiles .sub{ display:none; }
  .periodbar{ display:none; }
  .wrap{ max-width:none; padding:0; }
  header.top{ border-bottom-color:#ccc; }
  header.top h1, .tile .value, thead th{ color:#0F1F3D !important; }
  .card, .tile{ box-shadow:none; border:1px solid #ccc; break-inside:avoid; }
  thead th{ background:#EFF4FF !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; position:static; }
  tbody tr.direct{ background:#FFFBEB !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  tbody tr.sig-blue{ background:#e3eefe !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  tbody tr.sig-yellow{ background:#fff3c4 !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  tbody tr.sig-red{ background:#fddcdc !important; -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  .pill{ -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  .tabbar{ display:none; }
  .panel{ display:none !important; }
  .panel.active{ display:block !important; }
  table{ font-size:10.5px; }
  .note{ box-shadow:none; }
}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <h1>パートナー実績ダッシュボード</h1>
    <div class="meta">
      集計期間: <b id="periodLabel">—</b>　|　前期間比較: <b id="prevPeriodLabel">—</b>　|　最終更新: <b>__UPDATED__</b><br>
      データ出典: アポインター獲得履歴／獲得報告データ／Cyzen出勤報告／Slack(#02_sh*)（いずれも日次自動更新）
    </div>
  </header>

  <div id="aiSummaryCard" class="ai-summary" style="display:none;">
    <div class="ai-summary-head">
      <span class="ai-summary-badge">AI分析サマリー</span>
      <span class="ai-summary-meta" id="aiSummaryMeta"></span>
    </div>
    <div class="ai-summary-grid">
      <div>
        <div class="ai-summary-label">今週の重点施策</div>
        <ul id="aiSummaryFocus"></ul>
      </div>
      <div>
        <div class="ai-summary-label">重要アラート</div>
        <ul id="aiSummaryAlerts"></ul>
      </div>
      <div>
        <div class="ai-summary-label">直近アクション</div>
        <ul id="aiSummaryActions"></ul>
      </div>
    </div>
    <div class="ai-summary-note" id="aiSummaryNote"></div>
  </div>

  <div class="periodbar">
    <span class="label">表示期間</span>
    <div class="period-switch">
      <button class="period-btn" data-period="day">日次</button>
      <button class="period-btn" data-period="week" title="毎週水曜〜日曜を1タームとして集計">週次(水〜日)</button>
      <button class="period-btn active" data-period="month">月次</button>
      <button class="period-btn" data-period="custom" title="開始日〜終了日を自由入力">カスタム期間</button>
    </div>
    <select class="day-picker" id="dayPicker" style="display:none;"></select>
    <select class="day-picker" id="weekPicker" style="display:none;"></select>
    <select class="day-picker" id="monthPicker" style="display:none;"></select>
    <span id="customRangeBar" style="display:none; align-items:center; gap:6px;">
      <input type="date" id="customStart"> 〜 <input type="date" id="customEnd">
      <button class="csvbtn" id="customApplyBtn" type="button" style="padding:4px 10px;">適用</button>
    </span>
    <label class="diffToggle"><input type="checkbox" id="diffToggle" checked> 前期間比を表示</label>
    <label class="diffToggle"><input type="checkbox" id="targetColToggle" checked> 🎯目標比を表示</label>
  </div>
  <div class="note" id="customRangeNote" style="display:none; margin-top:-6px; margin-bottom:10px;">
    ⑤ カスタム期間は、当月＋前月の日次事前集計（<code>DAILY_PERIODS</code>）をブラウザ側で合算して表示しています（企業別・アポ・成約・クローザーが対象）。稼働人員数・対面率は、その期間に対応する出勤報告・スポット台帳データを取得済みの日のみ表示されます（未取得の日は空欄）。それより前の月を選んだ場合はデータが無いため空表示になります。
    <b>完工数・出退勤放置アラートは日別データを持たない最新スナップショットのため、カスタム期間を選んでも値は変わりません。</b>
    前期間比・取材候補・強化対象候補（個人）は日次データの単純合算では正確に再現できないため、この表示では「—」になります。
  </div>

  <div id="alertBanner"></div>

  <details class="card" id="shiftStatusCard" style="display:none; margin-bottom:22px; padding:14px 18px;">
    <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">
      🗓 パートナー別シフト提出状況（<span id="shiftStatusDate">—</span>）<span id="shiftStatusSummary" style="font-weight:400; color:var(--text-sub); margin-left:8px;"></span>
    </summary>
    <div class="note" style="margin-top:10px;">
      パートナー企業が「本日稼働する」と申告したシフト提出シート（Googleスプレッドシート）と、Cyzenの実出退勤打刻を突き合わせています。表示期間ピッカーとは連動しない、常に「本日」時点の独立スナップショットです。
      <b>シフト提出だが打刻なし</b>＝申告した本人がCyzenで出勤・勤務終了のいずれの打刻もしていない人（実際に稼働していない可能性、または打刻漏れの可能性の両方が考えられます）。
    </div>
    <div class="tablewrap"><table id="t-shift-status"></table></div>
  </details>

  <details class="card" id="shodanCard" style="display:none; margin-bottom:22px; padding:14px 18px;" open>
    <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">
      💼 商談パイプライン（Cyzen予定・<span id="shodanUpdated">—</span>時点）<span id="shodanSummary" style="font-weight:400; color:var(--text-sub); margin-left:8px;"></span>
    </summary>
    <div class="note" style="margin-top:10px;">
      Cyzen連携APIの「予定」から抽出。表示期間ピッカーとは連動しない独立スナップショットです（対象は直近2ヶ月分）。<b>確定商談の欠測率</b>＝過去日の「確定」カテゴリの予定のうち、実施結果の報告が1件も無いものの割合（仮予定・後確後はまだ実施前の可能性が高いため分母に含めていません）。
    </div>
    <div class="tiles" id="shodanTiles" style="margin-top:10px; grid-template-columns:repeat(4,1fr);"></div>
  </details>

  <div class="card" id="overallLandingCard" style="margin-bottom:16px; padding:14px 18px; display:none;"></div>

  <div class="tiles">
    <div class="tile clickable" data-tile="apo"><div class="label">アポ獲得数</div><div class="value" id="tileApo">—<span class="unit">件</span></div><div class="sub">直販含む全社・キャンセル込み</div></div>
    <div class="tile clickable" data-tile="sei"><div class="label">成約数</div><div class="value" id="tileSei">—<span class="unit">件</span></div><div class="sub" id="tileSeiSub">—</div></div>
    <div class="tile clickable" data-tile="uri"><div class="label">売上</div><div class="value" id="tileUri">—<span class="unit">円</span></div><div class="sub">クローザー基準・契約書記載価格</div></div>
    <div class="tile" data-tile="rate"><div class="label">全社成約率</div><div class="value" id="tileRate">—<span class="unit">%</span></div><div class="sub">成約数 ÷ アポ獲得数（参考値）</div></div>
    <div class="tile clickable" data-tile="headcount"><div class="label" id="tileHeadcountLabel">稼働人員数（出勤打刻あり）</div><div class="value" id="tileHeadcount">—<span class="unit">名</span></div><div class="sub" id="tileHeadcountSub">Cyzen出勤報告・直販含む延べ社数計</div><div id="tileHeadcountPictogram"></div></div>
    <div class="tile clickable" id="tileDailyHeadcountWrap" data-tile="dailyHeadcount"><div class="label">稼働人員数・詳細（<span id="tileDailyHeadcountDate">—</span>）</div><div class="value" id="tileDailyHeadcount">—<span class="unit">名</span></div><div class="sub" id="tileDailyHeadcountSub">選択中の期間の値（出勤打刻あり基準）・クリックで個人別内訳</div></div>
    <div class="tile clickable" data-tile="apoAchievers"><div class="label">アポ獲得達成者</div><div class="value" id="tileApoAchievers">—<span class="unit">名</span></div><div class="sub">1件以上アポ獲得した人数</div></div>
    <div class="tile clickable" data-tile="seiyakuAchievers"><div class="label">成約達成者</div><div class="value" id="tileSeiyakuAchievers">—<span class="unit">名</span></div><div class="sub">アポ/クロいずれかで1件以上成約</div></div>
    <div class="tile clickable" id="tileSpotActiveWrap" data-tile="spotActive" style="display:none;"><div class="label">稼働人員数（スポット作成）</div><div class="value" id="tileSpotActive">—<span class="unit">名</span></div><div class="sub" id="tileSpotActiveSub">—</div></div>
    <div class="tile clickable" id="tileRouteActiveWrap" data-tile="routeActive" style="display:none;"><div class="label">稼働人員数（ルート自動記録あり）</div><div class="value" id="tileRouteActive">—<span class="unit">名</span></div><div class="sub" id="tileRouteActiveSub">—</div></div>
    <div class="tile clickable" id="tileResetAlertWrap" data-tile="resetAlert" style="display:none; background:var(--danger-bg);"><div class="label">要リセット（出勤放置）</div><div class="value" id="tileResetAlert" style="color:var(--danger);">—<span class="unit">名</span></div><div class="sub">要代理退勤／出勤中フラグ放置者</div></div>
    <div class="tile clickable" id="tileTaimenWrap" data-tile="taimen" style="display:none;"><div class="label">総対面数</div><div class="value" id="tileTaimen">—<span class="unit">件</span></div><div class="sub" id="tileTaimenSub">—</div></div>
    <div class="tile" id="tileTaimenRateWrap" data-tile="taimenRate" style="display:none;"><div class="label">全社対面率</div><div class="value" id="tileTaimenRate">—<span class="unit">%</span></div><div class="sub">対面数 ÷ 全スポット数（新規+再訪問問わず）</div></div>
    <div class="tile clickable" id="tileSpotTotalWrap" data-tile="spotTags" style="display:none;"><div class="label">スポット更新数</div><div class="value" id="tileSpotTotal">—<span class="unit">件</span></div><div class="sub">クリックでタグ別内訳を表示</div></div>
  </div>

  <div class="card" id="companyKpiGaugeTopCard" style="display:none; margin-bottom:22px;">
    <div style="font-size:13px; font-weight:700; margin-bottom:14px;">🎯 <span id="companyKpiGaugeTopTitle"></span> 目標に対する進捗（当期間・目標未設定の項目は表示されません）</div>
    <div class="kpi-gauge-row" id="companyKpiGaugeTopWrap"></div>
  </div>

  <div class="tabbar">
    <div class="tabs">
      <div class="tab active" data-panel="p-company"><span class="tab-ico">🏢</span><span class="tab-txt">企業別</span></div>
      <div class="tab" data-panel="p-apo"><span class="tab-ico">📇</span><span class="tab-txt">アポインター</span></div>
      <div class="tab" data-panel="p-soutiku"><span class="tab-ico">🔋</span><span class="tab-txt">創蓄アポインター</span></div>
      <div class="tab" data-panel="p-closer"><span class="tab-ico">🤝</span><span class="tab-txt">クローザー</span></div>
      <div class="tab" data-panel="p-personal"><span class="tab-ico">🎯</span><span class="tab-txt">個人KPI</span></div>
      <div class="tab" data-panel="p-naihan"><span class="tab-ico">🎯</span><span class="tab-txt">直販メンバー</span></div>
      <div class="tab" data-panel="p-topics"><span class="tab-ico">💬</span><span class="tab-txt">トピックス/現況(Slack)</span></div>
      <div class="tab" data-panel="p-outreach"><span class="tab-ico">🔭</span><span class="tab-txt">開拓先パートナー</span></div>
      <div class="tab" data-panel="p-route"><span class="tab-ico">🗺️</span><span class="tab-txt">行動分析</span></div>
      <div class="tab" data-panel="p-trend"><span class="tab-ico">📈</span><span class="tab-txt">傾向分析</span></div>
      <div class="tab" data-panel="p-decline"><span class="tab-ico">📉</span><span class="tab-txt">下落メンバー</span></div>
      <div class="tab" data-panel="p-exec"><span class="tab-ico">📋</span><span class="tab-txt">責任者会議</span></div>
      <div class="tab" data-panel="p-tsuji"><span class="tab-ico">👔</span><span class="tab-txt">辻さん向け週次</span></div>
      <div class="tab" data-panel="p-camp"><span class="tab-ico">🏕️</span><span class="tab-txt">合宿効果</span></div>
      <div class="tab" data-panel="p-terakoya"><span class="tab-ico">🎓</span><span class="tab-txt">寺子屋参加者</span></div>
      <div class="tab" data-panel="p-newstarter"><span class="tab-ico">🌱</span><span class="tab-txt">新規・増員者</span></div>
    </div>
    <div class="actionbar">
      <button class="csvbtn" id="csvBtn" title="今表示中のタブをCSVで保存（役員会資料等への連携用）">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/></svg>
        このタブをCSV出力
      </button>
      <button class="printbtn" id="printBtn" title="今表示中のタブを印刷用PDFとして保存">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>
        このタブをPDF保存
      </button>
      <button class="csvbtn" id="csvAllBtn" title="全タブをまとめて1つのCSVに出力（役員会資料等への連携用）">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/></svg>
        全タブCSV一括出力
      </button>
      <button class="printbtn" id="materialExportBtn" title="ダウンロードしたファイルをClaudeに渡すと資料を更新できます">
        資料作成用データを書き出す
      </button>
    </div>
  </div>
  <div class="note" style="margin-top:6px; margin-bottom:0;">「資料作成用データを書き出す」でダウンロードしたJSONファイルをClaudeに渡すと、責任者会議資料（A-1全体サマリー/A-2週次/B系直販/C系パートナー/D系エリア等）を更新できます。どちらのボタンも、カスタム期間ピッカーで選んだ期間があればそれを、無ければ現在表示中の期間を対象にします。</div>

  <div id="p-company" class="panel active">
    <div class="periodbar" style="margin-bottom:10px;">
      <span class="label">パートナー企業で絞り込み</span>
      <input type="text" id="companyScopeInput" list="companyScopeList" placeholder="会社名で検索…" style="padding:6px 10px; border:1px solid var(--border); border-radius:6px; font-family:inherit; min-width:240px;">
      <datalist id="companyScopeList"></datalist>
      <button class="csvbtn" id="companyScopeApplyBtn" type="button" style="padding:4px 10px;">この会社で表示</button>
      <button class="printbtn" id="companyScopeResetBtn" type="button" style="padding:4px 10px; display:none;">全社表示に戻す</button>
      <span id="companyScopeStatus" style="font-size:12px; color:var(--text-sub);"></span>
    </div>

    <div id="companyAllView">
      <details class="card" id="companyTargetCard" style="margin-bottom:16px; padding:14px 18px;">
        <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">🎯 企業別目標を編集（ブラウザに保存・次回アクセス時も復元）</summary>
        <div class="note" style="margin-top:10px;">
          パートナー企業ごとの月次目標（アポ獲得数・成約数・売上・稼働人員数）を入力すると、下の企業別実績表に達成率が表示されます。実データが未回収の会社は空欄のままでOKです（表では「未設定」と表示されます）。2026/8/31時点、各社の目標値は9月分を回収中で、判明した会社から順次このフォームに入力していく運用を想定しています。<br>
          <b>保存範囲について</b>　「保存して再計算」はご利用のブラウザにのみ保存されます（他の人のブラウザや別端末には反映されません）。<b>全社共通・恒久的な値にしたい場合は「JSONで書き出す」でファイルを保存し、そのファイルをClaudeに渡して「data/company_targets.jsonを更新して」と伝えてください</b>（deploy側・skill側の両方に反映され、以後は誰が見ても・ブラウザを変えてもこの値が初期表示されます）。
        </div>
        <div id="companyTargetLockNote" class="note" style="display:none; margin-top:10px; font-weight:700; color:var(--ink);"></div>
        <div class="tablewrap" style="margin-top:14px;"><table id="companyTargetForm"></table></div>
        <div style="margin-top:10px; display:flex; gap:8px; align-items:center;">
          <button class="csvbtn" id="companyTargetSaveBtn" type="button">保存して再計算</button>
          <button class="printbtn" id="companyTargetResetBtn" type="button">初期値に戻す</button>
          <button class="printbtn" id="companyTargetExportBtn" type="button">JSONで書き出す（恒久反映用）</button>
          <span id="companyTargetSavedMsg" style="font-size:12px; color:var(--success); display:none;">✓ 保存しました</span>
        </div>
      </details>
      <details class="card" style="margin-bottom:16px; padding:14px 18px;" open>
        <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">📍 ポジション分析マトリックス（パートナー各社の立ち位置）</summary>
        <div class="note" style="margin-top:10px;">2軸でパートナー各社をプロットし、どの象限に位置するかで打ち手の方向性を見立てるための図です。点をクリックすると企業別の担当者内訳（既存のドリルダウン）が開きます。円が大きい点は株式会社Fit Founder（直販）です。</div>
        <div style="display:flex; gap:24px; flex-wrap:wrap; margin-top:14px;">
          <div style="flex:1; min-width:320px;">
            <div style="font-size:12.5px; font-weight:700; color:var(--ink); margin-bottom:6px;">稼働人員数 × アポ数（投入量→産出量）</div>
            <div id="posmxHeadcountApo"></div>
          </div>
          <div style="flex:1; min-width:320px;">
            <div style="font-size:12.5px; font-weight:700; color:var(--ink); margin-bottom:6px;">アポ数 × 成約率（アポ→成約の質）</div>
            <div id="posmxApoRate"></div>
          </div>
        </div>
      </details>
      <details class="card" id="inputAccuracyCard" style="margin-bottom:16px; padding:14px 18px;" open>
        <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">📝 Cyzen入力精度スコア（出退勤の打刻・後確登録・ヒアリング・商談結果報告）</summary>
        <div class="note" id="inputAccuracyMeta" style="margin-top:10px;"></div>
        <div class="tablewrap" style="margin-top:10px;"><table id="t-input-accuracy-overall"></table></div>
        <div style="font-size:12.5px; font-weight:700; color:var(--ink); margin:14px 0 6px;">企業別ランキング</div>
        <div class="tablewrap"><table id="t-input-accuracy"></table></div>
        <div class="note" id="inputAccuracyFoot" style="margin-top:10px;"></div>
      </details>
      <div id="companySignalLegend" class="note" style="margin-bottom:8px; display:none;">行の色＝目標に対する今の状況：
        <span class="pill" style="background:#e3eefe; color:#1e40af; font-weight:700;">🔵 好調</span>
        <span class="pill" style="background:#fff3c4; color:#92400e; font-weight:700;">🟡 要注意</span>
        <span class="pill" style="background:#fddcdc; color:#991b1b; font-weight:700;">🔴 要テコ入れ</span>
        <span style="color:var(--text-sub);">（標準進捗率＝経過稼働日÷当月稼働日。アポ成約数・クロ成約数のうち良い方で判定。月次＝月累計、日次＝選んだ日時点の月累計、月内の週次・期間指定＝その期間内の標準進捗率で判定。月をまたぐ期間は判定なし）</span></div>
      <div class="card"><div class="tablewrap"><table id="t-company"></table></div></div>
      <div class="note" style="margin-top:10px;">企業名をクリックすると、その企業の目標進捗ゲージがページ上部に表示され、メンバー別内訳の表示に切り替わります（ダッシュボード上部のKPIタイルもその会社の値に切り替わります。他のランキングタブは全社表示のまま変わりません）。</div>
    </div>

    <div id="companyScopedView" style="display:none;">
      <div class="card" style="margin-bottom:16px;">
        <div style="font-size:12.5px; font-weight:700; color:var(--text-sub); margin-bottom:10px;">担当者別の内訳（並び替える指標を選べます）</div>
        <div id="companyMemberChips" style="display:flex; gap:8px; flex-wrap:wrap;"></div>
      </div>
      <div class="card" id="companyMemberTableCard" style="display:none;">
        <div id="companyMemberKpiNote" class="note personal-kpi-note" style="padding:8px 14px 0;" hidden></div>
        <div class="tablewrap"><table id="t-company-scoped"></table></div>
      </div>
      <div class="note" style="margin-top:10px; display:none;" id="companyScopedNote"></div>
    </div>
  </div>
  <div id="p-apo" class="panel">
    <div class="attfilter-bar"><span>出退勤状態で絞り込み:</span><select class="attfilter" id="attFilterApo">
      <option value="">すべて表示</option>
      <option value="要対応">🚨 要対応（出勤放置・退勤漏れ）</option>
      <option value="未打刻">⚪️ 出勤打刻なし</option>
      <option value="正常">✅ 正常退勤完了</option>
      <option value="stale_today">🗓 出退勤が本日でない（Slack報告が必要）</option>
    </select><span id="attFilterApoCount"></span>
      <input type="text" class="attfilter" id="tableSearchApo" placeholder="氏名・会社名で絞り込み…" style="margin-left:12px; min-width:200px;"></div>
    <div id="apoKpiNote" class="note personal-kpi-note" hidden></div>
    <div class="card"><div class="tablewrap"><table id="t-apo"></table></div></div>
    <div class="note" style="margin-top:10px;">名前をクリックすると、その担当者の日別実績（アポ数・アポ成約・クロ成約・売上）を表示します。</div>
  </div>
  <div id="p-soutiku" class="panel">
    <div class="attfilter-bar"><span>出退勤状態で絞り込み:</span><select class="attfilter" id="attFilterSoutiku">
      <option value="">すべて表示</option>
      <option value="要対応">🚨 要対応（出勤放置・退勤漏れ）</option>
      <option value="未打刻">⚪️ 出勤打刻なし</option>
      <option value="正常">✅ 正常退勤完了</option>
      <option value="stale_today">🗓 出退勤が本日でない（Slack報告が必要）</option>
    </select><span id="attFilterSoutikuCount"></span>
      <input type="text" class="attfilter" id="tableSearchSoutiku" placeholder="氏名・会社名で絞り込み…" style="margin-left:12px; min-width:200px;"></div>
    <div id="soutikuKpiNote" class="note personal-kpi-note" hidden></div>
    <div class="card"><div class="tablewrap"><table id="t-soutiku"></table></div></div>
    <div class="note" style="margin-top:10px;">名前をクリックすると、その担当者の日別実績を表示します。</div>
  </div>
  <div id="p-closer" class="panel">
    <div class="attfilter-bar"><span>出退勤状態で絞り込み:</span><select class="attfilter" id="attFilterCloser">
      <option value="">すべて表示</option>
      <option value="要対応">🚨 要対応（出勤放置・退勤漏れ）</option>
      <option value="未打刻">⚪️ 出勤打刻なし</option>
      <option value="正常">✅ 正常退勤完了</option>
      <option value="stale_today">🗓 出退勤が本日でない（Slack報告が必要）</option>
    </select><span id="attFilterCloserCount"></span>
      <input type="text" class="attfilter" id="tableSearchCloser" placeholder="氏名・会社名で絞り込み…" style="margin-left:12px; min-width:200px;"></div>
    <div id="closerKpiNote" class="note personal-kpi-note" hidden></div>
    <div class="card"><div class="tablewrap"><table id="t-closer"></table></div></div>
    <div class="note" style="margin-top:10px;">名前をクリックすると、その担当者の日別実績を表示します。クローザー個人の「アポ数」はデータ上追跡していない（アポはアポインター側の実績としてのみ集計）ため、このタブに「アポ→成約率」列はありません。</div>
  </div>
  <div id="p-personal" class="panel">
    <div id="personalKpiNote" class="note" style="margin-bottom:10px;" role="status"></div>
    <div id="personalKpiContent" hidden>
      <label class="attfilter-bar">会社
        <select class="attfilter" id="personalCompanyFilter"><option value="">すべての会社</option></select>
      </label>
      <div class="table-caption" id="personalSummaryLabel">会社別サマリー（実績 / 会社目標 / 個人目標合計）</div>
      <div class="card"><div class="tablewrap" tabindex="0" role="region" aria-labelledby="personalSummaryLabel"><table id="t-personal-summary"></table></div></div>
      <div class="table-caption" id="personalMembersLabel">個人別（実績 / 目標 / 進捗率）</div>
      <div class="card"><div class="tablewrap" tabindex="0" role="region" aria-labelledby="personalMembersLabel"><table id="t-personal"></table></div></div>
      <div id="personalKpiEmpty" class="note" style="margin-top:10px;" role="status"></div>
      <div id="terakoyaTargetsBlock" hidden>
        <div class="table-caption" id="terakoyaTargetsLabel" style="margin-top:22px;">🎓 寺子屋対象者の今月の生産性（月累計・リアルタイム）</div>
        <div id="terakoyaTargetsNote" class="note" style="margin-bottom:8px;" role="status"></div>
        <div class="card"><div class="tablewrap" tabindex="0" role="region" aria-labelledby="terakoyaTargetsLabel"><table id="t-terakoya-targets"></table></div></div>
      </div>
    </div>
  </div>
  <div id="p-naihan" class="panel">
    <div class="note" style="margin-bottom:14px;">直販メンバー（株式会社Fit Founder）に絞った実績です。表示期間（日次/週次/月次）は画面上部のピッカーと連動します。会社の特定は他のタブと同じ会社名解決ロジック（Cyzenユーザーマスタ等）によるため、固定の名簿は使っていません（メンバーの入退社があっても自動で追従します）。</div>
    <div class="tiles" id="naihanTiles" style="margin-bottom:16px;"></div>
    <div class="table-caption">メンバー別実績</div>
    <div class="card"><div class="tablewrap"><table id="t-naihan"></table></div></div>
    <div class="note" style="margin-top:10px;">
      <b>アポ数（後確通過）</b>＝総獲得数−キャンセル数。<b>成約数（アポ側/クロ側）</b>は他タブと同じ「※新獲得報告データ」由来（直販は自社アポ＝アポインター・クローザーが同一人物のケースを含みます）。<b>クローザー商談数</b>＝Cyzen報告書（報告書=「クローザー：獲得（成約）」「クローザー：提案中」「クローザー：敗戦」）の報告日ベース件数合計（Cyzen報告書基準・Slackチャンネル内報告での集計とは別基準で、両者は一致しない場合があります）。<b>成約率（商談数ベース）</b>＝成約数（クロ側）÷クローザー商談数（商談数0件の人は「—」）。<b>平均売価</b>＝クロ側の売上合計÷クロ側成約数（成約0件の人は「—」）。<br>
      <b>未実装の指標</b>　商談化数・商談化率（Cyzenに登録された予定数が必要）、クローザー商談数のSlackチャンネル内報告基準での集計は、新しいデータ取得の仕組みが必要なため未実装です。実装が決まり次第このタブに追加します。
    </div>
  </div>
  <div id="p-topics" class="panel">
    <h3 style="font-size:14px; margin:0 0 8px;">📋 川上さんの日報タイムライン（直近2週間・実データ件数分のみ表示）</h3>
    <div id="kawakamiTimeline" style="margin-bottom:20px;"></div>
    <div class="topic-filters">
      <select id="topicChannelFilter"><option value="">チャンネル: すべて</option></select>
      <select id="topicKindFilter">
        <option value="">種別: すべて</option>
        <option value="日報">日報</option>
        <option value="実績報告">実績報告</option>
        <option value="所感・分析">所感・分析</option>
        <option value="意思決定">意思決定</option>
        <option value="その他">その他</option>
      </select>
    </div>
    <div id="topicList"></div>
    <div class="note" style="margin-top:10px;">Slackの #02_sh を含む全チャンネルから抽出（表示期間と連動）。種別（日報/実績報告/所感・分析/意思決定）はキーワードによる簡易分類のため、判定が不正確な場合があります。本文は引用のみ・Slackリンクから元投稿を確認できます。</div>
  </div>

  <div id="p-outreach" class="panel">
    <div id="outreachCandidatesSection">
    <div class="tiles" style="margin-bottom:16px;">
      <div class="tile"><div class="label">総候補数</div><div class="value" id="outTotal">—</div></div>
      <div class="tile"><div class="label">積極アプローチ対象</div><div class="value" id="outActive">—</div></div>
      <div class="tile"><div class="label">未コンタクト(要アクション)</div><div class="value" id="outUncontacted">—</div></div>
      <div class="tile"><div class="label">直近7日DM送信</div><div class="value" id="outDm7d">—</div></div>
      <div class="tile"><div class="label">直近7日反応更新</div><div class="value" id="outResp7d">—</div></div>
    </div>
    <div id="outResponseBreakdown" class="breakdown"></div>
    <div class="table-caption" id="outreachListTitle"></div>
    <div class="card"><div class="tablewrap"><table id="t-outreach"></table></div></div>
    <div class="note" style="margin-top:10px;">
      <b>データ出典</b>　partner-outreachスキルのNotion CRM（新規パートナー候補管理）のスナップショットです。他のタブ（Cyzen実績）とはデータソースが別で、表示期間（日次/週次/月次）とは連動しません。<br>
      <b>優先順位について</b>　積極アプローチ対象=YES かつ 未コンタクトの候補を、優先度(S→A→B→C)→フォロワー数→リスト追加日の古い順、で並べています（partner-outreachスキルSKILL.mdフェーズ②「開拓先パートナーの選定」と同じロジック）。存在しない指標でのスコア付けはしていません。<br>
      <b>データ更新日時</b>　<span id="outUpdated">—</span>
    </div>
    </div>

    <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-top:26px;">
      <div class="table-caption" style="margin-top:0;">📝 法人開拓・折衝ログ（接触が始まった開拓先の状況）</div>
      <a class="printbtn" href="https://docs.google.com/forms/d/1SaLC9ZAxFivelBD4tPKoHbqHzF_j0lQLRQaebyagjKk/viewform" target="_blank" rel="noopener" style="text-decoration:none; margin-bottom:0;">📝 折衝ログを入力する（フォームを開く）</a>
    </div>
    <div class="tiles" style="margin-bottom:12px;">
      <div class="tile"><div class="label">接触中の法人数</div><div class="value" id="houjinTotal">—</div></div>
      <div class="tile"><div class="label">期限超過</div><div class="value" id="houjinOverdue">—</div></div>
      <div class="tile"><div class="label">3日以内に期限</div><div class="value" id="houjinDueSoon">—</div></div>
      <div class="tile"><div class="label">次回アクション未記入</div><div class="value" id="houjinNoAction">—</div></div>
    </div>
    <div class="card"><div class="tablewrap"><table id="t-houjin-crm"></table></div></div>
    <div class="note" style="margin-top:10px;">
      <b>データ出典</b>　法人開拓・折衝ログのGoogleフォーム（辻さんチームが日々の接触後に手入力）のスナップショットです。上記のNotion候補者リストとは別データソースで、実際に接触が始まった法人（まだCyzenで稼働していない新規開拓先）の折衝状況を追跡します。表示期間（日次/週次/月次）とは連動しません。<br>
      <b>「期限超過」について</b>　直近の折衝ログに記載された期限（次回アクション日）が本日より前の場合に表示します。対応が完了しているかどうかを示す入力欄がフォームに無いため、<b>実際にはすでに対応済みでも期限超過のまま表示され続けることがあります</b>（参考情報としてご利用ください）。<br>
      <b>名寄せについて</b>　同じ開拓先が別表記で入力された場合の統一は、静的な対応表（houjin_company_alias.json）に基づく手動メンテナンスです。表記ゆれに気づいた場合はお知らせください。<br>
      <b>データ更新日時</b>　<span id="houjinUpdated">—</span>
    </div>
  </div>

  <div id="p-route" class="panel">
    <div class="note" style="margin-bottom:14px; border-left:4px solid var(--warn); background:var(--warn-bg);">
      <b>⚠ このタブを読む前に</b>　Cyzenの「ルート自動記録」はアプリがバックグラウンドで位置情報を取得できている時だけ打刻されます。<b>打刻が少ない・移動範囲が狭い＝サボっている、とは限りません</b>（GPS権限オフ・アプリ終了・電波状況・出勤/退勤の打刻漏れなどでも同様に少なくなります）。逆に打刻が多くても訪問件数やアポ獲得に結びついていない担当者もいます。実移動の正確な軌跡ではなく、<b>あくまで参考情報</b>として、成果（アポ獲得・成約）の良い担当者の動き方のパターンを探る目的で使ってください。
    </div>
    <div class="tiles" style="margin-bottom:16px;">
      <div class="tile"><div class="label">選択日の稼働人数</div><div class="value" id="routeDayUsers">—</div><div class="sub">ルート自動記録が1件以上ある人数</div></div>
      <div class="tile"><div class="label">選択日のルート打刻数</div><div class="value" id="routeDayTotal">—</div></div>
      <div class="tile"><div class="label">選択日の訪問イベント数</div><div class="value" id="routeDayVisits">—</div><div class="sub">訪問（アポインター）+訪問結果（クローザー）</div></div>
      <div class="tile"><div class="label">選択日のアポ獲得数</div><div class="value" id="routeDayApo">—</div></div>
    </div>
    <div class="card" style="padding:14px 18px; margin-bottom:16px;">
      <div style="display:flex; gap:16px; align-items:center; flex-wrap:wrap;">
        <div>
          <label style="font-size:12px; color:var(--text-sub); display:block; margin-bottom:4px;">日付</label>
          <select id="routeDaySelect" style="padding:6px 10px; border-radius:6px; border:1px solid var(--blue-border);"></select>
        </div>
        <div>
          <label style="font-size:12px; color:var(--text-sub); display:block; margin-bottom:4px;">担当者</label>
          <select id="routePersonSelect" style="padding:6px 10px; border-radius:6px; border:1px solid var(--blue-border); min-width:220px;"></select>
        </div>
        <div id="routePersonMeta" style="font-size:12px; color:var(--text-sub);"></div>
      </div>
      <div id="routeMapWrap" style="margin-top:14px; border:1px solid var(--blue-border); border-radius:10px; overflow:hidden; background:#F8FAFF;">
        <svg id="routeMap" viewBox="0 0 900 560" style="width:100%; height:auto; display:block;"></svg>
      </div>
      <div class="note" style="margin-top:10px;">地図は実際の地図画像ではなく、GPS座標を選択日の移動範囲に合わせて拡大したイメージ図です（外部の地図タイルを読み込まない自己完結型ダッシュボードのため）。淡い線＝ルート自動記録を結んだ移動の目安、丸マーカー＝訪問等の業務イベント（クリックで詳細）、緑＝当日最初の打刻、赤＝当日最後の打刻。</div>
    </div>
    <div class="table-caption">選択日の担当者別サマリー（行クリックで上の地図に反映）</div>
    <div class="card"><div class="tablewrap"><table id="t-route"></table></div></div>
  </div>

  <div id="p-trend" class="panel">
    <div class="note" style="margin-bottom:14px;">このタブは表示期間（日次/週次/月次）とは連動しない独立集計です（開拓先パートナー・行動分析タブと同じ設計）。件数がまだ少ない切り口もあるため、断定的な結論ではなく「次に何を試すか」の仮説出しの材料として使ってください。</div>

    <div class="table-caption">① 月初の土日（最初の土曜日曜2日間）実績の月次比較</div>
    <div class="card"><div class="tablewrap"><table id="t-trend-weekend"></table></div></div>
    <div class="note" id="trendWeekendNote" style="margin-top:10px;">獲得報告データのシートが2026/07/01より前を持たないため、それ以前の月は成約数・売上を「—」表示にしています（実績ゼロではなく比較対象データが無いだけです）。</div>

    <div class="table-caption" style="margin-top:24px;">② エリア×時間帯のアポ獲得傾向（行動履歴の実訪問イベントより）</div>
    <div id="trendAreaMeta" class="note" style="margin-bottom:10px;"></div>
    <div class="card"><div class="tablewrap"><table id="t-trend-area"></table></div></div>
    <div class="note" style="margin-top:10px;">セルは「訪問件数（うちアポ獲得件数・アポ率）」。アポ率が空欄のセルは訪問イベント自体が0件です。母数が小さいセル（訪問1〜2件など）は参考程度に見てください。集計対象は蓄積済みの行動履歴データ全期間です。</div>

    <div class="table-caption" style="margin-top:24px;">③ 好成績者の動き方傾向</div>
    <div id="trendTopWrap"></div>

    <div class="table-caption" style="margin-top:24px;">④ 研修効果モニタリング</div>
    <div id="trainingEffectWrap"></div>

    <div class="table-caption" style="margin-top:24px;">⑤ 在籍期間別の成績分析（2026-08-31追加）</div>
    <div class="note" style="margin-bottom:10px;">
      Cyzen連携APIのアカウント作成日を「登録日」の代理指標として、新人（登録から<span id="tenureNewDays">—</span>日以内）／中堅（〜<span id="tenureMidDays">—</span>日）／ベテラン（それ以上）の3区分で当月実績を比較します。
      <b>クローザー昇格日に相当するデータはCyzen側に存在しないため未搭載</b>です（アポインター・クローザーどちらの実績も、同じ「Cyzenアカウント登録日」基準の区分で見ています）。中堅/ベテランの境界（1年）は暫定値です。
    </div>
    <div id="tenureAnalysisWrap"></div>

    <div class="table-caption" style="margin-top:24px;">⑥ アポ獲得報告書の記載内容分析（2026-09-16追加）</div>
    <div class="note" id="apoReportMeta" style="margin-bottom:10px;"></div>
    <div id="apoReportTrendWrap"></div>

    <div class="note" style="margin-top:24px; border-left:4px solid var(--warn); background:var(--warn-bg);">
      <b>⚠ 天気・住宅密集度との相関分析について</b>　外部データ（気象・人口密度統計）との組み合わせ分析は現時点では未実装です。実装する場合はClaude Codeが日次更新時に外部データを取得して埋め込む形になります（このダッシュボード自体は外部通信をしない自己完結型のため）。着手が決まり次第このタブに追加します。
    </div>
  </div>

  <div id="p-decline" class="panel">
    <div class="note" id="declineMeta" style="margin-bottom:14px;">このタブは表示期間（日次/週次/月次）とは連動しない独立集計です（開拓先パートナー・行動分析・傾向分析タブと同じ設計）。日次のダッシュボード更新のたびに自動で再検知されます。</div>

    <div id="declineRoleFilter" style="margin-bottom:14px; display:flex; gap:8px; flex-wrap:wrap;"></div>

    <div class="tiles" id="declineTiles" style="margin-bottom:16px;"></div>

    <div class="table-caption">会社別内訳</div>
    <div id="declineChart" style="margin-bottom:20px;"></div>

    <div class="table-caption">対象者一覧</div>
    <div class="note" style="margin-bottom:10px;">列ヘッダーをクリックすると並べ替えできます。「直近週稼働」が○の人は寺子屋招集の対象候補、×の人はCyzen上で活動が止まっているため先に本人確認が必要です。</div>
    <div class="card"><div class="tablewrap"><table id="t-decline"></table></div></div>
  </div>

  <div id="p-exec" class="panel">
    <details class="card" style="margin-bottom:16px; padding:14px 18px;">
      <summary style="cursor:pointer; font-weight:700; font-size:13px; color:var(--ink);">🎯 月間目標を編集（ブラウザに保存・次回アクセス時も復元）</summary>
      <div id="targetForm" style="margin-top:14px;"></div>
      <div style="margin-top:10px; display:flex; gap:8px; align-items:center;">
        <button class="csvbtn" id="targetSaveBtn" type="button">保存して再計算</button>
        <button class="printbtn" id="targetResetBtn" type="button">初期値に戻す</button>
        <span id="targetSavedMsg" style="font-size:12px; color:var(--success); display:none;">✓ 保存しました</span>
      </div>
    </details>

    <div class="note" style="margin-bottom:16px;">
      <b>このタブについて</b>　責任者会議（他部門共有）資料フォーマットに合わせ、主要KPI・完工数・エリア目標・ファネル分析を表示します。目標値は上のフォームで編集でき、進捗率・オンペース比・着地予測はすべてブラウザ側でその場で再計算されます（既定は「今月」。上部の日次/週次/月次切替とは独立して、下の「集計期間」で任意の開始日〜終了日を選べます）。主要KPI（成約・完工・売上・稼働人員数）はCyzen/実データに基づき色判定（緑=オンペース比100%以上／黄=85〜100%／赤=85%未満）、参考KPI（アポ・商談）はグレー表示（速報値のため判定なし）です。
    </div>

    <div class="periodbar" style="margin-bottom:6px;">
      <span class="label">集計期間</span>
      <span style="display:inline-flex; align-items:center; gap:6px;">
        <input type="date" id="execCustomStart"> 〜 <input type="date" id="execCustomEnd">
        <button class="csvbtn" id="execCustomApplyBtn" type="button" style="padding:4px 10px;">適用</button>
        <button class="printbtn" id="execCustomResetBtn" type="button" style="padding:4px 10px;">今月に戻す</button>
      </span>
      <span id="execCustomRangeLabel" style="font-size:12px; color:var(--text-sub);"></span>
    </div>
    <div class="note" style="margin-top:-6px; margin-bottom:16px;">
      集計期間は当月＋前月の日次事前集計（<code>DAILY_PERIODS</code>）を合算して再計算します。完工数は当月＋前月分の日次内訳に対応（それより前の期間は「—」表示）、エリア別実績・出退勤放置アラートは最新スナップショットのため引き続き期間に関わらず同じ値です。月をまたぐ期間を選んだ場合、進捗率（オンペース比）は終了日が属する月の日数を基準に計算するため参考値としてご覧ください。前期間比・取材候補／強化対象候補（個人）は日次データの単純合算では正確に再現できないためこのタブでは対象外です。
    </div>

    <h3 style="font-size:14px; margin:0 0 8px;">① 全体サマリー（目標→実績）</h3>
    <div class="card" style="margin-bottom:12px;"><div class="tablewrap"><table id="t-exec-summary"></table></div></div>
    <div class="card" style="margin-bottom:20px; padding:14px 18px;">
      <div style="font-size:13px; font-weight:700; margin-bottom:8px;">稼働人員数（目標<span id="hcRateTarget"></span>名を稼働率100%とした場合・集計方法別）</div>
      <div class="tablewrap"><table id="t-exec-hcrate"></table></div>
      <div class="note" style="margin-top:8px;">稼働人員数はアポ数・売上のように月内で積み上がり続ける値ではなく「その期間に1回でも稼働した人数（重複排除）」のため、経過日数で目標を按分する「オンペース比」を当てはめると実態と合いません（月初の数日でほぼ全員分が出揃うため）。ここでは目標人数を稼働率100%の基準とし、前日・前週・前月同日数の同条件と比較した推移のみで判断します。<br>
      <b>出勤打刻あり</b>＝Cyzenで明示的に「出勤」ボタンを押した人（押し忘れがあり最も過小カウントになりやすい）。<b>スポット作成あり</b>＝訪問先レコードを1件でも作成した人（実働に近い）。<b>ルート自動記録あり</b>＝アプリがバックグラウンドGPSを記録した人（出勤ボタン不要のため最も緩い基準）。3指標は独立集計のため合算や単純比較はできません（詳しくはSKILL.md参照）。</div>
    </div>

    <h3 style="font-size:14px; margin:0 0 8px;">② 週次サマリー（直近4週間推移）</h3>
    <div class="card" style="margin-bottom:10px;"><div class="tablewrap"><table id="t-exec-weekly"></table></div></div>
    <div id="kawakamiWeeklyCard" style="margin-bottom:20px;"></div>

    <h3 style="font-size:14px; margin:0 0 8px;">③ 月末着地予測</h3>
    <div class="note" id="execForecastMeta" style="margin-bottom:10px;"></div>
    <div class="tiles" id="execForecastTiles" style="margin-bottom:20px;"></div>

    <h3 style="font-size:14px; margin:0 0 8px;">④ 月内推移グラフ（成約数・完工数 日次累積）</h3>
    <div class="card" style="margin-bottom:20px; padding:16px;"><div id="execTrendChart"></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑤ KPIファネル（週次の転換率推移: アポ→商談→成約）</h3>
    <div class="card" style="margin-bottom:12px; padding:14px 18px;" id="execFunnelWeeklyTrend"></div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-exec-funnelweekly"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑥ エリア別 目標×実績</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-exec-area"></table></div></div>
    <div class="note" style="margin-bottom:20px;">
      本ダッシュボード（パートナー実績集計）は会社別データのみを保持しエリア別の実績内訳データソースを持たないため、実績列は現時点では表示できません（目標値のみ表示）。エリア別の実績は本体Cyzenダッシュボード（dashboard.html／エリア比較ビュー）を参照してください。
    </div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑦ KGI要因分析（ファネル比較: 目標転換率 vs 実績転換率）</h3>
    <div class="card" style="margin-bottom:12px; padding:20px 22px 8px;" id="execFunnelDiagram"></div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-exec-funnelcompare"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑧ 曜日別×時間帯別ヒートマップ（アポ獲得件数）</h3>
    <div class="card" style="margin-bottom:20px; padding:16px;"><div id="execHeatmap"></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑨ 課題×打ち手（AI分析サマリー欄）</h3>
    <div class="card" style="margin-bottom:8px;"><div class="tablewrap"><table id="t-exec-gap"></table></div></div>
    <div class="note">課題の要因分析・打ち手の効果見込みは定性判断を伴うため、ここでは目標とのギャップ数値のみ機械集計しています。文章での分析は data/ai_summary.json（AI分析サマリー）または手動での追記を想定した器です。</div>
  </div>

  <div id="p-tsuji" class="panel">
    <div class="note" id="tsujiMeta" style="margin-bottom:14px;">このタブは表示期間（日次/週次/月次）とは連動しない独立集計です。これまで毎週月曜朝に手動でお送りしていた実績CSV7点セットの内容を、日次自動更新のダッシュボードに統合したものです。集計期間は常に「直近の完了済み月曜〜日曜週」（今日がどの曜日でも自動で1つ前の週になります）。</div>

    <h3 style="font-size:14px; margin:0 0 8px;">① 企業別実績</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-company"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">② アポインター別実績</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-apo"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">③ クローザー別実績</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-closer"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">④ 稼働人員数（3指標比較）</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-hc3"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑤ 稼働人員数・会社別（出勤打刻ベース）</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-hc"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑥ 未稼働者一覧（マスタ登録済みだが期間内に出勤打刻なし）</h3>
    <div class="note" style="margin-bottom:8px;">人数が多い場合は先頭50名のみ表示します。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-unworked"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑦ 稼働×アポ クロス分析（GPSルート自動記録の稼働日数バケット別）</h3>
    <div class="note" style="margin-bottom:8px;">稼働はGPSルート自動記録ベース（出退勤打刻は押し忘れ・つけっぱなしが混在するため不採用）。対象母集団は期間内にGPS稼働1日以上またはアポ獲得1件以上のいずれかがある人。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-crosstab"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑧ ファネル月次推移（アポ数→商談数→成約数→完工数）</h3>
    <div class="note" style="margin-bottom:8px;">CCOK数(前確通過)はデータソース未特定のため含みません。商談数は9月〜3月がスケジュール表・4月以降がCyzen予定数。成約数・完工数は浜西さんからの入力値。当月分は進行中の速報値です。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-tsuji-funnel"></table></div></div>
  </div>

  <div id="p-camp" class="panel">
    <div class="note" id="campMeta" style="margin-bottom:14px;"></div>

    <h3 style="font-size:14px; margin:0 0 8px;">① グループ別サマリー（ロットワイラー組/柴犬組/ちわわ組）</h3>
    <div class="note" style="margin-bottom:8px;">合宿参加前に決めたグループ（6〜8月の生産性上位20%/中間60%/下位20%）ごとに、合宿前後で行動量・成果が変化したかを見ます。「改善者数」は生産性(円/所定稼働日)が前より上がった人数です。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-camp-groups"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">② 個人別 合宿前後比較（38名）</h3>
    <div class="note" style="margin-bottom:8px;">列ヘッダーをクリックすると並べ替えできます。生産性(円/所定稼働日)は入金1件の有無で大きく振れる指標のため、経過日数が浅いうちは参考程度に見てください。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-camp-members"></table></div></div>
  </div>

  <div id="p-newstarter" class="panel">
    <div class="note" id="nsMeta" style="margin-bottom:14px;"></div>
    <div class="tiles" id="nsTiles" style="margin-bottom:16px;"></div>

    <h3 style="font-size:14px; margin:0 0 8px;">① 増員月ごとの立ち上がり</h3>
    <div class="note" style="margin-bottom:8px;">「稼働記録あり」は登録後に出勤打刻かアポ獲得が1日以上ある人。「稼働中」は直近7日に稼働がある人。登録日はCyzenのアカウント作成日で、実際に営業を始めた日とずれることがあります。9月・10月の登録者は、登録からの日数が短いため、まだ判断できません。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-ns-funnel"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">② 月ごとの動き（増員月グループ合計）</h3>
    <div class="note" style="margin-bottom:8px;">各月の稼働日・アポ・成約（アポ成約／クロ成約）。10月は本日までです。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-ns-months"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">③ 会社別（7〜10月増員）</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-ns-company"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">④ 増員者の個人別（7〜10月）</h3>
    <div class="periodbar" style="margin-bottom:8px;">
      <span class="label">増員月</span>
      <div class="period-switch" id="nsCohortSwitch"></div>
      <span class="label" style="margin-left:12px;">状態</span>
      <div class="period-switch" id="nsStateSwitch"></div>
    </div>
    <div class="note" style="margin-bottom:8px;">休眠は稼働記録はあるが直近7日は動いていない人。未稼働は登録後に稼働記録がない人。列名をクリックで並べ替えできます。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-ns-people"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;">⑤ 9・10月に加わった新規パートナー</h3>
    <div class="note" style="margin-bottom:8px;">全メンバーの登録日が9/1以降の会社。Ximはキャンセルリサイクルの協業先で、通常のパートナーとは性質が異なります。</div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-ns-newcomp"></table></div></div>

    <div class="note">稼働＝出勤打刻＋アポ台帳の獲得日（キャンセル除く）。出勤を押さずに動く人は少なく出ます。アポ＝アポ台帳の後確通過。成約＝獲得報告データのアポインター名／クローザー名で集計（氏名の表記ゆれで拾えない人がいる可能性があります）。</div>
  </div>

  <div id="p-terakoya" class="panel">
    <div class="periodbar" style="margin-bottom:10px;">
      <span class="label">表示範囲</span>
      <div class="period-switch" id="terakoyaSessionSwitch"></div>
    </div>
    <div class="note" id="terakoyaMeta" style="margin-bottom:14px;"></div>
    <div class="tiles" id="terakoyaTiles" style="margin-bottom:16px;"></div>

    <h3 style="font-size:14px; margin:0 0 8px;" id="terakoyaOverallTitle">月別平均アポ数の推移（全参加者平均・1営業日あたり）</h3>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-terakoya-overall"></table></div></div>

    <h3 style="font-size:14px; margin:0 0 8px;" id="terakoyaMembersTitle">個人別 実績推移</h3>
    <div class="note" style="margin-bottom:8px;" id="terakoyaMembersNote">
      「傾向」は各自の初回参加月の前月（個人ベースライン）と直近月を比べたもの（研修回によって参加開始時期が違うため、全員一律の日付では比較できません）。列ヘッダーをクリックすると並べ替えできます。氏名クリックで日別実績を確認できます。
    </div>
    <div class="card" style="margin-bottom:20px;"><div class="tablewrap"><table id="t-terakoya-members"></table></div></div>
  </div>

  <div class="note">
    <b>集計方法</b>　アポ獲得数=「アポインター獲得履歴」の獲得日ベース行数（キャンセル含む）。成約数・売上=「獲得報告データ」のタイムスタンプ日ベース（アポインター名／クローザー名それぞれの所属会社に集計）。稼働人員数=Cyzen出勤報告（対象期間内に1回でも出勤打刻をした人数、同日複数回打刻は1名として重複排除・行動履歴の実移動確認は未実施の簡易集計）。会社名はCyzenユーザーマスタを一次ソースに解決。直販（株式会社Fit Founder）を含む全社版。<br>
    <b>達成者数について</b>　アポ達成者数=期間内に1件以上アポを獲得した人数（重複なし）。成約達成者数=アポインター視点・クローザー視点いずれかで1件以上成約した人数（重複なし・和集合）。稼働人員数（Cyzen出勤打刻）より達成者数の方が多くなるのは通常です——2026-07-28に実データで確認したところ、当月アポ獲得達成者のうち約4割（16社に分散、直販含む）がCyzenの「出勤」打刻を一度もしていませんでした。つまり稼働人員数はCyzen打刻ベースの過小カウントで、実際の稼働人数把握には達成者数の方が実態に近いと考えられます。<br>
    <b>期間切替について</b>　日次＝プルダウンで選んだ任意の日（当月1日〜本日の範囲・既定は本日）、週次＝直近の水曜日〜本日を1タームとした集計（水〜日の実行タームに合わせたもの）、月次＝今月1日〜本日、のそれぞれ期間内累計です。前期間比は、日次・月次は「集計期間と同じ日数の直前期間」、週次のみ「前週の同じ水〜日ターム（正確に7日前）」との比較です。<br>
    <b>強化対象の候補について</b>　役員会資料(2026/07/22)準拠で、測れる指標（アポ数・成約率の前期間比、成約率の絶対水準）だけから「強化対象」の候補理由を自動表示します。状態タグ／主因／次アクションはパートナー推進課が別途Google Sheetで手動運用する列で、自動判定を上書きするものではありません。<br>
    <b>取材候補の候補について</b>　アポインター／創蓄アポインター／クローザーの各ランキングに、成約数ランキング上位・前期間比の成長率が高い、の2点から「取材候補」を自動表示します。「稼働開始3ヶ月以内の新人」基準は入社日データが無いため未実装です（分かる範囲の指標のみで判定・断定はしません）。<br>
    <b>Slackトピックスについて</b>　#02_sh を含む全チャンネルから、日報フォーマットを最優先に、キーワードで定性的な投稿を抽出しています。種別分類は簡易ヒューリスティックのため誤分類の可能性があります。<br>
    <b>現時点の制約</b>　KINTONE契約実績（クーリングオフ・キャンセル・否決の内訳）は本ダッシュボードには未搭載（ログイン必須のためMVPでは対象外）。「成約÷アポ」は期間内の成約数を期間内のアポ獲得数で割った参考値で、そのアポが成約した割合（正味成約率）ではありません。前の期間に取ったアポの成約も分子に入るため、100%を超えることがあります。<br>
    <b>更新頻度</b>　毎朝7時に自動更新（月初〜前日の実績を反映）。今すぐ最新化したい場合はClaude（チャットまたはSlack）に「ダッシュボード更新して」と伝えてください。<br>
    <b>CSV出力・PDF保存について</b>　ブラウザの許可設定によりCSVが直接保存できない場合はtxt形式で保存されます（拡張子をcsvに変更してご利用ください）。印刷ダイアログが開かない環境では、Claudeに「PDFを作って」と伝えれば同内容の正式なPDFを作成できます。
  </div>
</div>

<div class="modal-overlay" id="drillModal">
  <div class="modal-box">
    <div class="modal-header">
      <div>
        <div class="modal-title" id="drillTitle"></div>
        <div class="modal-sub" id="drillSub"></div>
      </div>
      <button class="modal-close" id="drillClose" aria-label="閉じる">✕</button>
    </div>
    <div class="modal-body"><div id="drillExtra"></div><div class="tablewrap"><table id="drillTable"></table></div></div>
  </div>
</div>

<script>
const PERIODS = __PERIODS_JSON__;
const DAILY_PERIODS = __DAILY_PERIODS_JSON__;
const WEEKLY_PERIODS = __WEEKLY_PERIODS_JSON__;
const WEEKLY_PERIOD_LIST = __WEEKLY_PERIOD_LIST_JSON__;
const MONTHLY_PERIODS = __MONTHLY_PERIODS_JSON__;
const MONTHLY_PERIOD_LIST = __MONTHLY_PERIOD_LIST_JSON__;
const CONFIG = __CONFIG_JSON__;
const ATTENDANCE_ALERT = __ATTENDANCE_ALERT_JSON__;
const SHIFT_STATUS = __SHIFT_STATUS_JSON__;
const SHODAN_PIPELINE = __SHODAN_JSON__;
const DECLINING = __DECLINING_JSON__;
// 氏名(canon)→ATTENDANCE_ALERT.records の1レコード、を引けるルックアップ（人物詳細モーダル・
// 「出退勤が本日でない」フィルタで使う）。
const ATTENDANCE_BY_NAME = new Map(
  (ATTENDANCE_ALERT && ATTENDANCE_ALERT.records || []).map(r => [normNameJs(r.name), r])
);
const SLACK_TOPICS = __SLACK_TOPICS_JSON__;
const OUTREACH = __OUTREACH_JSON__;
const HOUJIN_CRM = __HOUJIN_CRM_JSON__;
const HOUJIN_WRITEBACK_URL = __HOUJIN_WRITEBACK_URL_JSON__;
const ROUTE_HISTORY = __ROUTE_HISTORY_JSON__;
const TREND = __TREND_JSON__;
const AI_SUMMARY = __AI_SUMMARY_JSON__;
const COMPLETION = __COMPLETION_JSON__;
// 月末着地予測（2026-09-21追加・build_forecast.py が算出）。従来の単純日割りを置き換える。
const FORECAST = __FORECAST_JSON__;
// 山中湖合宿(2026/09/14)前後比較（2026-09-22追加・build_camp_analysis.pyが算出）。
const CAMP_ANALYSIS = __CAMP_ANALYSIS_JSON__;
// FF寺子屋（隔週アポインター向け研修）累計参加者の月次実績推移（2026-09-24追加・build_terakoya_analysis.pyが算出）。
const TERAKOYA_ANALYSIS = __TERAKOYA_ANALYSIS_JSON__;
// 新規・増員者の立ち上がり（2026-10-11追加・build_newstarter.pyが算出）。
const NEWSTARTER = __NEWSTARTER_JSON__;
const KAKUHO = __KAKUHO_JSON__;
// Cyzen入力精度スコア（2026-10-07追加・build_input_accuracy.pyが週次で生成するdata/input_accuracy.json）。企業別タブに表示。
const INPUT_ACCURACY = __INPUT_ACCURACY_JSON__;
const URGENT_TARGETS = __URGENT_TARGETS_JSON__;
const TRAINING = __TRAINING_JSON__;
// 役員会（SH役職者定例）で正式決定した急落・下降ターゲット32名（2026-08-04追加）。氏名の表記ゆれを
// 吸収するため normNameJs()（Pythonのcompany_resolver.norm_name()相当）で正規化してキー化する。
const URGENT_TARGETS_BY_NAME = new Map(
  (URGENT_TARGETS.targets || []).map(t => [normNameJs(t.name), t])
);
const DOW_HOUR = __DOWHOUR_JSON__;
const TENURE = __TENURE_JSON__;
const TENURE_BY_NAME = new Map(
  Object.entries(TENURE.people || {}).map(([name, t]) => [normNameJs(name), t])
);
const TSUJI_WEEKLY = __TSUJI_WEEKLY_JSON__;
const TSUJI_CROSSTAB = __TSUJI_CROSSTAB_JSON__;
const FUNNEL_MONTHLY = __FUNNEL_MONTHLY_JSON__;
function tenureBucketLabel(bucket){
  return bucket === 'new' ? '🌱新人' : (bucket === 'mid' ? '中堅' : (bucket === 'veteran' ? 'ベテラン' : '—'));
}
function tenureCell(name){
  const t = TENURE_BY_NAME.get(normNameJs(name));
  if(!t) return '<span class="pill flat">不明</span>';
  return `<span title="Cyzenアカウント登録日を初稼働日の代理指標として使用">${tenureBucketLabel(t.bucket)}　${t.created_at}（${t.tenure_days}日）</span>`;
}
const COMPANY_TARGETS_DEFAULT = __COMPANY_TARGETS_JSON__;
const COMPANY_TARGETS_LOCK = __COMPANY_TARGETS_LOCK__;
const COMPANY_TARGETS_BY_MONTH = __COMPANY_TARGETS_BY_MONTH__;
const OVERALL_TARGETS = __OVERALL_TARGETS__;
const PERSONAL_TARGETS = __PERSONAL_TARGETS_JSON__;
const TERAKOYA_TARGETS = __TERAKOYA_TARGETS_JSON__;
// 端末に保存された目標は、フォーム集計の対象月が切り替わったら持ち越さない。
const COMPANY_TARGETS_STORAGE_KEY = OVERALL_TARGETS.month
  ? 'partnerDashboardCompanyTargets_v1_' + OVERALL_TARGETS.month
  : 'partnerDashboardCompanyTargets_v1';
function loadCompanyTargets(){
  let t = null;
  // ロック中は端末ごとの保存値を無視し、登録済みの目標(DEFAULT)だけを使う
  if(!COMPANY_TARGETS_LOCK.locked){
    try{ const raw = localStorage.getItem(COMPANY_TARGETS_STORAGE_KEY); if(raw) t = JSON.parse(raw); }catch(e){}
  }
  return Object.assign({}, COMPANY_TARGETS_DEFAULT, t);
}
function saveCompanyTargets(t){
  localStorage.setItem(COMPANY_TARGETS_STORAGE_KEY, JSON.stringify(t));
}
let COMPANY_TARGETS = loadCompanyTargets();
// 進捗率の計算に使う目標。月次ピッカーでその月を選んだときだけ、その月の目標を返す
// （当月＝COMPANY_TARGETS、過去月＝COMPANY_TARGETS_BY_MONTH）。日次・週次・カスタム期間は目標が月単位のため空（未設定表示）。
function companyTargetFor(company){
  // 日次・月内の期間指定は、その月の目標を使う（未設定表示を避ける）
  if(CURRENT_PERIOD !== 'month'){
    const b = signalBasis();
    return b ? (targetsForMonth(b.monthKey)[company] || {}) : {};
  }
  const latest = MONTHLY_PERIOD_LIST[MONTHLY_PERIOD_LIST.length - 1].key;
  if(CURRENT_MONTH_KEY === latest) return COMPANY_TARGETS[company] || {};
  const m = COMPANY_TARGETS_BY_MONTH[CURRENT_MONTH_KEY];
  return (m && m[company]) || {};
}

// 目標比に使う実績: 日次は選んだ日時点の月累計、期間指定は期間実績（どちらも月目標に対する割合）、月次は月累計
function achActual(company, key, fallbackRow){
  const ba = basisCompanyActual(company);
  return ba ? ba[key] : (fallbackRow ? fallbackRow[key] : 0);
}
function achSuffix(){
  const b = signalBasis();
  if(!b) return '';
  return b.kind === 'day' ? '・月累計' : (b.kind === 'range' ? '・対月目標' : '');
}
// ---- 信号（青/黄/赤）・標準進捗率・日次/週次の月目標への貢献度（2026-10-05追加） ----
// 標準進捗率 = 経過稼働日数 ÷ 当月稼働日数（月・火は休み。SlackのCanvasと同じ単純なカレンダー曜日ベース）。
// 信号: 🔵 達成率が標準進捗率以上 / 🟡 標準進捗率の半分以上・標準未満 / 🔴 標準進捗率の半分未満 / ⚪ 目標なし。
const OFF_WEEKDAYS = [1, 2];
function workdaysUpTo(y, m, day){
  let n = 0;
  for(let i = 1; i <= day; i++){ if(OFF_WEEKDAYS.indexOf(new Date(y, m - 1, i).getDay()) < 0) n++; }
  return n;
}
function standardProgressFor(monthKey, upToDateStr){
  const p = monthKey.split('/').map(Number);
  const dim = new Date(p[0], p[1], 0).getDate();
  const upto = (upToDateStr && upToDateStr.slice(0, 7) === monthKey) ? parseInt(upToDateStr.slice(8, 10), 10) : dim;
  const total = workdaysUpTo(p[0], p[1], dim);
  return total ? workdaysUpTo(p[0], p[1], upto) / total : null;
}
function signalFor(actual, target, std){
  if(!(target > 0) || std === null || std === undefined) return null;
  const prog = (actual || 0) / target;
  return prog >= std ? 'blue' : (prog >= std / 2 ? 'yellow' : 'red');
}
const SIGNAL_RANK = {red: 0, yellow: 1, blue: 2};
function worstSignal(list){
  const ls = list.filter(Boolean);
  if(!ls.length) return null;
  return ls.sort((a, b) => SIGNAL_RANK[a] - SIGNAL_RANK[b])[0];
}
function bestSignal(list){
  const ls = list.filter(Boolean);
  if(!ls.length) return null;
  return ls.sort((a, b) => SIGNAL_RANK[b] - SIGNAL_RANK[a])[0];
}
function signalPill(s, title){
  const m = {
    blue:   ['🔵 好調',       '#dbeafe', '#1e40af'],
    yellow: ['🟡 要注意',     '#fef3c7', '#92400e'],
    red:    ['🔴 要テコ入れ', '#fee2e2', '#991b1b'],
  };
  if(!s) return '<span class="pill flat">⚪ 目標なし</span>';
  return `<span class="pill" style="background:${m[s][1]}; color:${m[s][2]}; font-weight:700;" title="${title || ''}">${m[s][0]}</span>`;
}
function latestMonthKey(){ return MONTHLY_PERIOD_LIST[MONTHLY_PERIOD_LIST.length - 1].key; }
function targetsForMonth(monthKey){
  return monthKey === latestMonthKey() ? COMPANY_TARGETS : (COMPANY_TARGETS_BY_MONTH[monthKey] || {});
}
function companyPeriodContext(){
  if(CURRENT_PERIOD === 'month'){
    const ml = MONTHLY_PERIOD_LIST.find(x => x.key === CURRENT_MONTH_KEY);
    const std = standardProgressFor(CURRENT_MONTH_KEY, CURRENT_MONTH_KEY === latestMonthKey() ? (ml && ml.end) : null);
    return {mode: 'month', monthKey: CURRENT_MONTH_KEY, std: std};
  }
  if(CURRENT_PERIOD === 'day') return {mode: 'day', monthKey: CURRENT_DAY_DATE.slice(0, 7)};
  if(CURRENT_PERIOD === 'week'){
    // 月をまたぐ週は、週の終了日が属する月の目標を使う
    const w = WEEKLY_PERIOD_LIST.find(x => x.key === CURRENT_WEEK_KEY);
    return {mode: 'week', monthKey: ((w && w.end) || CURRENT_WEEK_KEY).slice(0, 7)};
  }
  return {mode: null};
}

// 稼働人員数（2026-10-05変更）: 各社がフォームで回答した「稼働予定者」の名簿(members)を目標人数とし、
// そのうち実際にCyzenの出退勤打刻（出勤報告）があった人数を実績とする。名簿の外で打刻した人は「予定外」として別掲。
// 稼働人員数の健康状態は「本日（月・火は休みなので直近の稼働日）に稼働予定者の何名が出退勤打刻したか」で見る
// （2026-10-07変更）。月累計だと予定者のほぼ全員が1回は稼働するため、状態の良し悪しが判断できない。
function headcountBaseDate(){
  // 日次を選んでいるときは、その日の稼働状況を見る（休みの月・火を選んだ場合もその日のまま）
  if(CURRENT_PERIOD === 'day' && CURRENT_DAY_DATE && DAILY_PERIODS[CURRENT_DAY_DATE]) return CURRENT_DAY_DATE;
  const dates = Object.keys(DAILY_PERIODS).sort();
  let k = dates.length - 1;
  while(k > 0){
    const p = dates[k].split('/').map(Number);
    if(OFF_WEEKDAYS.indexOf(new Date(p[0], p[1] - 1, p[2]).getDay()) < 0) break;
    k--;
  }
  return dates[k];
}
function memberHeadcount(d, company){
  const members = (targetsForMonth(headcountBaseDate().slice(0, 7))[company] || {}).members;
  if(!members || !members.length) return null;
  const date = headcountBaseDate();
  const rows = (DAILY_PERIODS[date] && DAILY_PERIODS[date].attendance_person_rows) || [];
  const attended = new Set(rows.map(r => normNameJs(r[0])));
  const memberSet = new Set(members.map(normNameJs));
  let actual = 0;
  const split = {apo: {t: 0, a: 0}, clo: {t: 0, a: 0}, apoAll: {t: 0, a: 0}};
  memberSet.forEach(n => {
    const on = attended.has(n);
    if(on) actual++;
    // 役割はCyzenのユーザータグ。クローザータグがあれば「クローザー兼務」、それ以外（役割不明を含む）は「アポインター専任」
    const t = TENURE_BY_NAME.get(n);
    const isClo = !!(t && (t.roles || []).indexOf('クローザー') >= 0);
    const g = isClo ? split.clo : split.apo;
    g.t++; if(on) g.a++;
    // アポインター稼働（兼務を含む）: アポインタータグを持つ人（役割不明も含める）
    const isApo = !t || (t.roles || []).indexOf('アポインター') >= 0 || !isClo;
    if(isApo){ split.apoAll.t++; if(on) split.apoAll.a++; }
  });
  const extra = rows.filter(r => r[1] === company && !memberSet.has(normNameJs(r[0]))).length;
  return {target: memberSet.size, actual: actual, extra: extra, date: date, split: split};
}
function headcountSplitHtml(mh){
  // クローザー（兼務）が在籍しないパートナーは内訳を出さない
  if(!mh || !mh.split || !mh.split.clo.t) return '';
  const row = (label, g) => {
    if(!g.t) return '';
    const sig = headcountSignal(g.a, g.t);
    const col = {blue:'#2563eb', yellow:'#d97706', red:'var(--danger)'}[sig];
    const pct = Math.round(g.a / g.t * 100);
    return `<div style="margin-top:6px; text-align:left; font-size:11.5px;">
      <div style="display:flex; justify-content:space-between; gap:8px;"><span>${label}</span><b style="color:${col}; font-variant-numeric:tabular-nums;">${g.a}/${g.t}名</b></div>
      <div style="height:6px; background:var(--border); border-radius:3px; overflow:hidden;"><div style="width:${pct}%; height:100%; background:${col};"></div></div></div>`;
  };
  return `<div style="margin-top:8px; padding-top:6px; border-top:1px solid var(--border); min-width:150px;">` +
    row('アポインター稼働（兼務含む）', mh.split.apoAll) +
    `<div style="margin-top:6px; font-size:11px; color:var(--text-sub); text-align:left;">内訳</div>` +
    row('　アポインター専任', mh.split.apo) + row('　クローザー兼務', mh.split.clo) + `</div>`;
}
function headcountSignal(actual, target){
  if(!(target > 0)) return null;
  const r = (actual || 0) / target;
  return r >= 0.8 ? 'blue' : (r >= 0.5 ? 'yellow' : 'red');
}
// ---- 信号の判定基準（2026-10-07変更）----
// 月次: 月累計 ÷ 月目標 を、その時点の標準進捗率と比べる。
// 日次: 選んだ日「時点」の月累計（月初〜その日）を、その日時点の標準進捗率と比べる（例: 10/6時点でここまでの進捗が良いか）。
// 月内の週次・カスタム期間: その期間の実績を、「その期間の稼働日÷当月稼働日」（期間内の標準進捗率）で按分した目標と比べる。
// 月をまたぐ期間や、日次データのない月は判定しない。
function workdaysBetween(y, m, d1, d2){ return workdaysUpTo(y, m, d2) - workdaysUpTo(y, m, d1 - 1); }
function signalBasis(){
  const mk2 = ymd => ymd.slice(0, 7);
  if(CURRENT_PERIOD === 'month'){
    const ctx = companyPeriodContext();
    return {kind: 'month', monthKey: ctx.monthKey, std: ctx.std, label: ''};
  }
  if(CURRENT_PERIOD === 'day'){
    const D = CURRENT_DAY_DATE, mk = mk2(D);
    if(!DAILY_PERIODS[mk + '/01']) return null;
    return {kind: 'day', monthKey: mk, std: standardProgressFor(mk, D), start: mk + '/01', end: D, label: D.slice(5) + '時点の月累計'};
  }
  const d = currentData();
  if((CURRENT_PERIOD === 'custom' || CURRENT_PERIOD === 'week') && d && d.start && d.end){
    const s = d.start.replaceAll('-', '/'), e = d.end.replaceAll('-', '/');
    if(mk2(s) !== mk2(e)) return null;
    const p = s.split('/').map(Number), e2 = e.split('/').map(Number);
    const total = workdaysUpTo(p[0], p[1], new Date(p[0], p[1], 0).getDate());
    const share = total ? workdaysBetween(p[0], p[1], p[2], e2[2]) / total : null;
    return {kind: 'range', monthKey: mk2(s), std: share, label: s.slice(5) + '〜' + e.slice(5) + 'の期間内'};
  }
  return null;
}
const _cumCache = {};
function basisCompanyActual(company){
  const b = signalBasis();
  if(!b) return null;
  if(b.kind === 'day'){
    const key = b.start + '_' + b.end;
    if(!_cumCache[key]){
      const m = new Map();
      Object.keys(DAILY_PERIODS).filter(x => x >= b.start && x <= b.end).forEach(x => {
        DAILY_PERIODS[x].companies.forEach(c => {
          const a = m.get(c.company) || {apo_kakutoku: 0, apo_seiyaku: 0, clo_seiyaku: 0};
          a.apo_kakutoku += c.apo_kakutoku; a.apo_seiyaku += c.apo_seiyaku; a.clo_seiyaku += c.clo_seiyaku;
          m.set(c.company, a);
        });
      });
      _cumCache[key] = m;
    }
    return _cumCache[key].get(company) || {apo_kakutoku: 0, apo_seiyaku: 0, clo_seiyaku: 0};
  }
  const c = currentData().companies.find(x => x.company === company);
  return c ? {apo_kakutoku: c.apo_kakutoku, apo_seiyaku: c.apo_seiyaku, clo_seiyaku: c.clo_seiyaku} : {apo_kakutoku: 0, apo_seiyaku: 0, clo_seiyaku: 0};
}
function basisTargets(company){
  const b = signalBasis();
  return b ? (targetsForMonth(b.monthKey)[company] || {}) : companyTargetFor(company);
}
function companySignalValue(c){
  const b = signalBasis();
  if(!b) return null;
  const t = targetsForMonth(b.monthKey)[c.company] || {};
  const a = basisCompanyActual(c.company);
  // 評価対象はアポ成約数・クロ成約数のうち「良い方」（アポ獲得数は評価に含めない）
  return bestSignal([signalFor(a.apo_seiyaku, t.apo_seiyaku, b.std), signalFor(a.clo_seiyaku, t.clo_seiyaku, b.std)]);
}
function companySignalCell(v, c){
  const b = signalBasis();
  if(!b) return '<span class="pill flat">—</span>';
  const std = b.std === null ? '—' : Math.round(b.std * 1000) / 10 + '%';
  return signalPill(v, `${b.label ? b.label + 'の' : ''}標準進捗率${std}に対する達成度（アポ成約・クロ成約のうち良い方）`);
}
function contribPct(c, metric, tkey){
  const ctx = companyPeriodContext();
  if(ctx.mode !== 'day' && ctx.mode !== 'week') return null;
  const t = (targetsForMonth(ctx.monthKey)[c.company] || {})[tkey];
  return t > 0 ? Math.round((c[metric] || 0) / t * 1000) / 10 : null;
}
function contribCell(c, metric, tkey){
  const ctx = companyPeriodContext();
  if(ctx.mode !== 'day' && ctx.mode !== 'week') return '<span class="pill flat">—</span>';
  const t = (targetsForMonth(ctx.monthKey)[c.company] || {})[tkey];
  if(!(t > 0)) return '<span class="pill flat">未設定</span>';
  const a = c[metric] || 0;
  const mp = MONTHLY_PERIODS[ctx.monthKey];
  const mc = mp && mp.companies.find(x => x.company === c.company);
  const cum = mc ? (mc[metric] || 0) : null;
  const pct = (a / t * 100).toFixed(1);
  return `<span title="この期間${a}件 / 月目標${t}件（当月累計${cum === null ? '—' : cum}件）">${pct}%` +
    (cum === null ? '' : `<span style="color:var(--text-sub); font-size:11px;">（月累計${(cum / t * 100).toFixed(1)}%）</span>`) + `</span>`;
}
// 成約の着地見込みの算出方法の説明（新方式が使えた日は内訳も出す）
function forecastMethodNote(){
  const s = (FORECAST.metrics || {}).seiyaku;
  const base = 'アポ数は、経過分は実績どおり、残りの日は曜日・祝日区分ごとの過去平均（直近6か月）を足し込んでいます。';
  const cb = s && s.combine;
  const todayTxt = cb && cb.today_remaining > 0 ? ` ＋ <b>今日の残り ${Math.round(cb.today_remaining)}件</b>（今日の報告は夜にかけて入るため、曜日の過去平均から今日の分を補っています）` : '';
  const bandTxt = cb && cb.band ? `幅は、過去の月（${cb.band.months.join('・')}）で同じ残り日数（${cb.band.bucket}）のときに、実績が見込みからどれだけずれたか（10〜90%の範囲：${(cb.band.q_low*100).toFixed(1)}%〜+${(cb.band.q_high*100).toFixed(1)}%）から計算しています。` : '';
  if(!s || s.method !== 'schedule' || !s.layers){
    return `着地見込みは、経過分は実績どおり、残りの日は曜日・祝日区分ごとの過去平均（直近6か月・成約は獲得報告データのある7月以降）を足し込んだシミュレーションです${todayTxt}。${s && s.fallback_reason ? `（成約は商談予定を使えなかったため曜日別ペースのみ：${escapeHtml(s.fallback_reason)}）` : ''}${bandTxt}`;
  }
  const l = s.layers, sc = l.schedule;
  if(cb && cb.schedule_forecast != null){
    return `成約の着地見込みは、<b>予定の積み上げ ${cb.schedule_forecast}件</b>（実績 ${l.actual}件 ＋ 今後${sc.days}日の商談予定 ${sc.booked}件 × 成約割合 ${(sc.rate*100).toFixed(1)}% ＝ ${Math.round(sc.value)}件 ＋ それ以降の${l.rest.days}日 ${Math.round(l.rest.value)}件）と <b>曜日別ペース ${cb.pace_forecast}件</b> の平均${todayTxt}です。予定の内訳は確定${sc.kakutei}・後確後${sc.kakugo}・仮予定${sc.kari}件。${bandTxt}${base}`;
  }
  return `成約の着地見込みは <b>実績 ${l.actual}件 ＋ 今後${sc.days}日の商談予定 ${sc.booked}件 × 成約割合 ${(sc.rate*100).toFixed(1)}% ＝ ${Math.round(sc.value)}件 ＋ それ以降の${l.rest.days}日 ${Math.round(l.rest.value)}件</b> の積み上げです。予定の内訳は確定${sc.kakutei}・後確後${sc.kakugo}・仮予定${sc.kari}件。幅は成約割合のぶれ（${(sc.rate_low*100).toFixed(1)}〜${(sc.rate_high*100).toFixed(1)}%）と直近3か月の水準の差から計算しています。比較用の旧方式の見込みは${s.legacy_forecast}件です。${base}`;
}
function renderOverallLanding(){
  const el = document.getElementById('overallLandingCard');
  if(!el) return;
  if(!FORECAST || !FORECAST.metrics || !FORECAST.asof){ el.style.display = 'none'; return; }
  const fm = FORECAST.asof.slice(0, 7);
  const std = standardProgressFor(fm, FORECAST.asof);
  const stretch = k => Object.values(COMPANY_TARGETS_DEFAULT).reduce((s, v) => s + ((v && v[k]) || 0), 0);
  const items = [
    {label: 'アポ獲得数', key: 'apo', target: stretch('apo') || null, reference: true,
     note: '参考値：全体のアポ目標は設けておらず、各社ストレッチ目標の合算を目安として表示'},
    {label: '成約数', key: 'seiyaku', target: (OVERALL_TARGETS.month === fm ? OVERALL_TARGETS.seiyaku : null),
     note: `目標＝全体目標（${OVERALL_TARGETS.note}）／各社ストレッチ目標の合算は${stretch('clo_seiyaku')}件`},
  ];
  const rows = items.map(it => {
    const m = FORECAST.metrics[it.key];
    if(!m) return '';
    const sig = it.reference ? null : signalFor(m.actual, it.target, std);
    const prog = it.target ? (m.actual / it.target * 100).toFixed(1) + '%' : '—';
    const land = it.target ? (m.forecast / it.target * 100).toFixed(0) + '%' : '—';
    const diff = (it.target && !it.reference) ? m.forecast - it.target : null;
    const diffTxt = diff === null ? '' : (diff >= 0 ? `（目標を約${diff}件上回る見込み）` : `（目標に約${-diff}件届かない見込み）`);
    const badge = m.verified
      ? `<span class="pill good" title="過去${(m.backtest||{}).n_months}か月でバックテスト">検証済 誤差±${(m.backtest||{}).mape}%</span>`
      : `<span class="pill flat" title="${escapeHtml(m.note || '学習期間が短く精度を検証できません')}">参考値</span>`;
    return `<tr>
      <td class="name">${it.label}<div style="font-size:11px; color:var(--text-sub); font-weight:400;">${it.note}</div></td>
      <td class="num">${m.actual.toLocaleString()}件</td>
      <td class="num">${it.target ? it.target.toLocaleString() + '件' + (it.reference ? '（参考）' : '') : '未設定'}</td>
      <td class="num">${prog}</td>
      <td>${it.reference ? '<span class="pill flat" title="全体のアポ目標がないため信号は出しません">— 参考</span>' : signalPill(sig, '標準進捗率に対する達成度')}</td>
      <td class="num"><b>${m.forecast.toLocaleString()}件</b>${m.forecast_low != null ? ` <span style="font-size:12px;">幅 ${m.forecast_low.toLocaleString()}〜${m.forecast_high.toLocaleString()}件</span>` : ''} <span style="color:var(--text-sub); font-size:11px;">（目標比${land}）${diffTxt}</span></td>
      <td>${badge}</td>
    </tr>`;
  }).join('');
  el.style.display = '';
  el.innerHTML = `<div style="font-weight:700; font-size:14px; color:var(--ink); margin-bottom:6px;">📈 スマートハウス事業全体の進捗と月末着地見込み（${fm.replace('/', '年')}月）</div>
    <div class="note" style="margin-bottom:10px;">基準日 <b>${FORECAST.asof}</b>／標準進捗率 <b>${std === null ? '—' : (std * 100).toFixed(1) + '%'}</b>（経過稼働日 ÷ 当月稼働日・月火は休み）。
      ${forecastMethodNote()}表示期間の切替とは連動しません。</div>
    <div class="tablewrap"><table><thead><tr><th>指標</th><th>実績（当月累計）</th><th>目標</th><th>進捗率</th><th>信号</th><th>月末着地見込み</th><th>精度</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
function targetAchieveCell(actual, target){
  if(target === null || target === undefined || target === '') return '<span class="pill flat">未設定</span>';
  const a = actual || 0;
  const rate = target > 0 ? Math.round(a/target*1000)/10 : null;
  const cls = rate === null ? 'flat' : (rate >= 100 ? 'good' : (rate >= 85 ? 'mid' : 'low'));
  return `<span class="pill ${cls}" title="実績${a} / 目標${target}">${rate===null?'—':rate+'%'}</span>`;
}
const TARGETS_DEFAULT = __TARGETS_DEFAULT_JSON__;
const TARGETS_STORAGE_KEY = 'partnerDashboardTargets_v1';
function loadTargets(){
  let t = null;
  try{ const raw = localStorage.getItem(TARGETS_STORAGE_KEY); if(raw) t = JSON.parse(raw); }catch(e){}
  const base = TARGETS_DEFAULT || {monthly:{}, area:{}, funnel_rate:{}};
  return {
    monthly: Object.assign({}, base.monthly, t && t.monthly),
    area: Object.assign({}, base.area, t && t.area),
    funnel_rate: Object.assign({}, base.funnel_rate, t && t.funnel_rate),
  };
}
function saveTargets(t){
  localStorage.setItem(TARGETS_STORAGE_KEY, JSON.stringify(t));
}
let TARGETS = loadTargets();
let CURRENT_PERIOD = 'month';
const DAILY_DATES = Object.keys(DAILY_PERIODS).sort().reverse();
let CURRENT_DAY_DATE = DAILY_DATES[0];
let CURRENT_WEEK_KEY = WEEKLY_PERIOD_LIST[WEEKLY_PERIOD_LIST.length - 1].key;
let CURRENT_MONTH_KEY = MONTHLY_PERIOD_LIST[MONTHLY_PERIOD_LIST.length - 1].key;
let CUSTOM_DATA = null; // ⑤ カスタム期間: 適用ボタンが押されるまではnull（月次にフォールバック）
// 企業別タブの会社スコープ（2026-08-04追加）: null=全社、会社名文字列=その会社に絞り込み中。
// 影響範囲は企業別タブの表示とダッシュボード上部のKPIタイルのみ（他のランキングタブは全社表示のまま）。
let COMPANY_SCOPE = null;

function currentData(){
  if(CURRENT_PERIOD === 'day') return DAILY_PERIODS[CURRENT_DAY_DATE];
  if(CURRENT_PERIOD === 'week') return WEEKLY_PERIODS[CURRENT_WEEK_KEY];
  if(CURRENT_PERIOD === 'custom') return CUSTOM_DATA || PERIODS.month;
  if(CURRENT_PERIOD === 'month') return MONTHLY_PERIODS[CURRENT_MONTH_KEY];
  return PERIODS[CURRENT_PERIOD];
}

// ⑤ カスタム期間: DAILY_PERIODS（当月＋前月・DAILY_LOOKBACK_MONTHS分の日次事前集計）をブラウザ側で合算する。
// 完工数・出退勤放置アラートは日別データを持たない最新スナップショットのため合算せず、
// alert関連の列（要対応/未打刻/正常・スポット作成数・最終出退勤）は「その期間に含まれる最新日の値」を
// そのまま使う（元々日付非依存の同じスナップショット値のため、合算しても矛盾は生じない）。
// 前期間比・個人の取材候補/強化対象候補は日次の単純合算からは正確に再現できないため空にする。
function buildCustomRangeData(startYMD, endYMD){
  const start = startYMD.replaceAll('-', '/');
  const end = endYMD.replaceAll('-', '/');
  const dates = Object.keys(DAILY_PERIODS).filter(d => d >= start && d <= end).sort();
  if(!dates.length) return null;

  const companyMap = new Map();
  const apoMap = new Map();
  const closerMap = new Map();
  const soutikuNames = new Set();
  const headcountByCompany = new Map();
  const totalHeadcountNames = new Set();
  const nameToCompany = new Map();
  let n_closing_in_period = 0;
  let visitsAvailable = false;
  const visitsTotal = {total_spots:0, new_visit_count:0, revisit_count:0, taimen_count:0, taimen_new_count:0, taimen_revisit_count:0};

  const ensureCompany = (c) => {
    if(!companyMap.has(c.company)){
      companyMap.set(c.company, {
        company: c.company, apo_kakutoku: 0, apo_seiyaku: 0, clo_seiyaku: 0, uriage: 0,
        headcount: null, apo_achiever_count: 0, seiyaku_achiever_count: 0,
        status_tag: c.status_tag, cause: c.cause, next_action: c.next_action,
        attendance_alert_needsaction: c.attendance_alert_needsaction,
        attendance_alert_noclockin: c.attendance_alert_noclockin, attendance_alert_ok: c.attendance_alert_ok,
        rank: 0, rank_change: null, delta_apo_kakutoku: null, delta_apo_pct: null,
        delta_clo_seiyaku: null, delta_clo_pct: null, delta_uriage: null, delta_uriage_pct: null, delta_rate: null,
        suggested_reasons: [],
      });
    }
    return companyMap.get(c.company);
  };

  dates.forEach(date => {
    const dp = DAILY_PERIODS[date];
    n_closing_in_period += dp.n_closing_in_period;
    if(dp.visits){
      visitsAvailable = true;
      visitsTotal.total_spots += dp.visits.total_spots;
      visitsTotal.new_visit_count += dp.visits.new_visit_count;
      visitsTotal.revisit_count += dp.visits.revisit_count;
      visitsTotal.taimen_count += dp.visits.taimen_count;
      visitsTotal.taimen_new_count += dp.visits.taimen_new_count;
      visitsTotal.taimen_revisit_count += dp.visits.taimen_revisit_count;
    }
    dp.companies.forEach(c => {
      const acc = ensureCompany(c);
      acc.apo_kakutoku += c.apo_kakutoku;
      acc.apo_seiyaku += c.apo_seiyaku;
      acc.clo_seiyaku += c.clo_seiyaku;
      acc.uriage += c.uriage;
    });
    (dp.attendance_person_rows || []).forEach(r => {
      const [name, company] = r;
      totalHeadcountNames.add(name);
      if(company) nameToCompany.set(name, company);
      if(!headcountByCompany.has(company)) headcountByCompany.set(company, new Set());
      headcountByCompany.get(company).add(name);
    });
    dp.apo_ranking.forEach(r => {
      const name = r[1];
      if(!apoMap.has(name)) apoMap.set(name, {name, company: r[2], apo_seiyaku: 0, apo_count: 0, spot: r[8], last_in: r[9], last_out: r[10], rec: r[11]});
      const a = apoMap.get(name);
      a.apo_seiyaku += r[3]; a.apo_count += r[4];
      a.spot = r[8]; a.last_in = r[9]; a.last_out = r[10]; a.rec = r[11];
    });
    dp.soutiku_ranking.forEach(r => soutikuNames.add(r[1]));
    dp.closer_ranking.forEach(r => {
      const name = r[1];
      if(!closerMap.has(name)) closerMap.set(name, {name, company: r[2], clo_seiyaku: 0, uriage: 0, spot: r[8], last_in: r[9], last_out: r[10], rec: r[11]});
      const c = closerMap.get(name);
      c.clo_seiyaku += r[3]; c.uriage += r[4];
      c.spot = r[8]; c.last_in = r[9]; c.last_out = r[10]; c.rec = r[11];
    });
  });

  headcountByCompany.forEach((set, company) => {
    const c = ensureCompany({company, status_tag:'', cause:'', next_action:'',
      attendance_alert_needsaction:null, attendance_alert_noclockin:null, attendance_alert_ok:null});
    c.headcount = set.size;
  });

  const apoAchieversByCo = new Map(), seiyakuAchieversByCo = new Map();
  apoMap.forEach(a => {
    if(a.apo_count > 0){ if(!apoAchieversByCo.has(a.company)) apoAchieversByCo.set(a.company, new Set()); apoAchieversByCo.get(a.company).add(a.name); }
    if(a.apo_seiyaku > 0){ if(!seiyakuAchieversByCo.has(a.company)) seiyakuAchieversByCo.set(a.company, new Set()); seiyakuAchieversByCo.get(a.company).add(a.name); }
  });
  closerMap.forEach(c => {
    if(c.clo_seiyaku > 0){ if(!seiyakuAchieversByCo.has(c.company)) seiyakuAchieversByCo.set(c.company, new Set()); seiyakuAchieversByCo.get(c.company).add(c.name); }
  });

  const companies = [...companyMap.values()];
  companies.forEach(c => {
    c.rate = c.apo_kakutoku ? Math.round(c.clo_seiyaku / c.apo_kakutoku * 1000) / 10 : null;
    c.apo_achiever_count = apoAchieversByCo.has(c.company) ? apoAchieversByCo.get(c.company).size : 0;
    c.seiyaku_achiever_count = seiyakuAchieversByCo.has(c.company) ? seiyakuAchieversByCo.get(c.company).size : 0;
  });
  companies.sort((a,b) => b.apo_kakutoku - a.apo_kakutoku);
  companies.forEach((c,i) => { c.rank = i+1; });

  const mkRanking = (map, fields) => {
    const rows = [...map.values()];
    rows.sort((a,b) => (b[fields.sortKey] - a[fields.sortKey]) || ((b.apo_count||0) - (a.apo_count||0)));
    return rows.map((r,i) => fields.toRow(r, i+1));
  };
  const apo_ranking = mkRanking(apoMap, {sortKey:'apo_seiyaku', toRow:(a,rank)=>[rank, a.name, a.company, a.apo_seiyaku, a.apo_count, [], [], false, a.spot, a.last_in, a.last_out, a.rec]});
  const soutiku_ranking = apo_ranking.filter(r => soutikuNames.has(r[1]));
  const closer_ranking = mkRanking(closerMap, {sortKey:'clo_seiyaku', toRow:(c,rank)=>[rank, c.name, c.company, c.clo_seiyaku, c.uriage, [], [], false, c.spot, c.last_in, c.last_out, c.rec]});

  const totals = {
    apo_kakutoku: companies.reduce((s,c)=>s+c.apo_kakutoku,0),
    apo_seiyaku: companies.reduce((s,c)=>s+c.apo_seiyaku,0),
    clo_seiyaku: companies.reduce((s,c)=>s+c.clo_seiyaku,0),
    uriage: companies.reduce((s,c)=>s+c.uriage,0),
    apo_achiever_count: new Set([...apoMap.values()].filter(a=>a.apo_count>0).map(a=>a.name)).size,
    seiyaku_achiever_count: new Set([
      ...[...apoMap.values()].filter(a=>a.apo_seiyaku>0).map(a=>a.name),
      ...[...closerMap.values()].filter(c=>c.clo_seiyaku>0).map(c=>c.name),
    ]).size,
  };

  const visits = visitsAvailable ? Object.assign({}, visitsTotal, {
    taimen_rate: visitsTotal.total_spots ? round1(visitsTotal.taimen_count / visitsTotal.total_spots * 100) : null,
  }) : null;

  return {
    start, end, n_closing_in_period, companies, apo_ranking, soutiku_ranking, closer_ranking,
    unresolved_apo: [], unresolved_clo: [], name_alerts: [], totals,
    attendance_person_rows: [...totalHeadcountNames].map(n=>[n, nameToCompany.get(n) || '', 1]),
    attendance_unresolved: [], total_headcount: totalHeadcountNames.size,
    prev_start: null, prev_end: null, prev_data_available: false,
    attendance_mismatch_people: null, visits,
  };
}

function yen(n){ return n.toLocaleString('ja-JP'); }
function round1(n){ return Math.round(n*10)/10; }
function pct(n){ return (n===null||n===undefined) ? '—' : n.toFixed(1)+'%'; }
function ratePill(v){
  if(v===null||v===undefined) return '<span class="pill flat">—</span>';
  const cls = v>=30 ? 'good' : v>=15 ? 'mid' : 'low';
  return `<span class="pill ${cls}">${v.toFixed(1)}%</span>`;
}
// 期間内の成約数÷期間内に取ったアポ数。前の期間のアポが成約すると分子だけに入り100%を超える（2026-12-09）。
function seiyakuPerApoCell(v){
  if(v!==null && v!==undefined && v>100) return `<span class="pill flat">${v.toFixed(1)}%</span><div class="reason-text">（期間外のアポを含む）</div>`;
  return ratePill(v);
}
function headcountCell(v){ return (v===null||v===undefined) ? '—' : String(v); }

function rankChangeCell(v){
  if(v===null||v===undefined) return '<span class="pill flat">NEW</span>';
  if(v>0) return `<span class="delta-up">▲${v}</span>`;
  if(v<0) return `<span class="delta-down">▼${Math.abs(v)}</span>`;
  return `<span class="pill flat">→</span>`;
}
function deltaCell(v, pctV){
  if(v===null||v===undefined) return '—';
  const sign = v>0?'+':'';
  const pctTxt = (pctV===null||pctV===undefined) ? '' : ` (${pctV>0?'+':''}${pctV.toFixed(1)}%)`;
  const cls = (pctV!==null && pctV!==undefined) ? (pctV<=CONFIG.diff_drop_pct?'delta-down':pctV>=CONFIG.diff_rise_pct?'delta-up':'') : '';
  return `<span class="${cls}">${sign}${v.toLocaleString('ja-JP')}${pctTxt}</span>`;
}
function deltaRateCell(v){
  if(v===null||v===undefined) return '—';
  const sign = v>0?'+':'';
  const cls = v<=CONFIG.rate_drop_pt ? 'delta-down' : v>=Math.abs(CONFIG.rate_drop_pt) ? 'delta-up' : '';
  return `<span class="${cls}">${sign}${v.toFixed(1)}pt</span>`;
}
const STATUS_PILL_CLASS = {'強化対象':'mid','要テコ入れ':'low','安定':'good','要フォロー':'mid','取材候補':'flat'};
function statusCell(c){
  if(c.status_tag){
    const cls = STATUS_PILL_CLASS[c.status_tag] || 'flat';
    return `<span class="pill ${cls}">${c.status_tag}</span>`;
  }
  if(c.suggested_reasons && c.suggested_reasons.length){
    return `<span class="pill candidate">強化対象(候補)</span><div class="reason-text">${escapeHtml(c.suggested_reasons.join(' / '))}</div>`;
  }
  return '<span class="pill flat">—</span>';
}
function interviewCell(reasons){
  if(!reasons || !reasons.length) return '<span class="pill flat">—</span>';
  return `<span class="pill interview">取材候補</span><div class="reason-text">${escapeHtml(reasons.join(' / '))}</div>`;
}
function reinforcementCell(reasons){
  if(!reasons || !reasons.length) return '<span class="pill flat">—</span>';
  return `<span class="pill candidate">強化対象(候補)</span><div class="reason-text">${escapeHtml(reasons.join(' / '))}</div>`;
}
// ============================================================
// BIチャート部品（2026-08-11追加・BIダッシュボード化フェーズ0）
// 外部ライブラリ非依存（Claude ArtifactのCSP制約のため）。各関数はデータ→SVG/HTML文字列を返す純粋関数。
// 色は既存のCSSデザイントークン（--success/--warn/--danger等）を再利用し、既存のratePill等と統一する。
// 詳細は .claude/skills/weekly-partner-ranking/BIダッシュボード化_仕様書.md 参照。
// ============================================================

// DAILY_PERIODSから直近N日分の値を日付昇順で取り出す（フェーズ2: KPIタイルのスパークライン用）。
// getterは DAILY_PERIODS[date] を受け取り数値を返す関数。日付キーはYYYY/MM/DD形式のため文字列ソートで昇順になる。
function dailyTrendSeries(getter, n=14){
  const dates = Object.keys(DAILY_PERIODS).sort().slice(-n);
  return dates.map(dt=>{
    try { const v = getter(DAILY_PERIODS[dt]); return (v===undefined) ? null : v; }
    catch(e){ return null; }
  });
}
// スパークライン: KPIカード脇の推移ミニグラフ
function sparkline(values, opts={}){
  const w = opts.width || 88, h = opts.height || 26, pad = 2;
  const vals = (values||[]).filter(v=>v!==null && v!==undefined);
  if(vals.length < 2) return `<svg width="${w}" height="${h}"></svg>`;
  const min = Math.min(...vals), max = Math.max(...vals);
  const range = (max - min) || 1;
  const stepX = (w - 2*pad) / (vals.length - 1);
  const yOf = v => h - pad - ((v - min) / range) * (h - 2*pad);
  const pts = vals.map((v,i)=>`${(pad + i*stepX).toFixed(1)},${yOf(v).toFixed(1)}`);
  const color = opts.color || 'var(--blue)';
  const lastX = pad + (vals.length-1)*stepX, lastY = yOf(vals[vals.length-1]);
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block; overflow:visible;">
    <polyline points="${pts.join(' ')}" fill="none" stroke="${color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${lastX.toFixed(1)}" cy="${lastY.toFixed(1)}" r="2.3" fill="${color}"/>
  </svg>`;
}

// バレットチャート: 実績値を目標値と1本の帯で比較（予実比較の省スペース表現）
// バレットチャート（2026-08-11・メインdashboard.html の showRep() 内 bar() ヘルパーに合わせて再設計）:
// 実績値を「目標に対する達成率(%)」の単一バーで表現する（旧: 実績と目標の2軸バーだったが、
// メインダッシュボードのシンプルな%塗りバー方式に統一）。
function bulletChart(actual, target, opts={}){
  const hasActual = actual !== null && actual !== undefined;
  const hasTarget = target !== null && target !== undefined;
  if(!hasActual) return `<span style="color:var(--text-xs); font-size:11px;">データなし</span>`;
  const fmt = v => opts.fmt ? opts.fmt(v) : v.toFixed(1);
  const unit = opts.unit || '';
  const pct = (hasTarget && target) ? Math.min(100, actual/target*100) : null;
  const ok = hasTarget ? actual >= target : true;
  const cls = !hasTarget ? '' : (ok ? 'success' : 'danger');
  const barW = pct===null ? 100 : pct;
  const pctColor = !hasTarget ? 'var(--text-sub)' : (ok ? 'var(--success)' : 'var(--danger)');
  return `<div style="min-width:150px;">
    <div style="display:flex; justify-content:space-between; font-size:10px; margin-bottom:3px;">
      <span style="color:var(--text-sub);">実${fmt(actual)}${unit} / 目標${hasTarget?fmt(target)+unit:'未設定'}</span>
      <span style="font-weight:700; color:${pctColor};">${pct===null?'—':pct.toFixed(0)+'%'}</span>
    </div>
    <div class="bi-progress-bar"><div class="bi-progress-fill ${cls}" style="width:${barW}%"></div></div>
  </div>`;
}

// ファネルチャート（2026-08-11・「ロードマップ風」で確定: 丸ノード＋点線の道＋各地点に実数バッジ）:
// 小宮山さんとの検討で、A案（道のりのイラスト表現）をベースにC案（数字を隠さず明示）を組み合わせる方針に確定。
// 抽象化した目安表現（ピクトグラム=B案）はこのファネルには使わず、実数をそのままバッジ表示する
// （このダッシュボードの「正確な数字をそのまま見せる」正直さの方針を優先）。
const FUNNEL_COLORS = ['#1A56DB','#2563EB','#3B82F6','#059669','#7C3AED'];
function funnelChart(stages, opts={}){
  const valid = (stages||[]).filter(s=>s.value!==null && s.value!==undefined);
  if(valid.length < 2) return `<div class="topic-empty">ファネルを描画するデータが不足しています。</div>`;
  const badBelow = opts.badBelow!==undefined ? opts.badBelow : 10;
  let html = '<div class="bi-journey">';
  valid.forEach((s,i)=>{
    const color = s.color || FUNNEL_COLORS[Math.min(i, FUNNEL_COLORS.length-1)];
    html += `<div class="bi-journey-step">
      <div class="bi-journey-node" style="background:${color};">${s.icon?escapeHtml(s.icon):''}</div>
      <div class="bi-journey-num">${s.value.toLocaleString('ja-JP')}</div>
      <div class="bi-journey-name">${escapeHtml(s.label)}</div>
    </div>`;
    if(i < valid.length-1){
      const cvr = valid[i].value ? (valid[i+1].value/valid[i].value*100) : 0;
      const bad = cvr < badBelow;
      html += `<div class="bi-journey-link">
        <div class="bi-journey-track"></div>
        <div class="bi-journey-cvr ${bad?'bad':''}">${cvr.toFixed(1)}%</div>
      </div>`;
    }
  });
  html += '</div>';
  return html;
}

// 人型ピクトグラム（2026-08-11追加・稼働人員数タイル専用）: 実数を隠さず併記した上で、
// 「実際に1人1人を数えている」指標（人数）だけに絵での量感表現を添える。
// アイコン1個＝端数を切り上げたunit人（既定10人）。数が多い場合はアイコン数を上限cap（既定12個）に丸める。
function personPictogram(count, opts={}){
  if(count===null || count===undefined || count<=0) return '';
  const unit = opts.unit || 10;
  const cap = opts.cap || 12;
  let n = Math.ceil(count/unit);
  n = Math.min(n, cap);
  const icons = '👤'.repeat(Math.max(1,n));
  const note = unit>1 ? `1人=約${unit}名` : '';
  return `<div class="bi-pictogram"><span class="bi-pictogram-icon">${icons}</span>${note?`<span class="bi-pictogram-note">${escapeHtml(note)}</span>`:''}</div>`;
}

// ヒートマップ: 2軸グリッドを角丸セル＋カラースケール＋凡例で表現（旧: セル背景色のみのプレーンテーブル）
function heatmapGrid(rowLabels, colLabels, matrix, opts={}){
  const cell = opts.cell || 27, labelW = opts.labelW || 56;
  const max = Math.max(1, ...rowLabels.flatMap(r => colLabels.map(c => (matrix[r] && matrix[r][c]) || 0)));
  const w = labelW + colLabels.length*cell + 10, headH = 20, h = headH + rowLabels.length*cell;
  const legendH = 30;
  const colorFor = v => `rgba(26,86,219,${(0.06 + Math.max(0,Math.min(1,v/max))*0.86).toFixed(2)})`;
  let svg = `<svg viewBox="0 0 ${w} ${h+legendH}" style="width:100%; max-width:${w+30}px; height:auto; font-family:inherit;">`;
  colLabels.forEach((c,ci)=>{
    svg += `<text x="${(labelW+ci*cell+cell/2).toFixed(1)}" y="12" text-anchor="middle" font-size="10" fill="var(--text-sub)">${escapeHtml(c)}</text>`;
  });
  rowLabels.forEach((r,ri)=>{
    const y = headH + ri*cell;
    svg += `<text x="${labelW-8}" y="${(y+cell/2+4).toFixed(1)}" text-anchor="end" font-size="11" font-weight="700" fill="var(--text)">${escapeHtml(r)}</text>`;
    colLabels.forEach((c,ci)=>{
      const v = (matrix[r] && matrix[r][c]) || 0;
      const x = labelW + ci*cell;
      const isHigh = v/max > 0.55;
      svg += `<rect x="${(x+1.5).toFixed(1)}" y="${(y+1.5).toFixed(1)}" width="${cell-3}" height="${cell-3}" rx="5" fill="${colorFor(v)}"/>`;
      if(v) svg += `<text x="${(x+cell/2).toFixed(1)}" y="${(y+cell/2+3.5).toFixed(1)}" text-anchor="middle" font-size="10" fill="${isHigh?'#fff':'var(--text)'}">${v}</text>`;
    });
  });
  const legendY = h + 18, legendX0 = labelW;
  svg += `<text x="${legendX0}" y="${legendY}" font-size="10" fill="var(--text-sub)">少ない</text>`;
  for(let i=0;i<12;i++){
    svg += `<rect x="${legendX0+38+i*9}" y="${legendY-9}" width="8" height="8" fill="${colorFor(max*i/11)}"/>`;
  }
  svg += `<text x="${legendX0+38+12*9+4}" y="${legendY}" font-size="10" fill="var(--text-sub)">多い</text>`;
  svg += `</svg>`;
  return svg;
}

// ポジション分析マトリックス（2026-08-11・メインdashboard.html の renderScatter()/.quad-label に合わせて再設計）:
// 象限の背景塗りをやめ、中央値の点線1本＋隅の注記ラベルのみに簡素化（メインダッシュボードの「量×質」散布図と同じ思想）。
// opts.sizeBy を渡すとバブルサイズを第3指標（p.size）でスケールする。
// points: [{name, x, y, size, highlight, tip}]。opts: {xLabel, yLabel, xMid, badCornerLabel, sizeBy, labelTopN}
function positionMatrix(points, opts={}){
  const w = opts.width || 460, h = opts.height || 300, padL = 40, padR = 18, padT = 22, padB = 32;
  const valid = (points||[]).filter(p=>p.x!==null && p.x!==undefined && p.y!==null && p.y!==undefined);
  if(!valid.length) return `<div class="topic-empty">プロットするデータがありません。</div>`;
  const xMax = opts.xMax || (Math.max(...valid.map(p=>p.x)) * 1.15) || 1;
  const yMax = opts.yMax || (Math.max(...valid.map(p=>p.y)) * 1.15) || 1;
  const xMid = opts.xMid !== undefined ? opts.xMid : median(valid.map(p=>p.x).filter(v=>v>0));
  const x0 = padL, x1 = w-padR, y0 = padT, y1 = h-padB;
  const X = v => x0 + (Math.max(0,Math.min(v,xMax))/xMax)*(x1-x0);
  const Y = v => y1 - (Math.max(0,Math.min(v,yMax))/yMax)*(y1-y0);
  const xm = X(xMid);
  const radiusFor = p => {
    if(!opts.sizeBy) return p.highlight ? 7 : 5;
    return Math.max(4, Math.min(14, Math.sqrt(Math.max(0,p.size||0)+1) * (opts.sizeScale||2.2)));
  };
  let svg = `<svg viewBox="0 0 ${w} ${h}" style="width:100%; max-width:${w}px; height:auto; overflow:visible;">`;
  for(let i=0;i<=4;i++){
    const yy = y1 - i/4*(y1-y0);
    svg += `<line x1="${x0}" y1="${yy.toFixed(1)}" x2="${x1}" y2="${yy.toFixed(1)}" stroke="#EEF2F7"/>`;
    svg += `<text x="${(x0-6).toFixed(1)}" y="${(yy+3).toFixed(1)}" font-size="9" fill="var(--text-xs)" text-anchor="end">${Math.round(yMax*i/4).toLocaleString('ja-JP')}</text>`;
  }
  if(xMid){
    svg += `<line x1="${xm.toFixed(1)}" y1="${y0}" x2="${xm.toFixed(1)}" y2="${y1}" stroke="#CBD5E1" stroke-dasharray="4,3"/>`;
  }
  svg += `<text x="${(x0+4).toFixed(1)}" y="${y0-8}" class="bi-quad-label">↑ ${escapeHtml(opts.yLabel||'')}</text>`;
  svg += `<text x="${(x1).toFixed(1)}" y="${h-6}" class="bi-quad-label" text-anchor="end">${escapeHtml(opts.xLabel||'')} →</text>`;
  if(opts.badCornerLabel){
    svg += `<text x="${(x1-4).toFixed(1)}" y="${(y1-8).toFixed(1)}" class="bi-quad-label" text-anchor="end" fill="var(--danger)">→ ${escapeHtml(opts.badCornerLabel)}</text>`;
  }
  valid.forEach(p=>{
    const cx = X(p.x), cy = Y(p.y);
    const r = radiusFor(p);
    const fill = p.highlight ? 'var(--blue)' : 'var(--blue-light)';
    svg += `<circle class="posmx-pt" data-company="${escapeHtml(p.name)}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" fill-opacity="${p.highlight?1:0.62}" stroke="#fff" stroke-width="1.2" style="cursor:pointer;"><title>${escapeHtml(p.name)}: ${escapeHtml(p.tip||'')}</title></circle>`;
  });
  const toLabel = valid.filter(p=>p.highlight);
  if(opts.labelTopN){
    valid.slice().sort((a,b)=>b.x-a.x).slice(0,opts.labelTopN).forEach(p=>{ if(!toLabel.includes(p)) toLabel.push(p); });
  }
  toLabel.forEach(p=>{
    const cx = X(p.x), cy = Y(p.y);
    svg += `<text x="${cx.toFixed(1)}" y="${(cy-radiusFor(p)-4).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="700" fill="var(--text)">${escapeHtml(p.name)}</text>`;
  });
  svg += `</svg>`;
  return svg;
}

// 円形ゲージ: 達成率をドーナツ型プログレスで表現
function gaugeRing(pctVal, opts={}){
  const size = opts.size || 56, stroke = opts.stroke || 6;
  const r = (size-stroke)/2, c = 2*Math.PI*r;
  const has = pctVal !== null && pctVal !== undefined;
  const p = Math.max(0, Math.min(100, has ? pctVal : 0));
  const color = !has ? 'var(--border)' : p>=100 ? 'var(--success)' : p>=85 ? 'var(--warn)' : 'var(--danger)';
  const offset = c*(1-p/100);
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
    <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="var(--border)" stroke-width="${stroke}"/>
    <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
      stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" stroke-linecap="round"
      transform="rotate(-90 ${size/2} ${size/2})"/>
    <text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="${(size*0.24).toFixed(1)}" font-weight="800" fill="var(--ink)">${has?Math.round(p)+'%':'—'}</text>
  </svg>`;
}

// 企業別ページのKPI進捗ゲージ（2026-08-31追加・小宮山さん依頼）。実績値を大きく見せつつ、
// リングの塗り具合と色（緑=達成/黄=あと一歩/赤=遅れ）で目標に対する進捗を直感的に示す。
// gaugeRing()（%だけを表示する小型版）とは別に、実績値そのものを主役にした大型カードとして作る。
function kpiGaugeCard(label, actual, target, fmt, tileKind, opts){
  opts = opts || {};
  if(target === null || target === undefined || target === '') return '';
  fmt = fmt || (v => (v===null||v===undefined) ? '—' : String(v));
  const size = opts.size || 132, stroke = opts.stroke || 12;
  const r = (size-stroke)/2, c = 2*Math.PI*r;
  const rate = target > 0 ? Math.round((actual||0)/target*1000)/10 : null;
  const p = Math.max(0, Math.min(100, rate===null?0:rate));
  // 信号（青/黄/赤）: 標準進捗率（経過稼働日÷当月稼働日）に対する達成度。月次表示のときだけ判定する。
  const gb = signalBasis();
  const std = gb ? gb.std : null;
  const sig = opts.sigFn ? opts.sigFn(actual, target) : signalFor(actual, target, std);
  const sigColor = {blue:'#2563eb', yellow:'#d97706', red:'var(--danger)'};
  const color = sig ? sigColor[sig] : (rate===null ? 'var(--border)' : rate>=100 ? 'var(--success)' : rate>=85 ? 'var(--warn)' : 'var(--danger)');
  const offset = c*(1-p/100);
  const sigHtml = sig
    ? `<div style="margin-top:6px;">${signalPill(sig, '標準進捗率に対する達成度')}</div><div style="font-size:11px; color:var(--text-sub); margin-top:2px;">${opts.sigNote ? opts.sigNote : (gb && gb.label ? gb.label + '／' : '') + '標準進捗率 ' + Math.round(std*1000)/10 + '%'}</div>`
    : '';
  const clickAttr = tileKind ? ` data-tile="${tileKind}"` : '';
  const clickCls = tileKind ? ' clickable' : '';
  return `<div class="kpi-gauge${clickCls}"${clickAttr}>
    <div class="kpi-gauge-label">${escapeHtml(label)}</div>
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="var(--border)" stroke-width="${stroke}"/>
      <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
        stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" stroke-linecap="round"
        transform="rotate(-90 ${size/2} ${size/2})"/>
      <text x="50%" y="45%" text-anchor="middle" dominant-baseline="central" font-size="${opts.size ? 16 : 19}" font-weight="800" fill="var(--ink)">${fmt(actual)}</text>
      <text x="50%" y="65%" text-anchor="middle" dominant-baseline="central" font-size="${opts.size ? 11 : 12}" font-weight="700" fill="${color}">${rate===null?'—':rate+'%'}</text>
    </svg>
    <div class="kpi-gauge-target">${opts.targetLabel || '目標'} ${fmt(target)}</div>
    ${sigHtml}${opts.extraHtml || ''}
  </div>`;
}

// 役員会（SH役職者定例）で正式決定した急落・下降ターゲット32名バッジ（2026-08-04追加）。
// 上のreinforcementCell（自動判定の「候補」）とは別枠——こちらは会議で正式に決定済みの確定リストであることを
// 明示するため、ラベルも「候補」ではなく「役員会ターゲット」にしている。
function urgentTargetCell(name){
  const t = URGENT_TARGETS_BY_NAME.get(normNameJs(name));
  if(!t) return '<span class="pill flat">—</span>';
  const catCls = t.category === '急落' ? 'low' : 'mid';
  const trained = t.training_20260730_attended ? '✅7/30研修参加' : '❌7/30研修欠席';
  const prio = t.priority_followup ? '<span class="pill attendance-abandoned" style="margin-left:4px;">🚨最優先フォロー</span>' : '';
  const companyTxt = t.company_confirmed ? '' : `（会社名未確認・自動推定:${escapeHtml(t.company_auto_resolved||'—')}）`;
  return `<span class="pill ${catCls}">🎯役員会ターゲット:${t.category}(#${t.rank_in_category})</span>${prio}` +
    `<div class="reason-text">6月${t.june_apo}件→8月目標${t.august_target}件・${trained}${companyTxt}</div>`;
}
function attendanceCell(v){
  // v = {legacy: bool, rec: {attendance_status, note, alert} | null}
  const rec = v && v.rec;
  if(rec){
    const status = rec.attendance_status || '';
    if(status.indexOf('出勤放置中')>=0){
      return `<span class="pill attendance-abandoned">🚨 出勤放置中</span><div class="reason-text">${escapeHtml(rec.note||'')}</div>`;
    }
    if(status.indexOf('完全退勤漏れ')>=0){
      return `<span class="pill attendance-abandoned">🚨 完全退勤漏れ</span><div class="reason-text">1〜7月の中で一度も退勤打刻が行われていません</div>`;
    }
    if(status.indexOf('出勤打刻なし')>=0){
      return `<span class="pill attendance-noclock">⚪️ 出勤打刻なし</span><div class="reason-text">アプリでの出勤打刻履歴なし（スポット作成のみ等）</div>`;
    }
    if(status.indexOf('正常')>=0){
      return `<span class="pill attendance-ok">✅ 正常</span><div class="reason-text">退勤完了済み</div>`;
    }
    return '<span class="pill flat">—</span>';
  }
  if(v && v.legacy){
    return `<span class="pill mismatch">⚠ 出勤打刻なし</span><div class="reason-text">実績はあるが、この期間中に一度もCyzen出勤打刻がありません</div>`;
  }
  return '<span class="pill flat">データなし</span>';
}
function spotCountCell(v){
  return (v===null||v===undefined) ? '—' : String(v)+'件';
}
function lastInOutCell(v){
  if(!v || (!v.last_in && !v.last_out)) return '—';
  const inS = v.last_in || '—', outS = v.last_out || '—';
  return `<span title="${escapeHtml('出勤: '+inS+' / 退勤: '+outS)}">${escapeHtml(outS)}</span>`;
}
function attendanceAlertOf(v){
  // フィルタ用: rec.alert('要対応'/'未打刻'/'正常')を返す。recが無ければnull。
  return (v && v.rec) ? v.rec.alert : null;
}
// 人物詳細モーダル（openPersonDetail）用: ATTENDANCE_ALERT.recordsから該当者の出退勤情報・
// 報告日ズレ有無を1行のHTMLにまとめる（2026-08-10・小宮山さんの依頼＝全員の最新出退勤日時を
// 記録し、クリックで見られるようにする、に対応）。
function attendanceDetailHtml(name){
  const rec = ATTENDANCE_BY_NAME.get(normNameJs(name));
  if(!rec) return '<div style="margin-top:6px; color:var(--text-sub);">出退勤データなし（Cyzen出勤/勤務終了報告の対象期間に記録がありません）</div>';
  const alertCls = rec.alert==='要対応' ? 'attendance-abandoned' : rec.alert==='未打刻' ? 'attendance-noclock' : 'attendance-ok';
  const alertIcon = rec.alert==='要対応' ? '🚨' : rec.alert==='未打刻' ? '⚪️' : '✅';
  const stale = isStaleToday({last_in: rec.last_in, last_out: rec.last_out});
  const staleBadge = stale ? '<span class="pill mismatch" style="margin-left:6px;">🗓 本日出退勤なし</span>' : '';
  const mismatchBadge = rec.report_mismatch
    ? `<span class="pill mismatch" style="margin-left:6px;">⚠ ${escapeHtml(rec.report_kind||'報告')}提出日(${escapeHtml((rec.last_report||'').slice(0,10))})に出退勤記録なし</span>` : '';
  return `<div style="margin-top:8px; padding-top:8px; border-top:1px solid var(--border); font-size:12.5px;">
    <span class="pill ${alertCls}">${alertIcon} ${escapeHtml(rec.attendance_status||rec.alert||'—')}</span>${staleBadge}${mismatchBadge}
    <div style="margin-top:4px; color:var(--text-sub);">最新出勤: ${escapeHtml(rec.last_in||'—')}／最新退勤: ${escapeHtml(rec.last_out||'—')}${rec.note?'／'+escapeHtml(rec.note):''}</div>
  </div>`;
}
const attFilterState = {apo:'', soutiku:'', closer:''};
const tableSearchState = {apo:'', soutiku:'', closer:''};
// 出退勤の最新打刻日が「本日」でない（＝Slackで出退勤の確認・報告を促すべき）かどうかを判定する。
// lastInOut: {last_in, last_out}（'YYYY-MM-DD HH:MM:SS'形式の生文字列 or ''）。
function isStaleToday(lastInOut){
  const today = DAILY_DATES[0]; // 'YYYY/MM/DD'
  if(!today) return false;
  const todayHyphen = today.replaceAll('/','-');
  const inDate = lastInOut && lastInOut.last_in ? lastInOut.last_in.slice(0,10) : '';
  const outDate = lastInOut && lastInOut.last_out ? lastInOut.last_out.slice(0,10) : '';
  if(!inDate && !outDate) return true; // 出退勤記録が一件も無い＝当然「本日ではない」
  return inDate !== todayHyphen && outDate !== todayHyphen;
}
function searchMatches(name, company, term){
  if(!term) return true;
  const t = term.trim().toLowerCase();
  if(!t) return true;
  return (String(name||'').toLowerCase().includes(t)) || (String(company||'').toLowerCase().includes(t));
}

function renderTable(tableId, columns, rows, opts={}){
  const table = document.getElementById(tableId);
  let sortCol = opts.defaultSort ?? 0;
  let sortDir = -1;
  function draw(){
    const sorted = [...rows].sort((a,b)=>{
      const av=a[sortCol], bv=b[sortCol];
      if(typeof av === 'number' && typeof bv === 'number') return (av-bv)*sortDir;
      return String(av).localeCompare(String(bv),'ja')*sortDir;
    });
    let thead = '<thead><tr>' + columns.map((c,i)=>
      `<th class="${c.num?'num':''} ${i===sortCol?'sorted':''}" data-i="${i}">${c.label}<span class="arrow">${i===sortCol?(sortDir>0?'▲':'▼'):'▲▼'}</span></th>`
    ).join('') + '</tr></thead>';
    let tbody = '<tbody>' + sorted.map(r=>{
      const isDirect = opts.directCheck ? opts.directCheck(r) : false;
      const clickable = opts.rowClick ? 'clickable' : '';
      const sigCls = opts.rowClassFn ? (opts.rowClassFn(r) || '') : '';
      return `<tr class="${isDirect?'direct':''} ${clickable} ${sigCls}">` + columns.map((c,i)=>{
        const v = r[i];
        let out = v;
        if(c.fmt) out = c.fmt(v, r);
        const csv = c.exportRaw ? ` data-csv-value="${escapeHtml(v)}"` : '';
        return `<td class="${c.num?'num':''} ${c.cls||''}"${csv}>${out}</td>`;
      }).join('') + '</tr>';
    }).join('') + '</tbody>';
    table.innerHTML = thead + tbody;
    table.querySelectorAll('thead th').forEach(th=>{
      th.addEventListener('click', ()=>{
        const i = parseInt(th.dataset.i);
        if(i===sortCol) sortDir *= -1; else { sortCol=i; sortDir=-1; }
        draw();
      });
    });
    if(opts.rowClick){
      table.querySelectorAll('tbody tr').forEach((tr,i)=>{
        tr.addEventListener('click', ()=> opts.rowClick(sorted[i]));
      });
    }
  }
  draw();
}

const PERSONAL_KPI_METRICS = [
  {label:'アポ獲得', key:'apo', actualKey:'apo_kakutoku'},
  {label:'アポ成約', key:'apo_seiyaku', actualKey:'apo_seiyaku'},
  {label:'クロ成約', key:'clo_seiyaku', actualKey:'clo_seiyaku'},
];
const PERSONAL_TARGETS_BY_NAME = new Map();
for(const [company, entry] of Object.entries(PERSONAL_TARGETS?.companies || {})){
  for(const member of entry?.members || []){
    const key = normNameJs(member.name);
    if(!PERSONAL_TARGETS_BY_NAME.has(key)) PERSONAL_TARGETS_BY_NAME.set(key, []);
    PERSONAL_TARGETS_BY_NAME.get(key).push({company, member});
  }
}
function personalTargetFor(name, company, companyOnly = false){
  const matches = PERSONAL_TARGETS_BY_NAME.get(normNameJs(name)) || [];
  return matches.find(t => t.company === company) || (!companyOnly && matches.length === 1 ? matches[0] : null);
}
function personalGoal(member, key){
  return key === 'clo_seiyaku' && member?.role !== 'closer' ? null : member?.[key];
}
function hasPersonalGoal(member){
  return PERSONAL_KPI_METRICS.some(({key}) => personalGoal(member, key) != null);
}
function personalActuals(periods){
  const byCompany = new Map();
  function countsFor(r){
    const company = r[2], name = normNameJs(r[1]);
    if(!byCompany.has(company)) byCompany.set(company, new Map());
    const people = byCompany.get(company);
    if(!people.has(name)) people.set(name, {apo:0, apo_seiyaku:0, clo_seiyaku:0});
    return people.get(name);
  }
  for(const d of periods){
    for(const r of d.apo_ranking || []){
      const counts = countsFor(r);
      counts.apo += r[4] || 0;
      counts.apo_seiyaku += r[3] || 0;
    }
    for(const r of d.closer_ranking || []){
      countsFor(r).clo_seiyaku += r[3] || 0;
    }
  }
  return byCompany;
}
function personalMonthToDate(month, end){
  const start = month + '/01';
  if(!DAILY_PERIODS[start] || !DAILY_PERIODS[end]) return null;
  return Object.keys(DAILY_PERIODS).filter(date => date >= start && date <= end).sort()
    .map(date => DAILY_PERIODS[date]);
}
function personalTargetMonthMatches(d){
  const month = PERSONAL_TARGETS?.month;
  return !!month && d?.start?.slice(0, 7) === month && d?.end?.slice(0, 7) === month;
}
function personalTableBasis(d){
  if(!PERSONAL_TARGETS_BY_NAME.size || !personalTargetMonthMatches(d)) return null;
  if(CURRENT_PERIOD === 'day' || CURRENT_PERIOD === 'week'){
    const month = PERSONAL_TARGETS.month;
    const periods = personalMonthToDate(month, d.end);
    if(!periods) return null;
    return {
      actuals: personalActuals(periods),
      std: standardProgressFor(month, d.end),
      note: `個人KPIの達成率は ${d.end.slice(5)} 時点の月累計 ÷ 月目標。1段目の選択期間実績で並び替えます。`,
    };
  }
  return {
    std: signalBasis()?.std,
    note: CURRENT_PERIOD === 'custom'
      ? '個人KPIの達成率は選択期間の実績 ÷ 月目標。色はその期間の標準進捗率で判定します。'
      : '個人KPIの達成率は表示月の月累計 ÷ 月目標。',
  };
}
function renderPersonalTableNote(id, basis){
  const el = document.getElementById(id);
  el.hidden = !basis;
  el.textContent = basis?.note || '';
}
function personalRate(actual, target, std){
  const signal = signalFor(actual, target, std);
  return `<span class="personal-kpi-rate" data-signal="${signal || ''}">${pct(100 * actual / target)}</span>`;
}
function personalTableCell(actual, name, company, key, basis, companyOnly = false){
  if(!basis) return actual;
  const entry = personalTargetFor(name, company, companyOnly);
  const target = personalGoal(entry?.member, key);
  if(!(target > 0)) return target === 0 ? `${actual} <small class="personal-kpi-target">目標0</small>` : actual;
  const cumulative = basis.actuals;
  const compared = cumulative ? cumulative.get(company)?.get(normNameJs(name))?.[key] ?? 0 : actual;
  const result = `${compared} <span class="personal-kpi-target">/ ${target}</span> ${personalRate(compared, target, basis.std)}`;
  return cumulative ? `${actual}<small class="personal-kpi-cumulative">月累計 ${result}</small>` : result;
}

function renderPersonalKpi(){
  const note = document.getElementById('personalKpiNote');
  const content = document.getElementById('personalKpiContent');
  const {month, companies = {}, unanswered = []} = PERSONAL_TARGETS || {};
  content.hidden = !month;
  if(!month){
    note.textContent = '個人KPIの目標データは未設定です。';
    return;
  }

  // 上部の期間ピッカーと独立して、データ更新日時点の月累計で比較する。
  const actual = PERIODS.month;
  const actualMonth = actual?.end?.slice(0, 7);
  const canCompare = actual?.start?.slice(0, 7) === month && actualMonth === month;
  const std = canCompare ? standardProgressFor(month, actual.end) : null;
  const pct = v => (100 * v).toFixed(1) + '%';
  note.textContent = canCompare
    ? `${month}の月累計（${actual.end}時点）　標準進捗率 ${pct(std)}（月・火休み）`
    : `目標月（${month}）と実績月（${actualMonth || 'データなし'}）が異なるため、実績と進捗率は表示できません。`;

  const filter = document.getElementById('personalCompanyFilter');
  const names = [...new Set([...Object.keys(companies), ...unanswered])].sort((a,b)=>a.localeCompare(b,'ja'));
  if(filter.options.length === 1){
    filter.insertAdjacentHTML('beforeend', names.map(name =>
      `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`
    ).join(''));
  }
  const shown = filter.value ? [filter.value] : names;
  const companyTargets = OVERALL_TARGETS.month === month || !OVERALL_TARGETS.month
    ? COMPANY_TARGETS_DEFAULT : (COMPANY_TARGETS_BY_MONTH[month] || {});
  const companyActuals = new Map((canCompare ? actual.companies : []).map(c => [c.company, c]));
  const memberActuals = canCompare ? personalActuals([actual]) : null;
  const metrics = PERSONAL_KPI_METRICS;
  const companyCol = {label:'会社', fmt:escapeHtml};
  const display = v => v ?? 'ー';
  const summaryRows = [];
  const memberRows = [];
  for(const company of shown){
    const entry = companies[company];
    const members = entry?.members || [];
    const companyGoal = companyTargets[company];
    const companyActual = companyActuals.get(company);
    const totals = metrics.map(({key, actualKey}) => {
      const values = members.map(m => personalGoal(m, key)).filter(v => v != null);
      const total = values.length ? values.reduce((sum, v) => sum + v, 0) : null;
      return [canCompare ? companyActual?.[actualKey] ?? 0 : null, companyGoal?.[key], total].map(display).join(' / ');
    });
    summaryRows.push([company, entry ? '回答あり' : '未回答', ...totals]);

    for(const member of members){
      const memberCounts = memberActuals?.get(company)?.get(normNameJs(member.name));
      const counts = metrics.map(({key}) => canCompare ? memberCounts?.[key] ?? 0 : null);
      const goals = metrics.map(({key}) => personalGoal(member, key));
      // -1 は目標なし・月不一致の行を進捗順で末尾に置くための並び替え用の値。
      const ratios = goals.map((goal, i) => canCompare && goal > 0 ? counts[i] / goal : -1);
      const eligible = ratios.filter(r => r >= 0);
      const lowest = eligible.length ? Math.min(...eligible) : -1;
      memberRows.push([company, member.name, member.role === 'closer' ? 'クローザー' : 'アポインター',
        ...ratios, lowest, {counts, goals}]);
    }
  }

  renderTable('t-personal-summary', [companyCol, {label:'回答状況'}, ...metrics], summaryRows);
  const memberCols = metrics.map(({label}, i) => ({
    label, fmt:(ratio, row) => {
      const {counts, goals} = row.at(-1);
      return [display(counts[i]), display(goals[i]), ratio >= 0 ? pct(ratio) : 'ー'].join(' / ');
    },
  }));
  const columns = [companyCol, {label:'氏名', fmt:escapeHtml}, {label:'役割'}, ...memberCols,
    {label:'信号', fmt:ratio => ratio < 0 ? 'ー' : signalPill(signalFor(ratio, 1, std), `最低進捗率 ${pct(ratio)}`)},
  ];
  renderTable('t-personal', columns, memberRows, {defaultSort:columns.length - 1});
  document.getElementById('personalKpiEmpty').textContent = memberRows.length ? '' : '個人目標の回答がありません。';
  renderTerakoyaTargets();
}

// 寺子屋対象者の今月の生産性（月累計）。対象者の判定は11月分で固定、生産性は最新の月次データから計算する。
// 生産性＝アポインターはアポ獲得÷稼働日、クローザーはクロ成約÷稼働日（稼働日＝当月の出勤打刻のある日数）。
function renderTerakoyaTargets(){
  const block = document.getElementById('terakoyaTargetsBlock');
  const members = TERAKOYA_TARGETS?.members || [];
  block.hidden = !members.length;
  if(!members.length) return;
  const actual = PERIODS.month;
  const label = actual?.end ? actual.end.slice(5) : '';
  const days = new Map((actual?.attendance_person_rows || []).map(r => [normNameJs(r[0]), r[2] || 0]));
  const apo = new Map(), clo = new Map();
  for(const r of actual?.apo_ranking || []) apo.set(normNameJs(r[1]), (apo.get(normNameJs(r[1])) || 0) + (r[4] || 0));
  for(const r of actual?.closer_ranking || []) clo.set(normNameJs(r[1]), (clo.get(normNameJs(r[1])) || 0) + (r[3] || 0));
  const avg = TERAKOYA_TARGETS.avg || {};
  const filterVal = document.getElementById('personalCompanyFilter').value;
  const goalMonthOk = PERSONAL_TARGETS?.month && actual?.start?.slice(0, 7) === PERSONAL_TARGETS.month;
  const rows = [];
  for(const m of members){
    if(filterVal && m.company !== filterVal) continue;
    const key = normNameJs(m.name);
    const closer = m.role === 'closer';
    const d = days.get(key) || 0;
    const count = (closer ? clo : apo).get(key) || 0;
    const rate = d > 0 ? count / d : null;
    const base = avg[m.role];
    const ratio = rate === null || !base ? -1 : rate / base;
    const target = goalMonthOk ? personalTargetFor(m.name, m.company) : null;
    const goalKey = closer ? 'clo_seiyaku' : 'apo';
    const goal = personalGoal(target?.member, goalKey);
    rows.push([m.company, m.name, m.owner, closer ? 'クローザー' : 'アポインター', m.cls, d, count, rate ?? -1, ratio,
      m.base_rate, goal != null ? count / goal : -1, {goal, closer}]);
  }
  const rateTxt = v => v < 0 ? 'ー' : v.toFixed(2);
  const clsCls = {A:'low', B:'mid', C:'flat', D:'flat'};
  const columns = [
    {label:'会社', fmt:escapeHtml}, {label:'氏名', fmt:escapeHtml}, {label:'KPIオーナー', fmt:escapeHtml}, {label:'役割'},
    {label:'区分', fmt:v => `<span class="pill ${clsCls[v] || 'flat'}">${v}</span>`},
    {label:'今月の稼働日', num:true, fmt:v => v || '0'},
    {label:'今月の実績', num:true, fmt:(v, r) => `${v}<small class="personal-kpi-target"> ${r.at(-1).closer ? 'クロ成約' : 'アポ'}</small>`},
    {label:'今月の生産性（件/日）', num:true, fmt:v => v < 0 ? '<span class="pill flat">未稼働</span>' : `<b>${rateTxt(v)}</b>`},
    {label:'平均比（11月平均）', num:true, fmt:v => v < 0 ? 'ー' : signalPill(v >= 1 ? 'blue' : v >= 0.5 ? 'yellow' : 'red', `平均の${(v*100).toFixed(0)}%`).replace(/<\/span>$/, ` ${(v*100).toFixed(0)}%</span>`)},
    {label:'11月の生産性', num:true, fmt:v => rateTxt(v)},
    {label:'12月個人目標の進捗', num:true, fmt:(v, r) => {
      const {goal, closer} = r.at(-1);
      return goal > 0 ? `${r[6]} / ${goal} ${personalRate(r[6], goal, actual?.end ? standardProgressFor(PERSONAL_TARGETS.month, actual.end) : null)}` : 'ー';
    }},
  ];
  const working = rows.filter(r => r[5] > 0).length;
  const recovered = rows.filter(r => r[8] >= 1).length;
  document.getElementById('terakoyaTargetsNote').textContent =
    `対象 ${rows.length}名（${TERAKOYA_TARGETS.basis}で役割別の平均未満・平均はアポインター${avg.appointer}件/日・クローザー${avg.closer}件/日）。` +
    `${label}時点：稼働あり ${working}名、平均以上 ${recovered}名。生産性＝アポインターはアポ獲得÷稼働日、クローザーはクロ成約÷稼働日（稼働日は出勤打刻のある日数で、11月の判定の稼働日とは数え方が少し異なります）。月初は稼働日が少なく振れが大きい参考値です。`;
  renderTable('t-terakoya-targets', columns, rows, {defaultSort:8});
}

function currentTableExport(panelId){
  const table = panelId === 'p-company' && COMPANY_SCOPE
    ? document.getElementById('t-company-scoped') : document.querySelector('#' + panelId + ' table');
  if(!table) return null;
  const headCells = [...table.querySelectorAll('thead th')].map(th => th.textContent.replace(/[▲▼]/g,'').trim());
  const rows = [...table.querySelectorAll('tbody tr')].map(tr =>
    [...tr.querySelectorAll('td')].map(td => td.dataset.csvValue ?? td.textContent.trim())
  );
  return {header: headCells, rows};
}

function toCSV(header, rows){
  const esc = v => {
    const s = String(v ?? '');
    const needsQuote = s.includes('"') || s.includes(',') || s.includes(String.fromCharCode(10)) || s.includes(String.fromCharCode(13));
    return needsQuote ? '"' + s.replace(/"/g,'""') + '"' : s;
  };
  const lines = [header, ...rows].map(r => r.map(esc).join(','));
  const CRLF = String.fromCharCode(13) + String.fromCharCode(10);
  return '﻿' + lines.join(CRLF);
}

// ポジション分析マトリックス2種の描画（BIダッシュボード化フェーズ3・2026-08-11追加）。
// 稼働人員数×アポ数＝投入量→産出量の診断、アポ数×成約率＝アポ→成約(後工程)の質の診断。
// 対面率×アポ率のマトリックスは--spot-csvの取得がまだ安定しておらず正しい数字が取れていないため、
// データ精度が改善するまで実装を見送っている（BIダッシュボード化_仕様書.md 4.1節参照）。
function median(nums){
  const s = nums.slice().sort((a,b)=>a-b);
  if(!s.length) return 0;
  const mid = Math.floor(s.length/2);
  return s.length%2 ? s[mid] : (s[mid-1]+s[mid])/2;
}
function wirePositionMatrixClicks(elId){
  const el = document.getElementById(elId);
  if(!el) return;
  el.querySelectorAll('.posmx-pt').forEach(pt=>{
    pt.addEventListener('click', ()=> openDrilldown(pt.getAttribute('data-company')));
  });
}
function renderPositionMatrices(d){
  const companies = (d.companies||[]).filter(c=>c.apo_kakutoku>0 || c.headcount>0);
  if(!companies.length){
    ['posmxHeadcountApo','posmxApoRate'].forEach(id=>{
      const el = document.getElementById(id);
      if(el) el.innerHTML = '<div class="topic-empty">プロットする企業データがありません。</div>';
    });
    return;
  }

  // ① 稼働人員数 × アポ数
  const hcPoints = companies.map(c=>({
    name: c.company, x: c.headcount || 0, y: c.apo_kakutoku || 0,
    highlight: c.company.includes('Fit Founder'),
    tip: `稼働${c.headcount||0}名／アポ${c.apo_kakutoku||0}件`,
  }));
  const elHc = document.getElementById('posmxHeadcountApo');
  if(elHc){
    elHc.innerHTML = positionMatrix(hcPoints, {
      xLabel:'稼働人員数（名）', yLabel:'アポ数（件）',
      badCornerLabel:'人数はいるがアポが出ていない', labelTopN:4,
    });
    wirePositionMatrixClicks('posmxHeadcountApo');
  }

  // ② アポ数 × 成約率（中央値=median、bad象限の目安は既存の「強化対象」判定基準=RATE_BASELINE_PCTを参考値として点線表示はせず、隅ラベルのみで示す）
  const rtPoints = companies.filter(c=>c.apo_kakutoku>0).map(c=>({
    name: c.company, x: c.apo_kakutoku || 0, y: c.rate===null||c.rate===undefined ? 0 : c.rate,
    highlight: c.company.includes('Fit Founder'),
    tip: `アポ${c.apo_kakutoku||0}件／成約率${(c.rate||0).toFixed(1)}%`,
  }));
  const elRt = document.getElementById('posmxApoRate');
  if(elRt){
    elRt.innerHTML = positionMatrix(rtPoints, {
      xLabel:'アポ数（件）', yLabel:'成約率（%）',
      badCornerLabel:'量はあるが質が低い', labelTopN:4,
      yMax: Math.max(50, ...rtPoints.map(p=>p.y))*1.1,
    });
    wirePositionMatrixClicks('posmxApoRate');
  }
}

function renderAllTables(){
  const d = currentData();
  const personalBasis = personalTableBasis(d);
  const personalKpiFmt = key => (v, r) => personalTableCell(v, r[1], r[2], key, personalBasis);
  for(const id of ['apoKpiNote', 'soutikuKpiNote', 'closerKpiNote']){
    renderPersonalTableNote(id, personalBasis);
  }
  populateCompanyScopeList(d);
  document.getElementById('companyAllView').style.display = COMPANY_SCOPE ? 'none' : '';
  document.getElementById('companyScopedView').style.display = COMPANY_SCOPE ? '' : 'none';
  if(COMPANY_SCOPE){
    renderCompanyScopedView(d, personalBasis);
  } else {
  const companyByName = new Map(d.companies.map(c=>[c.company, c]));
  const ctRate = (actual, target) => (target ? Math.round((actual||0)/target*1000)/10 : null);
  renderTable('t-company', [
    {label:'順位', num:true},
    {label:'順位変動', num:true, cls:'diffcol', fmt:v=>rankChangeCell(v)},
    {label:'企業名'},
    {label:'アポ獲得数', num:true},
    {label:'アポ数Δ', num:true, cls:'diffcol', fmt:(v,r)=>deltaCell(v, companyByName.get(r[2]).delta_apo_pct)},
    {label:'目標比(アポ' + achSuffix() + ')', num:true, cls:'targetcol', fmt:(v,r)=>targetAchieveCell(achActual(r[2], 'apo_kakutoku', companyByName.get(r[2])), companyTargetFor(r[2]).apo)},
    {label:'アポ成約', num:true},
    {label:'目標比(アポ成約' + achSuffix() + ')', num:true, cls:'targetcol', fmt:(v,r)=>targetAchieveCell(achActual(r[2], 'apo_seiyaku', companyByName.get(r[2])), companyTargetFor(r[2]).apo_seiyaku)},
    {label:'クロ成約', num:true},
    {label:'成約数Δ', num:true, cls:'diffcol', fmt:(v,r)=>deltaCell(v, companyByName.get(r[2]).delta_clo_pct)},
    {label:'目標比(クロ成約' + achSuffix() + ')', num:true, cls:'targetcol', fmt:(v,r)=>targetAchieveCell(achActual(r[2], 'clo_seiyaku', companyByName.get(r[2])), companyTargetFor(r[2]).clo_seiyaku)},
    {label:'信号', fmt:(v,r)=>companySignalCell(v, companyByName.get(r[2]))},
    {label:'貢献(アポ)', num:true, cls:'targetcol', fmt:(v,r)=>contribCell(companyByName.get(r[2]), 'apo_kakutoku', 'apo')},
    {label:'貢献(アポ成約)', num:true, cls:'targetcol', fmt:(v,r)=>contribCell(companyByName.get(r[2]), 'apo_seiyaku', 'apo_seiyaku')},
    {label:'貢献(クロ成約)', num:true, cls:'targetcol', fmt:(v,r)=>contribCell(companyByName.get(r[2]), 'clo_seiyaku', 'clo_seiyaku')},
    {label:'売上', num:true, fmt:v=>yen(v)},
    {label:'売上Δ', num:true, cls:'diffcol', fmt:(v,r)=>deltaCell(v, companyByName.get(r[2]).delta_uriage_pct)},
    {label:'目標比(売上)', num:true, cls:'targetcol', fmt:(v,r)=>targetAchieveCell(companyByName.get(r[2]).uriage, companyTargetFor(r[2]).uriage)},
    {label:'成約÷アポ', num:true, fmt:v=>seiyakuPerApoCell(v)},
    {label:'成約÷アポ Δ', num:true, cls:'diffcol', fmt:v=>deltaRateCell(v)},
    {label:'稼働人員数', num:true, fmt:v=>headcountCell(v)},
    {label:'目標比(稼働・当日)', num:true, cls:'targetcol', fmt:(v,r)=>(()=>{ const mh = memberHeadcount(d, r[2]); return mh ? targetAchieveCell(mh.actual, mh.target) : targetAchieveCell(0, null); })()},
    {label:'アポ達成者数', num:true, fmt:v=>headcountCell(v)},
    {label:'成約達成者数', num:true, fmt:v=>headcountCell(v)},
    {label:'要対応', num:true, cls:'attn-needsaction', fmt:v=>headcountCell(v)},
    {label:'未打刻', num:true, fmt:v=>headcountCell(v)},
    {label:'正常', num:true, fmt:v=>headcountCell(v)},
    {label:'状態タグ', fmt:(v,r)=>statusCell(companyByName.get(r[2]))},
    {label:'主因', cls:'diffcol'},
    {label:'次アクション', cls:'diffcol'},
    {label:'入力精度', num:true, fmt:(v,r)=>iaScoreCell(r[2])},
    {label:'入力精度の要点', cls:'diffcol', fmt:(v,r)=>iaSummaryCell(r[2])},
  ], d.companies.map(c=>[
      c.rank, c.rank_change, c.company,
      c.apo_kakutoku, c.delta_apo_kakutoku,
      ctRate(achActual(c.company, 'apo_kakutoku', c), companyTargetFor(c.company).apo),
      c.apo_seiyaku,
      ctRate(achActual(c.company, 'apo_seiyaku', c), companyTargetFor(c.company).apo_seiyaku),
      c.clo_seiyaku, c.delta_clo_seiyaku,
      ctRate(achActual(c.company, 'clo_seiyaku', c), companyTargetFor(c.company).clo_seiyaku),
      companySignalValue(c),
      contribPct(c, 'apo_kakutoku', 'apo'), contribPct(c, 'apo_seiyaku', 'apo_seiyaku'), contribPct(c, 'clo_seiyaku', 'clo_seiyaku'),
      c.uriage, c.delta_uriage,
      ctRate(c.uriage, companyTargetFor(c.company).uriage),
      c.rate, c.delta_rate,
      c.headcount,
      (mh => mh ? ctRate(mh.actual, mh.target) : null)(memberHeadcount(d, c.company)),
      c.apo_achiever_count, c.seiyaku_achiever_count,
      c.attendance_alert_needsaction, c.attendance_alert_noclockin, c.attendance_alert_ok,
      c.status_tag, c.cause, c.next_action,
      (ia => ia ? ia.avg : null)(iaFor(c.company)),
      (ia => ia ? ia.avg.toFixed(1) + ' ' + (ia.weak||'') : '')(iaFor(c.company)),
    ]),
     {defaultSort:3, directCheck:r=>r[2].includes('Fit Founder'), rowClick:r=>openDrilldown(r[2]),
      rowClassFn:r=>r[11] ? 'sig-' + r[11] : ''});
    const lg = document.getElementById('companySignalLegend');
    if(lg) lg.style.display = signalBasis() ? '' : 'none';
    renderPositionMatrices(d);
    renderCompanyTargetForm(d.companies.map(c=>c.company));
  }

  function attMatches(v, lastInOut, filterVal){
    if(!filterVal) return true;
    if(filterVal === 'stale_today') return isStaleToday(lastInOut);
    return attendanceAlertOf(v) === filterVal;
  }

  function visitTooltip(newRate, revisitRate){
    const f = v => (v===null||v===undefined) ? '—' : v.toFixed(1)+'%';
    return `新規対面率${f(newRate)}／再訪問対面率${f(revisitRate)}`;
  }

  const apoAll = d.apo_ranking.map(r=>[r[0], r[1], r[2], r[3], r[4], r[4]?round1(r[3]/r[4]*100):null, r[5], r[6],
    r[8], {last_in:r[9], last_out:r[10]}, {legacy:r[7], rec:r[11]},
    r[12], r[13], r[14], r[15], visitTooltip(r[16], r[17])]);
  const apoFiltered = apoAll.filter(r=>attMatches(r[10], r[9], attFilterState.apo) && searchMatches(r[1], r[2], tableSearchState.apo));
  document.getElementById('attFilterApoCount').textContent = `該当 ${apoFiltered.length}/${apoAll.length}名`;
  renderTable('t-apo', [
    {label:'順位', num:true}, {label:'名前'}, {label:'会社名', cls:'company'},
    {label:'成約数', num:true, exportRaw:true, fmt:personalKpiFmt('apo_seiyaku')},
    {label:'アポ数', num:true, exportRaw:true, fmt:personalKpiFmt('apo')}, {label:'成約÷アポ', num:true, fmt:v=>seiyakuPerApoCell(v)},
    {label:'取材候補', fmt:v=>interviewCell(v)}, {label:'強化対象', fmt:v=>reinforcementCell(v)},
    {label:'スポット作成数', num:true, fmt:v=>spotCountCell(v)}, {label:'最終出退勤', fmt:v=>lastInOutCell(v)},
    {label:'出勤打刻', fmt:v=>attendanceCell(v)},
    {label:'新規訪問数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'再訪問数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'対面数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'対面率', num:true, fmt:(v,r)=>`<span title="${escapeHtml(r[15])}">${v===null||v===undefined?'—':v.toFixed(1)+'%'}</span>`},
    {label:'在籍', fmt:(v,r)=>tenureCell(r[1])},
    {label:'役員会ターゲット', fmt:(v,r)=>urgentTargetCell(r[1])},
  ], apoFiltered,
     {defaultSort:3, directCheck:r=>r[2].includes('Fit Founder'), rowClick:r=>openPersonDetail(r[1], r[2])});

  const soutikuAll = d.soutiku_ranking.map(r=>[r[0], r[1], r[2], r[3], r[4], r[4]?round1(r[3]/r[4]*100):null, r[5], r[6],
    r[8], {last_in:r[9], last_out:r[10]}, {legacy:r[7], rec:r[11]},
    r[12], r[13], r[14], r[15], visitTooltip(r[16], r[17])]);
  const soutikuFiltered = soutikuAll.filter(r=>attMatches(r[10], r[9], attFilterState.soutiku) && searchMatches(r[1], r[2], tableSearchState.soutiku));
  document.getElementById('attFilterSoutikuCount').textContent = `該当 ${soutikuFiltered.length}/${soutikuAll.length}名`;
  renderTable('t-soutiku', [
    {label:'順位', num:true}, {label:'名前'}, {label:'会社名', cls:'company'},
    {label:'成約数', num:true, exportRaw:true, fmt:personalKpiFmt('apo_seiyaku')},
    {label:'アポ数', num:true, exportRaw:true, fmt:personalKpiFmt('apo')}, {label:'成約÷アポ', num:true, fmt:v=>seiyakuPerApoCell(v)},
    {label:'取材候補', fmt:v=>interviewCell(v)}, {label:'強化対象', fmt:v=>reinforcementCell(v)},
    {label:'スポット作成数', num:true, fmt:v=>spotCountCell(v)}, {label:'最終出退勤', fmt:v=>lastInOutCell(v)},
    {label:'出勤打刻', fmt:v=>attendanceCell(v)},
    {label:'新規訪問数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'再訪問数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'対面数', num:true, fmt:v=>v===null||v===undefined?'—':v},
    {label:'対面率', num:true, fmt:(v,r)=>`<span title="${escapeHtml(r[15])}">${v===null||v===undefined?'—':v.toFixed(1)+'%'}</span>`},
    {label:'在籍', fmt:(v,r)=>tenureCell(r[1])},
    {label:'役員会ターゲット', fmt:(v,r)=>urgentTargetCell(r[1])},
  ], soutikuFiltered,
     {defaultSort:3, directCheck:r=>r[2].includes('Fit Founder'), rowClick:r=>openPersonDetail(r[1], r[2])});

  const closerAll = d.closer_ranking.map(r=>[r[0], r[1], r[2], r[3], r[4], r[5], r[6],
    r[8], {last_in:r[9], last_out:r[10]}, {legacy:r[7], rec:r[11]}, r[1]]);
  const closerFiltered = closerAll.filter(r=>attMatches(r[9], r[8], attFilterState.closer) && searchMatches(r[1], r[2], tableSearchState.closer));
  document.getElementById('attFilterCloserCount').textContent = `該当 ${closerFiltered.length}/${closerAll.length}名`;
  renderTable('t-closer', [
    {label:'順位', num:true}, {label:'名前'}, {label:'会社名', cls:'company'},
    {label:'成約数', num:true, exportRaw:true, fmt:personalKpiFmt('clo_seiyaku')}, {label:'売上', num:true, fmt:v=>yen(v)},
    {label:'取材候補', fmt:v=>interviewCell(v)}, {label:'強化対象', fmt:v=>reinforcementCell(v)},
    {label:'スポット作成数', num:true, fmt:v=>spotCountCell(v)}, {label:'最終出退勤', fmt:v=>lastInOutCell(v)},
    {label:'出勤打刻', fmt:v=>attendanceCell(v)},
    {label:'在籍', fmt:(v,r)=>tenureCell(r[1])},
    {label:'役員会ターゲット', fmt:(v,r)=>urgentTargetCell(r[1])},
  ], closerFiltered,
     {defaultSort:3, directCheck:r=>r[2].includes('Fit Founder'), rowClick:r=>openPersonDetail(r[1], r[2])});

  renderNaihan(d);
}

function renderNaihan(d){
  const cancelMap = d.apo_cancel_by_name || {};
  const shodanMap = d.closer_shodan_by_name || {};
  const people = new Map();
  function ensure(name, co){
    if(!people.has(name)) people.set(name, {name, co,
      apoTotal:0, apoCancel:0, apoSeiyaku:0, cloSeiyaku:0, cloUriage:0, shodan:0});
    return people.get(name);
  }
  d.apo_ranking.filter(r=>r[2].includes('Fit Founder')).forEach(r=>{
    const p = ensure(r[1], r[2]);
    p.apoTotal = r[4];
    p.apoCancel = cancelMap[r[1]] || 0;
    p.apoSeiyaku = r[3];
  });
  d.closer_ranking.filter(r=>r[2].includes('Fit Founder')).forEach(r=>{
    const p = ensure(r[1], r[2]);
    p.cloSeiyaku = r[3];
    p.cloUriage = r[4];
    p.shodan = shodanMap[r[1]] || 0;
  });
  const rows = [...people.values()].map(p=>{
    const apoValid = p.apoTotal - p.apoCancel;
    const avgPrice = p.cloSeiyaku ? Math.round(p.cloUriage / p.cloSeiyaku / 1000) * 1000 : null;
    const shodanRate = p.shodan ? round1(p.cloSeiyaku / p.shodan * 100) : null;
    return [p.name, p.co, apoValid, p.apoTotal, p.apoCancel, p.apoSeiyaku, p.shodan, p.cloSeiyaku, shodanRate, p.cloUriage, avgPrice];
  }).sort((a,b)=> b[2]-a[2]);

  const totalApoValid = rows.reduce((s,r)=>s+r[2], 0);
  const totalApoSeiyaku = rows.reduce((s,r)=>s+r[5], 0);
  const totalShodan = rows.reduce((s,r)=>s+r[6], 0);
  const totalCloSeiyaku = rows.reduce((s,r)=>s+r[7], 0);
  const totalUriage = rows.reduce((s,r)=>s+r[9], 0);
  const teamAvgPrice = totalCloSeiyaku ? Math.round(totalUriage / totalCloSeiyaku / 1000) * 1000 : null;
  const teamShodanRate = totalShodan ? round1(totalCloSeiyaku / totalShodan * 100) : null;
  document.getElementById('naihanTiles').innerHTML = `
    <div class="tile"><div class="label">メンバー数</div><div class="value">${rows.length}<span class="unit">名</span></div></div>
    <div class="tile"><div class="label">アポ数（後確通過）</div><div class="value">${totalApoValid}<span class="unit">件</span></div><div class="sub">総獲得数−キャンセル数</div></div>
    <div class="tile"><div class="label">成約数（アポ側）</div><div class="value">${totalApoSeiyaku}<span class="unit">件</span></div></div>
    <div class="tile"><div class="label">クローザー商談数</div><div class="value">${totalShodan}<span class="unit">件</span></div><div class="sub">Cyzen報告書（獲得+提案中+敗戦）基準</div></div>
    <div class="tile"><div class="label">成約数（クロ側）</div><div class="value">${totalCloSeiyaku}<span class="unit">件</span></div></div>
    <div class="tile"><div class="label">成約率（商談数ベース）</div><div class="value">${teamShodanRate===null?'—':teamShodanRate}<span class="unit">${teamShodanRate===null?'':'%'}</span></div></div>
    <div class="tile"><div class="label">売上（クロ側）</div><div class="value">${yen(totalUriage)}<span class="unit">円</span></div></div>
    <div class="tile"><div class="label">平均売価</div><div class="value">${teamAvgPrice===null?'—':yen(teamAvgPrice)}<span class="unit">${teamAvgPrice===null?'':'円'}</span></div></div>
  `;

  renderTable('t-naihan', [
    {label:'名前'}, {label:'会社名', cls:'company'},
    {label:'アポ数（後確通過）', num:true},
    {label:'総獲得数', num:true},
    {label:'キャンセル数', num:true},
    {label:'成約数（アポ側）', num:true},
    {label:'クローザー商談数', num:true, fmt:v=>v===0?'—':v},
    {label:'成約数（クロ側）', num:true},
    {label:'成約率（商談数ベース）', num:true, fmt:v=>v===null?'—':v+'%'},
    {label:'売上（クロ側）', num:true, fmt:v=>yen(v)},
    {label:'平均売価', num:true, fmt:v=>v===null?'—':yen(v)},
  ], rows, {defaultSort:2, rowClick:r=>openPersonDetail(r[0], r[1])});
}

function renderAlertBanner(){
  const d = currentData();
  const el = document.getElementById('alertBanner');
  let html = '';
  if (d.prev_data_available === false){
    html += `<div class="title">ℹ 前期間（${d.prev_start}〜${d.prev_end}）の成約データがありません</div>` +
      `<div>獲得報告データのシートが2026/07/01より前を持っていないため、この期間の前期間比較・強化対象候補・取材候補（成約数ベースの判定）は正しく機能しません（実績がゼロなのではなく、比較対象データが無いだけです）。週次で第2週以降を選ぶか、7月以降のみの期間であれば正しく判定されます。</div>`;
  }
  if (d.name_alerts && d.name_alerts.length){
    const items = d.name_alerts.map(a =>
      `<li><b>${a.company}</b>: 「${a.name_a}」 / 「${a.name_b}」 — ${a.reason}</li>`
    ).join('');
    html += `<div class="title" style="margin-top:${html?'10px':'0'};">⚠ 表記ゆれ・重複入力の疑いあり（${d.name_alerts.length}件・要確認）</div><ul>${items}</ul>`;
  }
  if (d.attendance_mismatch_people && d.attendance_mismatch_people.length){
    const items = d.attendance_mismatch_people
      .slice().sort((a,b)=>b.count-a.count)
      .map(p => `<li><b>${escapeHtml(p.name)}</b>（${escapeHtml(p.company)}・${p.role}）— ${p.role==='クローザー'?'成約':'アポ'}${p.count}件、出勤打刻なし</li>`)
      .join('');
    html += `<details style="margin-top:${html?'10px':'0'};"><summary class="title" style="cursor:pointer;">⚠ 出勤打刻なしで実績のある担当者（${d.attendance_mismatch_people.length}名・クリックで一覧）</summary><ul>${items}</ul></details>`;
  }
  if (ATTENDANCE_ALERT && ATTENDANCE_ALERT.report_mismatch_count){
    const items = ATTENDANCE_ALERT.records.filter(r=>r.report_mismatch)
      .slice().sort((a,b)=>(b.last_report||'').localeCompare(a.last_report||''))
      .map(r => `<li><b>${escapeHtml(r.name)}</b>（${escapeHtml(r.company)}）— ${escapeHtml(r.report_kind||'報告')}提出: ${escapeHtml(r.last_report||'')}／出退勤: ${escapeHtml(r.last_in||'—')}〜${escapeHtml(r.last_out||'—')}</li>`)
      .join('');
    html += `<details style="margin-top:${html?'10px':'0'};"><summary class="title" style="cursor:pointer;">🚨 報告提出日に出退勤打刻が無い担当者（${ATTENDANCE_ALERT.report_mismatch_count}名・必ず確認・クリックで一覧）</summary><ul>${items}</ul></details>`;
  }
  if (ATTENDANCE_ALERT && ATTENDANCE_ALERT.chronic_stuck_count){
    const items = ATTENDANCE_ALERT.records.filter(r=>r.chronic_stuck)
      .slice().sort((a,b)=>(b.chronic_days||0)-(a.chronic_days||0))
      .map(r => `<li><b>${escapeHtml(r.name)}</b>（${escapeHtml(r.company)}）— 最終出勤${escapeHtml(r.last_in||'')}のまま${r.chronic_days}日間出退勤ボタン操作なし。本日もルート自動記録あり＝実際は稼働中と見られる</li>`)
      .join('');
    html += `<details style="margin-top:${html?'10px':'0'};"><summary class="title" style="cursor:pointer;">🔋 勤怠つけっぱなし疑い（出退勤ボタンが数日以上止まったまま稼働中の担当者・${ATTENDANCE_ALERT.chronic_stuck_count}名・クリックで一覧）</summary><ul>${items}</ul></details>`;
  }
  if (html){
    el.innerHTML = html;
    el.classList.add('show');
  } else {
    el.classList.remove('show');
    el.innerHTML = '';
  }
}

// ---------- パートナー別シフト提出状況（2026-08-10追加） ----------
// 表示期間ピッカーとは連動しない独立スナップショット（開拓先パートナー・行動分析タブと同じ設計）。
function renderShiftStatus(){
  const card = document.getElementById('shiftStatusCard');
  if(!SHIFT_STATUS){ card.style.display = 'none'; return; }
  card.style.display = '';
  document.getElementById('shiftStatusDate').textContent = SHIFT_STATUS.today;
  document.getElementById('shiftStatusSummary').textContent =
    `シフト提出${SHIFT_STATUS.total_submitted}名／本日打刻あり${SHIFT_STATUS.total_attended_today}名／シフト提出だが打刻なし${SHIFT_STATUS.total_missing}名`;

  const rows = SHIFT_STATUS.companies.map(c=>[c.company, c.submitted, c.attended_today, c.missing_count, c.missing]);
  renderTable('t-shift-status', [
    {label:'会社名'},
    {label:'シフト提出人数', num:true},
    {label:'本日打刻あり', num:true},
    {label:'シフト提出だが打刻なし', num:true, fmt:(v,r)=> v>0
      ? `<span class="pill attendance-abandoned">${v}名</span><div class="reason-text">${r[4].map(m=>escapeHtml(m.name)).join('・')}</div>`
      : `<span class="pill attendance-ok">0名</span>`},
  ], rows, {defaultSort:3});
}

// ---------- 商談パイプライン（2026-08-17追加・Cyzen連携API /schedules） ----------
// 表示期間ピッカーとは連動しない独立スナップショット（開拓先パートナー・行動分析タブと同じ設計）。
function renderShodanPipeline(){
  const card = document.getElementById('shodanCard');
  if(!SHODAN_PIPELINE){ card.style.display = 'none'; return; }
  card.style.display = '';
  const t = SHODAN_PIPELINE.totals || {};
  const gap = SHODAN_PIPELINE.report_gap || {};
  const kakutei = t['確定']||0, kari = t['仮予定']||0, atokaku = t['後確後（事務確認OK）']||0;
  document.getElementById('shodanUpdated').textContent = SHODAN_PIPELINE.generated || '—';
  document.getElementById('shodanSummary').textContent =
    `${SHODAN_PIPELINE.period?.start||''}〜${SHODAN_PIPELINE.period?.end||''}`;
  const gapTxt = gap.kakutei_missing_rate===null||gap.kakutei_missing_rate===undefined ? '—' : gap.kakutei_missing_rate+'%';
  document.getElementById('shodanTiles').innerHTML = [
    {l:'商談予定合計', v:(kakutei+kari+atokaku), u:'件'},
    {l:'うち確定', v:kakutei, u:'件'},
    {l:'うち仮予定+後確後', v:(kari+atokaku), u:'件'},
    {l:'確定商談の欠測率', v:gapTxt, u:'', sub:`実施報告あり${gap.kakutei_reported||0}件／欠測${gap.kakutei_missing||0}件`},
  ].map(c=>`<div class="tile"><div class="label">${c.l}</div><div class="value">${c.v}<span class="unit">${c.u}</span></div>${c.sub?`<div class="sub">${c.sub}</div>`:''}</div>`).join('');
}

// ---------- 企業別タブの会社スコープ（検索して1社に絞り込み・2026-08-04追加） ----------
function companyScopeNames(d){
  const names = new Set(d.companies.map(c => c.company));
  if(personalTargetMonthMatches(d)){
    for(const [company, entry] of Object.entries(PERSONAL_TARGETS.companies || {})){
      if(entry?.members?.some(hasPersonalGoal)) names.add(company);
    }
  }
  return [...names];
}
function populateCompanyScopeList(d){
  const list = document.getElementById('companyScopeList');
  if(!list) return;
  const names = companyScopeNames(d).sort((a,b)=>a.localeCompare(b,'ja'));
  list.innerHTML = names.map(n=>`<option value="${escapeHtml(n)}"></option>`).join('');
}
function computeCompanyMembers(d, company){
  const byName = new Map();
  const get = name => {
    const key = normNameJs(name);
    if(!byName.has(key)) byName.set(key, {name, apoCount:0, apoSeiyaku:0, cloSeiyaku:0, uriage:0, activeDays:null});
    return byName.get(key);
  };
  d.apo_ranking.filter(r=>r[2]===company).forEach(r=>{
    const rec = get(r[1]); rec.apoSeiyaku += r[3]; rec.apoCount += r[4];
  });
  d.closer_ranking.filter(r=>r[2]===company).forEach(r=>{
    const rec = get(r[1]); rec.cloSeiyaku += r[3]; rec.uriage += r[4];
  });
  (d.attendance_person_rows || []).filter(r=>r[1]===company).forEach(r=>{
    const rec = get(r[0]); rec.activeDays = rec.activeDays == null ? r[2] : Math.max(rec.activeDays, r[2] ?? 0);
  });
  return [...byName.values()].sort((a,b)=> (b.uriage - a.uriage) || (b.apoCount - a.apoCount));
}
// 担当者別内訳テーブルで選べる指標（2026-08-31改訂・小宮山さん依頼）。クリックするまで
// テーブル自体を表示しない。colIdxはrenderTable()に渡す行配列（[名前,アポ獲得数,アポ成約,
// クロ成約,売上,稼働日数]）でのインデックス＝defaultSortにそのまま使う。
const COMPANY_MEMBER_METRICS = [
  {label:'アポ獲得数', colIdx:1},
  {label:'アポ成約', colIdx:2},
  {label:'クロ成約', colIdx:3},
  {label:'売上', colIdx:4},
  {label:'稼働日数', colIdx:5},
];
function renderCompanyScopedView(d, personalBasis){
  const company = COMPANY_SCOPE;
  const people = computeCompanyMembers(d, company);
  const rows = people.map(p => [p.name, p.apoCount, p.apoSeiyaku, p.cloSeiyaku, p.uriage, p.activeDays]);
  const members = PERSONAL_TARGETS?.companies?.[company]?.members || [];
  if(personalBasis){
    const rowNames = new Set(people.map(p => normNameJs(p.name)));
    for(const member of members){
      const key = normNameJs(member.name);
      if(rowNames.has(key) || !hasPersonalGoal(member)) continue;
      rows.push([member.name, 0, 0, 0, 0, null]);
      rowNames.add(key);
    }
  }
  renderPersonalTableNote('companyMemberKpiNote', members.some(hasPersonalGoal) ? personalBasis : null);
  const personalKpiFmt = key => (v, r) => personalTableCell(v, r[0], company, key, personalBasis, true);

  function drawMemberTable(sortColIdx){
    renderTable('t-company-scoped', [
      {label:'名前'},
      {label:'アポ獲得数', num:true, exportRaw:true, fmt:personalKpiFmt('apo')},
      {label:'アポ成約', num:true, exportRaw:true, fmt:personalKpiFmt('apo_seiyaku')},
      {label:'クロ成約', num:true, exportRaw:true, fmt:personalKpiFmt('clo_seiyaku')},
      {label:'売上', num:true, fmt:v=>yen(v)},
      {label:'稼働日数', num:true, fmt:v=>(v===null||v===undefined)?'—':v},
    ], rows, {defaultSort: sortColIdx, rowClick: r=>openPersonDetail(r[0], company)});
  }

  // 2026-09-01: 以前はチップをクリックするまでテーブル非表示だったが、小宮山さんの指摘で
  // 「毎回クリックが要る」手間を無くすため、スコープした時点でアポ獲得数順に最初から表示する
  // よう変更した。チップは表示/非表示の切替ではなく、並び替えの選択として機能する。
  const DEFAULT_METRIC_COL = COMPANY_MEMBER_METRICS[0].colIdx;
  document.getElementById('companyMemberTableCard').style.display = '';
  document.getElementById('companyScopedNote').style.display = '';
  const chipsWrap = document.getElementById('companyMemberChips');
  chipsWrap.innerHTML = COMPANY_MEMBER_METRICS.map(m =>
    `<button class="printbtn${m.colIdx===DEFAULT_METRIC_COL?' active':''}" type="button" data-metric-col="${m.colIdx}">${escapeHtml(m.label)}</button>`
  ).join('');
  chipsWrap.querySelectorAll('button[data-metric-col]').forEach(btn=>{
    btn.addEventListener('click', ()=>{
      chipsWrap.querySelectorAll('button[data-metric-col]').forEach(b=>b.classList.remove('active'));
      btn.classList.add('active');
      drawMemberTable(Number(btn.dataset.metricCol));
    });
  });
  drawMemberTable(DEFAULT_METRIC_COL);

  document.getElementById('companyScopedNote').textContent =
    `${company} の担当者 ${rows.length}名／期間: ${d.start}〜${d.end}。行をクリックすると個人の日別実績を表示します。上部のKPIタイルもこの会社の値に切り替わっています（他のランキングタブは全社表示のままです）。`;
}
function setCompanyScope(company){
  COMPANY_SCOPE = company || null;
  document.getElementById('companyScopeResetBtn').style.display = COMPANY_SCOPE ? '' : 'none';
  document.getElementById('companyScopeStatus').textContent = COMPANY_SCOPE ? `「${COMPANY_SCOPE}」で表示中` : '';
  document.getElementById('companyScopeInput').value = COMPANY_SCOPE || '';
  renderPeriodMeta();
  renderTiles();
  renderAlertBanner();
  renderAllTables();
  updateTitleForActiveTab();
}

// KPIタイルのスパークライン部分だけを組み立てる（フェーズ2・2026-08-11追加）。
// DAILY_PERIODSの直近14日推移。データが1日分しか無い（新規導入直後等）場合はsparkline()側で空SVGを返す。
// 成約数タイルをアポ成約・クロ成約に分けて表示する（2026-11-04追加）。クローザーがいない会社は
// クロ成約の行を出さない。「いる」の判定は、MONTHLY_PERIODSのいずれかの月でクロ成約が1件以上ある、
// またはクローザーランキングに載っている会社（＝実績ベース。他社のクローザーが成約しているだけの会社は含まない）。
let _CLOSER_COMPANIES = null;
function closerCompanies(){
  if(_CLOSER_COMPANIES) return _CLOSER_COMPANIES;
  const s = new Set();
  Object.values(MONTHLY_PERIODS || {}).forEach(mp => {
    (mp.companies || []).forEach(c => { if((c.clo_seiyaku || 0) > 0) s.add(c.company); });
    (mp.closer_ranking || []).forEach(r => { if(r && r[2]) s.add(r[2]); });
  });
  _CLOSER_COMPANIES = s;
  return s;
}
function hasCloser(company){ return closerCompanies().has(company); }
function seiSplitHtml(apoSei, cloSei, showClo){
  const row = (k, v) => `<div class="row"><span class="k">${k}</span><span>${yen(v)}</span><span class="unit">件</span></div>`;
  return `<div class="seisplit">${row('アポ成約', apoSei)}${showClo ? row('クロ成約', cloSei) : ''}</div>`;
}
function tileSparkHtml(getter, color){
  const series = dailyTrendSeries(getter, 14);
  if(series.filter(v=>v!==null && v!==undefined).length < 2) return '';
  return `<div style="margin-top:6px;">${sparkline(series, {color, width:84, height:24})}</div>`;
}
// リアルタイム稼働中人数（2026-08-19追加・小宮山さん依頼）。表示期間ピッカーで「日次×本日」を
// 選んでいる時だけ、「稼働人員数（出勤打刻あり）」タイルの意味を「その日出勤した実績（延べ）」から
// 「今まさに出勤中＝退勤打刻がまだの人」に切り替える。ATTENDANCE_ALERTは自動更新タスク（平日8-20時・
// 5分おき）のスナップショットなので、ここでの「リアルタイム」は直近の自動更新時点（最大5分程度の
// ラグ）を意味する（本当の意味での秒単位リアルタイムではない点に注意）。
function isTodayDaySelected(){
  return CURRENT_PERIOD === 'day' && CURRENT_DAY_DATE === DAILY_DATES[0];
}
function realtimeActiveRecords(company){
  if(!ATTENDANCE_ALERT) return [];
  const today = DAILY_DATES[0]; // 'YYYY/MM/DD'形式
  // 出退勤区分は「退勤済み／出勤中（3時間未満）／出勤放置中（3時間以上・要対応アラート）／未打刻」の
  // 4種類。「今まさに稼働中」は経過時間に関わらずこの2つを両方含む必要がある（2026-08-20修正：
  // 「出勤放置中」だけで絞っていたため、直近3時間以内にチェックインした大多数を取りこぼしていた）。
  // last_inは'YYYY-MM-DD HH:MM:SS'形式（ハイフン区切り）なので、DAILY_DATES（スラッシュ区切り）と
  // 比較する前に区切り文字を揃える（2026-08-20修正：区切り文字の不一致で常に0件になっていたバグ）。
  return ATTENDANCE_ALERT.records.filter(r =>
    (r.attendance_status === '出勤中' || r.attendance_status === '出勤放置中') &&
    r.last_in && r.last_in.slice(0,10).replaceAll('-','/') === today &&
    (!company || r.company === company));
}
function renderTiles(){
  const d = currentData();
  renderOverallLanding();
  renderDailyHeadcountTile();
  if(COMPANY_SCOPE){ renderTilesForCompany(d, COMPANY_SCOPE); return; }
  document.getElementById('companyKpiGaugeTopCard').style.display = 'none';
  const tot = d.totals;
  const rate = tot.apo_kakutoku ? (tot.clo_seiyaku/tot.apo_kakutoku*100) : 0;
  document.getElementById('tileApo').innerHTML = `${yen(tot.apo_kakutoku)}<span class="unit">件</span>` +
    tileSparkHtml(dp=>dp.totals.apo_kakutoku, 'var(--blue)');
  document.getElementById('tileSei').innerHTML = seiSplitHtml(tot.apo_seiyaku, tot.clo_seiyaku, true) +
    tileSparkHtml(dp=>dp.totals.clo_seiyaku, 'var(--success)');
  document.getElementById('tileSeiSub').textContent = `獲得報告データ ${yen(d.n_closing_in_period)} 件が母数`;
  document.getElementById('tileUri').innerHTML = `${yen(tot.uriage)}<span class="unit">円</span>` +
    tileSparkHtml(dp=>dp.totals.uriage, 'var(--success)');
  document.getElementById('tileRate').innerHTML = `${rate.toFixed(1)}<span class="unit">%</span>`;
  if(isTodayDaySelected() && ATTENDANCE_ALERT){
    const active = realtimeActiveRecords();
    document.getElementById('tileHeadcountLabel').textContent = 'リアルタイム稼働中人数';
    document.getElementById('tileHeadcountSub').textContent =
      '直近の自動更新時点で出勤打刻あり・退勤未打刻の人数（最大5分ラグ）・クリックで内訳';
    document.getElementById('tileHeadcount').innerHTML = `${yen(active.length)}<span class="unit">名</span>`;
    document.getElementById('tileHeadcountPictogram').innerHTML = personPictogram(active.length);
  } else {
    document.getElementById('tileHeadcountLabel').textContent = '稼働人員数（出勤打刻あり）';
    document.getElementById('tileHeadcountSub').textContent = 'Cyzen出勤報告・直販含む延べ社数計';
    document.getElementById('tileHeadcount').innerHTML = `${yen(d.total_headcount || 0)}<span class="unit">名</span>` +
      tileSparkHtml(dp=>dp.total_headcount, 'var(--blue-light)');
    document.getElementById('tileHeadcountPictogram').innerHTML = personPictogram(d.total_headcount);
  }
  document.getElementById('tileApoAchievers').innerHTML = `${yen(tot.apo_achiever_count || 0)}<span class="unit">名</span>`;
  document.getElementById('tileSeiyakuAchievers').innerHTML = `${yen(tot.seiyaku_achiever_count || 0)}<span class="unit">名</span>`;
  if(ATTENDANCE_ALERT){
    document.getElementById('tileSpotActiveWrap').style.display = '';
    document.getElementById('tileRouteActiveWrap').style.display = '';
    document.getElementById('tileResetAlertWrap').style.display = '';
    document.getElementById('tileSpotActive').innerHTML = `${yen(ATTENDANCE_ALERT.spot_active_count)}<span class="unit">名</span>`;
    const rate = ATTENDANCE_ALERT.spot_active_rate;
    document.getElementById('tileSpotActiveSub').textContent =
      `稼働率${rate===null||rate===undefined?'—':rate.toFixed(1)+'%'}（${ATTENDANCE_ALERT.spot_active_count}/${ATTENDANCE_ALERT.total}名）・スポット作成・更新実績あり`;
    document.getElementById('tileRouteActive').innerHTML = `${yen(ATTENDANCE_ALERT.route_active_count)}<span class="unit">名</span>`;
    const rrate = ATTENDANCE_ALERT.route_active_rate;
    document.getElementById('tileRouteActiveSub').textContent =
      `稼働率${rrate===null||rrate===undefined?'—':rrate.toFixed(1)+'%'}（${ATTENDANCE_ALERT.route_active_count}/${ATTENDANCE_ALERT.total}名）・Cyzenルート自動記録あり`;
    document.getElementById('tileResetAlert').innerHTML = `${yen(ATTENDANCE_ALERT.by_alert['要対応'] || 0)}<span class="unit">名</span>`;
  }
  if(d.visits){
    document.getElementById('tileTaimenWrap').style.display = '';
    document.getElementById('tileTaimenRateWrap').style.display = '';
    document.getElementById('tileSpotTotalWrap').style.display = '';
    document.getElementById('tileTaimen').innerHTML = `${yen(d.visits.taimen_count)}<span class="unit">件</span>`;
    document.getElementById('tileTaimenSub').textContent =
      `新規由来${yen(d.visits.taimen_new_count)}件・再訪由来${yen(d.visits.taimen_revisit_count)}件`;
    document.getElementById('tileTaimenRate').innerHTML =
      `${d.visits.taimen_rate===null||d.visits.taimen_rate===undefined?'—':d.visits.taimen_rate.toFixed(1)}<span class="unit">%</span>`;
    document.getElementById('tileSpotTotal').innerHTML = `${yen(d.visits.total_spots)}<span class="unit">件</span>`;
  } else {
    document.getElementById('tileTaimenWrap').style.display = 'none';
    document.getElementById('tileTaimenRateWrap').style.display = 'none';
    document.getElementById('tileSpotTotalWrap').style.display = 'none';
  }
}

// 会社スコープ中（企業別タブで1社を選択中）のKPIタイル。ATTENDANCE_ALERT.recordsは
// 個人ごとにresolve_company()済みの会社名が既に付いているため、そのままJS側でフィルタするだけで
// 稼働人員数（スポット作成／ルート自動記録あり）の会社別集計ができる（Python側の追加実装は不要）。
function renderTilesForCompany(d, company){
  const c = d.companies.find(x => x.company === company);
  const cSafe = c || {};
  const t = basisTargets(company);
  const ba = basisCompanyActual(company);
  const gv = k => ba ? ba[k] : cSafe[k];
  const gauges = [
    kpiGaugeCard('アポ獲得数', gv('apo_kakutoku'), t.apo, v => (v===null||v===undefined)?'—':v+'件', 'apo'),
    kpiGaugeCard('アポ成約数', gv('apo_seiyaku'), t.apo_seiyaku, v => (v===null||v===undefined)?'—':v+'件', 'apoSei'),
    kpiGaugeCard('クロ成約数', gv('clo_seiyaku'), t.clo_seiyaku, v => (v===null||v===undefined)?'—':v+'件', 'sei'),
    kpiGaugeCard('売上', cSafe.uriage, t.uriage, v => (v===null||v===undefined)?'—':yen(v)+'円', 'uri'),
    (() => {
      const mh = memberHeadcount(d, company);
      if(!mh) return '';
      return kpiGaugeCard('稼働人員数（' + mh.date.slice(5) + ' 出退勤打刻）', mh.actual, mh.target, v => (v===null||v===undefined)?'—':v+'名', 'headcount',
        {size: 104, stroke: 10, extraHtml: headcountSplitHtml(mh), sigFn: headcountSignal, targetLabel: '稼働予定者', sigNote: mh.date.slice(5) + (CURRENT_PERIOD === 'day' ? '（選択日）' : '（本日／直近の稼働日）') + 'に打刻ありの人数（青80%以上・黄50%以上）' + (mh.extra ? `／予定外の打刻${mh.extra}名` : '')});
    })(),
  ].filter(Boolean);
  document.getElementById('companyKpiGaugeTopTitle').textContent = company;
  document.getElementById('companyKpiGaugeTopCard').style.display = gauges.length ? '' : 'none';
  const gaugeWrap = document.getElementById('companyKpiGaugeTopWrap');
  gaugeWrap.innerHTML = gauges.join('');
  gaugeWrap.querySelectorAll('.kpi-gauge[data-tile]').forEach(el=>{
    el.addEventListener('click', ()=> openTileDrill(el.dataset.tile));
  });
  const rate = (c && c.apo_kakutoku) ? (c.clo_seiyaku/c.apo_kakutoku*100) : 0;
  document.getElementById('tileApo').innerHTML = `${yen(c?c.apo_kakutoku:0)}<span class="unit">件</span>`;
  const _showClo = hasCloser(company);
  document.getElementById('tileSei').innerHTML = seiSplitHtml(c?c.apo_seiyaku:0, c?c.clo_seiyaku:0, _showClo);
  document.getElementById('tileSeiSub').textContent = `「${company}」に絞り込み中（全社集計ではありません）` + (_showClo ? '' : '・クローザーがいないためクロ成約は非表示');
  document.getElementById('tileUri').innerHTML = `${yen(c?c.uriage:0)}<span class="unit">円</span>`;
  document.getElementById('tileRate').innerHTML = `${rate.toFixed(1)}<span class="unit">%</span>`;
  if(isTodayDaySelected() && ATTENDANCE_ALERT){
    const active = realtimeActiveRecords(company);
    document.getElementById('tileHeadcountLabel').textContent = 'リアルタイム稼働中人数';
    document.getElementById('tileHeadcountSub').textContent =
      '直近の自動更新時点で出勤打刻あり・退勤未打刻の人数（最大5分ラグ）・クリックで内訳';
    document.getElementById('tileHeadcount').innerHTML = `${yen(active.length)}<span class="unit">名</span>`;
    document.getElementById('tileHeadcountPictogram').innerHTML = personPictogram(active.length, {unit:1, cap:20});
  } else {
    document.getElementById('tileHeadcountLabel').textContent = '稼働人員数（出勤打刻あり）';
    document.getElementById('tileHeadcountSub').textContent = 'Cyzen出勤報告・直販含む延べ社数計';
    document.getElementById('tileHeadcount').innerHTML = `${yen(c&&c.headcount!=null?c.headcount:0)}<span class="unit">名</span>`;
    document.getElementById('tileHeadcountPictogram').innerHTML = personPictogram(c&&c.headcount!=null?c.headcount:0, {unit:1, cap:20});
  }
  document.getElementById('tileApoAchievers').innerHTML = `${yen(c?(c.apo_achiever_count||0):0)}<span class="unit">名</span>`;
  document.getElementById('tileSeiyakuAchievers').innerHTML = `${yen(c?(c.seiyaku_achiever_count||0):0)}<span class="unit">名</span>`;
  if(ATTENDANCE_ALERT){
    document.getElementById('tileSpotActiveWrap').style.display = '';
    document.getElementById('tileRouteActiveWrap').style.display = '';
    document.getElementById('tileResetAlertWrap').style.display = '';
    const recs = ATTENDANCE_ALERT.records.filter(r=>r.company===company);
    const spotN = recs.filter(r=>r.spot_count>0).length;
    const routeN = recs.filter(r=>r.route_count>0).length;
    const total = recs.length;
    const spotRate = total ? round1(spotN/total*100) : null;
    const routeRate = total ? round1(routeN/total*100) : null;
    document.getElementById('tileSpotActive').innerHTML = `${yen(spotN)}<span class="unit">名</span>`;
    document.getElementById('tileSpotActiveSub').textContent =
      `稼働率${spotRate===null?'—':spotRate.toFixed(1)+'%'}（${spotN}/${total}名）・スポット作成・更新実績あり（${company}のみ）`;
    document.getElementById('tileRouteActive').innerHTML = `${yen(routeN)}<span class="unit">名</span>`;
    document.getElementById('tileRouteActiveSub').textContent =
      `稼働率${routeRate===null?'—':routeRate.toFixed(1)+'%'}（${routeN}/${total}名）・Cyzenルート自動記録あり（${company}のみ）`;
    document.getElementById('tileResetAlert').innerHTML = `${yen(c && c.attendance_alert_needsaction!=null ? c.attendance_alert_needsaction : 0)}<span class="unit">名</span>`;
  }
  if(d.visits && c){
    document.getElementById('tileTaimenWrap').style.display = '';
    document.getElementById('tileTaimenRateWrap').style.display = '';
    document.getElementById('tileSpotTotalWrap').style.display = '';
    document.getElementById('tileTaimen').innerHTML = `${yen(c.taimen_count||0)}<span class="unit">件</span>`;
    document.getElementById('tileTaimenSub').textContent = `「${company}」の対面数（新規/再訪の内訳は全社タイルのみ対応）`;
    document.getElementById('tileTaimenRate').innerHTML =
      `${c.taimen_rate===null||c.taimen_rate===undefined?'—':c.taimen_rate.toFixed(1)}<span class="unit">%</span>`;
    document.getElementById('tileSpotTotal').innerHTML = `${yen((c.new_visit_count||0)+(c.revisit_count||0))}<span class="unit">件</span>`;
  } else {
    document.getElementById('tileTaimenWrap').style.display = 'none';
    document.getElementById('tileTaimenRateWrap').style.display = 'none';
    document.getElementById('tileSpotTotalWrap').style.display = 'none';
  }
}

function renderPeriodMeta(){
  const d = currentData();
  document.getElementById('periodLabel').textContent = `${d.start}〜${d.end}`;
  document.getElementById('prevPeriodLabel').textContent = (d.prev_start && d.prev_end) ? `${d.prev_start}〜${d.prev_end}` : '—';
}

function escapeHtml(s){
  return String(s??'').replace(/[&<>"']/g, m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function populateTopicChannelFilter(){
  const sel = document.getElementById('topicChannelFilter');
  const channels = [...new Set(SLACK_TOPICS.map(t=>t.channel))].sort((a,b)=>a.localeCompare(b,'ja'));
  channels.forEach(ch=>{
    const opt = document.createElement('option');
    opt.value = ch; opt.textContent = ch;
    sel.appendChild(opt);
  });
}

function renderTopics(){
  renderKawakamiTimeline();
  const d = currentData();
  const chFilter = document.getElementById('topicChannelFilter').value;
  const kindFilter = document.getElementById('topicKindFilter').value;
  const items = SLACK_TOPICS.filter(t=>
    t.date >= d.start && t.date <= d.end &&
    (!chFilter || t.channel===chFilter) &&
    (!kindFilter || t.kind===kindFilter)
  ).slice().sort((a,b)=> String(b.ts).localeCompare(String(a.ts)));
  const list = document.getElementById('topicList');
  if(!items.length){
    list.innerHTML = '<div class="topic-empty">この期間・条件に該当するトピックスはありません。</div>';
    return;
  }
  list.innerHTML = items.map(t=>{
    const body = escapeHtml(t.text);
    const clamp = body.length > 200 ? 'clamped' : '';
    return `<div class="topic-card">
      <div class="topic-head"><span><span class="topic-kind">${escapeHtml(t.kind)}</span> <b>${escapeHtml(t.channel)}</b>　${escapeHtml(t.author)}　${t.date}</span></div>
      <div class="topic-text ${clamp}" onclick="this.classList.remove('clamped')">${body}</div>
      <div class="topic-foot"><span>${t.thread_replies ? 'スレッド返信 '+t.thread_replies+'件' : ''}</span><a href="${t.permalink}" target="_blank" rel="noopener">Slackで見る →</a></div>
    </div>`;
  }).join('');
}

// ==================== ② 川上さん日報タイムライン・週次抽出サマリー ====================
function kawakamiReports(){
  return SLACK_TOPICS.filter(t=> t.kind==='日報' && (t.author||'').includes('川上'));
}
function fmtDateSlash(dt){
  return `${dt.getFullYear()}/${String(dt.getMonth()+1).padStart(2,'0')}/${String(dt.getDate()).padStart(2,'0')}`;
}
// 日報テキストは書式不定のため、典型パターン（例:「クロージング：成約26/28件・売上6,154.9万」）に
// マッチすれば抽出して見せ、マッチしなければ元テキストをそのまま見せる程度の簡易パーサー。
function extractReportMetrics(text){
  const out = {};
  let m;
  m = text.match(/成約\s*(\d+)\s*[\/／]\s*(\d+)\s*件/);
  if(m) out['成約'] = `${m[1]}/${m[2]}件`;
  else { m = text.match(/成約\s*(\d+)\s*件/); if(m) out['成約'] = `${m[1]}件`; }
  m = text.match(/売上\s*([\d,]+(?:\.\d+)?)\s*万/);
  if(m) out['売上'] = `${m[1]}万円`;
  m = text.match(/成約率\s*([\d.]+)\s*%/);
  if(m) out['成約率'] = `${m[1]}%`;
  return out;
}
function renderKawakamiTimeline(){
  const el = document.getElementById('kawakamiTimeline');
  if(!el) return;
  const cutoff = new Date(); cutoff.setDate(cutoff.getDate()-14);
  const cutoffStr = fmtDateSlash(cutoff);
  const items = kawakamiReports().filter(t=>t.date >= cutoffStr).sort((a,b)=> a.date.localeCompare(b.date));
  if(!items.length){
    el.innerHTML = '<div class="topic-empty">直近2週間分の川上さんの日報データはまだありません（日次運用で slack_topics.json に蓄積され次第、ここに時系列表示されます）。</div>';
    return;
  }
  el.innerHTML = items.map(t=>{
    const metrics = extractReportMetrics(t.text);
    const metricHtml = Object.keys(metrics).length
      ? Object.entries(metrics).map(([k,v])=>`<span class="pill flat">${escapeHtml(k)}: ${escapeHtml(v)}</span>`).join(' ')
      : '';
    return `<div class="topic-card">
      <div class="topic-head"><span><span class="topic-kind">日報</span> <b>${escapeHtml(t.channel)}</b>　${escapeHtml(t.author)}　${t.date}</span></div>
      <div class="topic-text">${escapeHtml(t.text)}</div>
      <div class="topic-foot"><span>${metricHtml}</span><a href="${t.permalink}" target="_blank" rel="noopener">Slackで見る →</a></div>
    </div>`;
  }).join('');
}
function renderKawakamiWeeklyCard(){
  const el = document.getElementById('kawakamiWeeklyCard');
  if(!el) return;
  const weeks = last4Weeks();
  const w = weeks[weeks.length-1];
  if(!w){ el.innerHTML=''; return; }
  const items = kawakamiReports().filter(t=> t.date >= w.start && t.date <= w.end).sort((a,b)=>a.date.localeCompare(b.date));
  if(!items.length){
    el.innerHTML = `<div class="note"><b>${escapeHtml(w.label)}</b>: 川上さんの日報データがまだありません（該当週の日報が蓄積され次第、成約/売上/成約率をここに自動抽出表示します）。</div>`;
    return;
  }
  const cards = items.map(t=>{
    const metrics = extractReportMetrics(t.text);
    const body = Object.keys(metrics).length
      ? Object.entries(metrics).map(([k,v])=>`<span class="pill flat">${escapeHtml(k)}: ${escapeHtml(v)}</span>`).join(' ')
      : escapeHtml(t.text.length>150 ? t.text.slice(0,150)+'…' : t.text);
    return `<div style="margin-bottom:6px;">${t.date}　${body}</div>`;
  }).join('');
  el.innerHTML = `<div class="note"><b>${escapeHtml(w.label)} 川上さん日報からの抽出サマリー</b><div style="margin-top:6px;">${cards}</div></div>`;
}

const TAB_LABELS = {'p-company':'企業別ランキング','p-apo':'アポインターランキング','p-soutiku':'創蓄アポインターランキング','p-closer':'クローザーランキング','p-personal':'個人KPI','p-naihan':'直販メンバー','p-topics':'Slackトピックス','p-outreach':'開拓先パートナー','p-route':'行動分析','p-trend':'傾向分析','p-decline':'下落メンバー','p-exec':'責任者会議','p-tsuji':'辻さん向け週次','p-camp':'合宿効果','p-terakoya':'寺子屋参加者','p-newstarter':'新規・増員者'};

function priorityPill(p){
  const cls = {'S':'good','A':'mid','B':'flat','C':'low'}[p] || 'flat';
  return `<span class="pill ${cls}">${escapeHtml(p)}</span>`;
}

let OUTREACH_FILTER = null; // 反応ステータス名。null=デフォルト（優先順位付けリスト）

function outreachRows(){
  if(!OUTREACH) return [];
  return OUTREACH_FILTER ? OUTREACH.all_candidates.filter(c=>c.response===OUTREACH_FILTER) : OUTREACH.priority_candidates;
}

function renderOutreachTable(){
  const rows = outreachRows();
  document.getElementById('outreachListTitle').textContent = OUTREACH_FILTER
    ? `反応「${OUTREACH_FILTER}」の候補（${rows.length}件・全候補対象）`
    : `優先順位付けリスト（積極アプローチ対象×未コンタクト・${rows.length}件）— 会社名クリックで詳細`;
  const cols = ['優先度','会社名','エリア','フォロワー','事業内容','該当キーワード','追加日','SNS'];
  const thead = '<thead><tr>' + cols.map(c=>`<th>${c}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (rows.length ? rows.map((c,i)=>
    `<tr><td>${priorityPill(c.priority)}</td><td class="name clickable-name" data-idx="${i}">${escapeHtml(c.company)}</td><td class="company">${escapeHtml(c.area)}</td>` +
    `<td class="num">${escapeHtml(c.followers)}</td><td>${escapeHtml(c.business)}</td><td>${escapeHtml(c.keyword)}</td>` +
    `<td>${escapeHtml(c.added)}</td><td>${c.sns ? `<a href="${c.sns.replace(/"/g,'&quot;')}" target="_blank" rel="noopener">開く</a>` : '—'}</td></tr>`
  ).join('') : '<tr><td colspan="8" style="text-align:center;color:var(--text-sub);">該当候補なし</td></tr>') + '</tbody>';
  const table = document.getElementById('t-outreach');
  table.innerHTML = thead + tbody;
  table.querySelectorAll('.clickable-name').forEach(td=>{
    td.addEventListener('click', ()=> openOutreachDetail(rows[parseInt(td.dataset.idx)]));
  });
}

function renderAiSummary(){
  const card = document.getElementById('aiSummaryCard');
  if(!AI_SUMMARY){ card.style.display = 'none'; return; }
  card.style.display = 'block';
  document.getElementById('aiSummaryMeta').textContent = `対象: ${AI_SUMMARY.period_label || '—'}　|　生成: ${AI_SUMMARY.generated_at || '—'}`;
  const fill = (id, items) => {
    const el = document.getElementById(id);
    el.innerHTML = (items && items.length) ? items.map(t=>`<li>${escapeHtml(t)}</li>`).join('') : '<li style="color:var(--text-sub);">該当なし</li>';
  };
  fill('aiSummaryFocus', AI_SUMMARY.focus_points);
  fill('aiSummaryAlerts', AI_SUMMARY.alerts);
  fill('aiSummaryActions', AI_SUMMARY.next_actions);
  document.getElementById('aiSummaryNote').textContent = AI_SUMMARY.note || '';
}

// ==================== ⑩ 責任者会議タブ ====================
let EXEC_CUSTOM_RANGE = null; // {start:'YYYY-MM-DD', end:'YYYY-MM-DD'} | null（null=既定の今月）
function execMonthData(){
  if(EXEC_CUSTOM_RANGE){
    const d = buildCustomRangeData(EXEC_CUSTOM_RANGE.start, EXEC_CUSTOM_RANGE.end);
    if(d) return d;
  }
  return PERIODS.month;
}
// 完工数は日別データを当月分（COMPLETION.daily_cumulative）しか持たないため、この範囲でのみ差分計算できる。
// 前月にまたがる期間や範囲外の日を選んだ場合はnull（呼び出し側で「—」表示にフォールバック）。
function completionForRange(startYMD, endYMD){
  if(!COMPLETION.available) return null;
  const arr = COMPLETION.daily_cumulative;
  if(!arr || !arr.length) return null;
  const start = startYMD.replaceAll('-', '/'), end = endYMD.replaceAll('-', '/');
  const startIdx = arr.findIndex(a=>a.date===start);
  const endIdx = arr.findIndex(a=>a.date===end);
  if(startIdx<0 || endIdx<0) return null;
  const prevCount = startIdx>0 ? arr[startIdx-1].count : 0;
  const prevUriage = startIdx>0 ? arr[startIdx-1].uriage : 0;
  return {count: arr[endIdx].count - prevCount, uriage: arr[endIdx].uriage - prevUriage};
}

function daysInMonthOf(dateStr){
  const parts = dateStr.split('/').map(Number);
  return new Date(parts[0], parts[1], 0).getDate();
}
function dayOfMonthOf(dateStr){ return Number(dateStr.split('/')[2]); }

// ---------- 稼働人員数（目標を稼働率100%の基準とし、前日/前週/前月比で推移を見る。2026-08-03追加。
// 2026-08-04追加: 出勤打刻あり・スポット作成あり・ルート自動記録あり の3集計方法で並べて見られるように拡張） ----------
// アポ数・売上のような「月内で積み上がり続けるフロー型」の値ではなく「その期間に1回でも稼働した人数（重複排除）」
// というストック型の値のため、経過日数で目標を按分する「オンペース比」を当てはめると実態と合わない
// （月初の数日でほぼ全員分が出揃ってしまい、680%のような非現実的な数字になる）。ここでは目標人数をそのまま
// 稼働率100%の基準とし、同じ粒度（日/週/月）・同じ集計方法同士の前回比較でしか判断しない。
// 出勤打刻(Cyzen「出勤」ボタン)は押し忘れが多く最も過小カウントになりやすい実態が既知（SKILL.md参照）ため、
// スポット作成(訪問先レコード作成)・ルート自動記録(バックグラウンドGPS)の2つも同じ目標基準で並べて見せることで、
// 打刻ベースの数字がどれだけ実態より低く出ているかを可視化する。
function dateFromYMD(s){ const [y,m,d] = s.split('/').map(Number); return new Date(y, m-1, d); }
function fmtYMD(dt){
  const y = dt.getFullYear(), m = String(dt.getMonth()+1).padStart(2,'0'), d = String(dt.getDate()).padStart(2,'0');
  return `${y}/${m}/${d}`;
}
function normNameJs(n){
  return (n||'').trim().replaceAll(' ','').replaceAll('　','').replaceAll('髙','高').replaceAll('濵','濱');
}
// startYMD/endYMD: 'YYYY/MM/DD'（DAILY_PERIODSのキーと同じ書式）。戻り値の各カウントは、対象範囲に
// その集計方法のデータが1日も無ければnull（＝UI側で「—」表示）、データはあるが0名ならそのまま0。
function headcountByMethod(startYMD, endYMD){
  const dates = Object.keys(DAILY_PERIODS).filter(d => d >= startYMD && d <= endYMD);
  const attendanceNames = new Set(), spotNames = new Set();
  let spotAvailable = false;
  dates.forEach(date=>{
    const dp = DAILY_PERIODS[date];
    (dp.attendance_person_rows || []).forEach(r => attendanceNames.add(normNameJs(r[0])));
    if(dp.visits && dp.visits.person){
      spotAvailable = true;
      Object.keys(dp.visits.person).forEach(n => spotNames.add(normNameJs(n)));
    }
  });
  const startHyphen = startYMD.replaceAll('/','-'), endHyphen = endYMD.replaceAll('/','-');
  const routeDates = Object.keys(ROUTE_HISTORY || {}).filter(d => d >= startHyphen && d <= endHyphen);
  const routeNames = new Set();
  routeDates.forEach(date=>{
    const dayData = ROUTE_HISTORY[date];
    Object.keys(dayData).forEach(name=>{
      if((dayData[name].route_count || 0) > 0) routeNames.add(normNameJs(name));
    });
  });
  return {
    attendance: dates.length ? attendanceNames.size : null,
    spot: spotAvailable ? spotNames.size : null,
    route: routeDates.length ? routeNames.size : null,
  };
}
function headcountRateOf(hc, target){
  return (target && hc!==null && hc!==undefined) ? round1(hc/target*100) : null;
}
// トップ画面の「稼働人員数・詳細」タイル。上部の表示期間ピッカー（日次/週次/月次/カスタム）で
// 選択中の期間に連動し、その期間固有の実人数（出勤打刻あり基準・重複排除済み）を出す
// （2026-08-25修正・小宮山さんの指摘＝日付を変えても「本日」の値に固定されたままだったのを解消）。
function renderDailyHeadcountTile(){
  const wrap = document.getElementById('tileDailyHeadcountWrap');
  const d = currentData();
  if(!d || !d.start){ wrap.style.display = 'none'; return; }
  const hc = headcountByMethod(d.start, d.end);
  const periodLabel = d.start === d.end ? d.start : `${d.start}〜${d.end}`;
  document.getElementById('tileDailyHeadcountDate').textContent = periodLabel;
  document.getElementById('tileDailyHeadcount').innerHTML =
    `${hc.attendance===null||hc.attendance===undefined?'—':hc.attendance}<span class="unit">名</span>`;
  const spotTxt = hc.spot===null||hc.spot===undefined ? '—' : hc.spot;
  const routeTxt = hc.route===null||hc.route===undefined ? '—' : hc.route;
  document.getElementById('tileDailyHeadcountSub').textContent =
    `出勤打刻あり基準（参考: スポット作成あり${spotTxt}名／ルート自動記録あり${routeTxt}名）`;
}
function trendPtCell(deltaPt, prevHc, prevLabel){
  const prevTxt = (prevHc===null||prevHc===undefined) ? `${prevLabel}データなし` : `${prevLabel}${prevHc}名`;
  if(deltaPt===null||deltaPt===undefined) return `<span class="pill flat">—</span> <span class="sub" style="font-size:11px;">（${prevTxt}）</span>`;
  const cls = deltaPt>0 ? 'delta-up' : deltaPt<0 ? 'delta-down' : '';
  const arrow = deltaPt>0 ? '▲' : deltaPt<0 ? '▼' : '→';
  return `<span class="${cls}">${arrow}${Math.abs(deltaPt).toFixed(1)}pt</span> <span class="sub" style="font-size:11px;">（${prevTxt}）</span>`;
}
function hcRateCell(hc, prevHc, target, prevLabel){
  const rate = headcountRateOf(hc, target);
  const prevRate = headcountRateOf(prevHc, target);
  const deltaPt = (rate!==null && prevRate!==null) ? round1(rate-prevRate) : null;
  return `<div style="display:flex; flex-direction:column; gap:4px; align-items:flex-start;">
    <div style="display:flex; align-items:center; gap:6px;">${onPacePill(rate, true)}<span style="font-size:12px; color:var(--text-sub);">実績${hc===null||hc===undefined?'—':hc}名</span></div>
    <div>${trendPtCell(deltaPt, prevHc, prevLabel)}</div>
  </div>`;
}
function renderExecHeadcountRate(){
  const target = TARGETS.monthly.chinin;
  document.getElementById('hcRateTarget').textContent = (target===null||target===undefined) ? '未設定（上のフォームで設定してください）' : target;

  const todayDate = DAILY_DATES[0], yestDate = DAILY_DATES[1];
  const emptyM = {attendance:null, spot:null, route:null};
  const todayHcM = todayDate ? headcountByMethod(todayDate, todayDate) : emptyM;
  const yestHcM = yestDate ? headcountByMethod(yestDate, yestDate) : emptyM;

  const curWeekMeta = WEEKLY_PERIOD_LIST[WEEKLY_PERIOD_LIST.length-1];
  const curWeekData = WEEKLY_PERIODS[curWeekMeta.key];
  const weekHcM = headcountByMethod(curWeekData.start, curWeekData.end);
  const prevWeekHcM = (curWeekData.prev_start && curWeekData.prev_end)
    ? headcountByMethod(curWeekData.prev_start, curWeekData.prev_end) : emptyM;

  const curMonthData = MONTHLY_PERIODS[CURRENT_MONTH_KEY] || PERIODS.month;
  const monthHcM = headcountByMethod(curMonthData.start, curMonthData.end);
  const elapsedDays = dayOfMonthOf(curMonthData.end);
  const curStart = dateFromYMD(curMonthData.start);
  const prevMonthStartDt = new Date(curStart.getFullYear(), curStart.getMonth()-1, 1);
  const daysInPrevMonth = new Date(prevMonthStartDt.getFullYear(), prevMonthStartDt.getMonth()+1, 0).getDate();
  const prevMonthEndDt = new Date(prevMonthStartDt.getFullYear(), prevMonthStartDt.getMonth(), Math.min(elapsedDays, daysInPrevMonth));
  const prevMonthHcM = headcountByMethod(fmtYMD(prevMonthStartDt), fmtYMD(prevMonthEndDt));

  const methods = [
    {key:'attendance', label:'出勤打刻あり'},
    {key:'spot', label:'スポット作成あり'},
    {key:'route', label:'ルート自動記録あり'},
  ];

  const table = document.getElementById('t-exec-hcrate');
  const thead = `<thead><tr><th>集計方法</th>` +
    `<th>当日（${todayDate||'—'}）</th>` +
    `<th>直近週（${escapeHtml(curWeekMeta.label)}）</th>` +
    `<th>当月（${curMonthData.start}〜${curMonthData.end}）</th></tr></thead>`;
  const tbody = '<tbody>' + methods.map(m => {
    return `<tr><td class="name">${m.label}</td>` +
      `<td>${hcRateCell(todayHcM[m.key], yestHcM[m.key], target, '前日')}</td>` +
      `<td>${hcRateCell(weekHcM[m.key], prevWeekHcM[m.key], target, '前週')}</td>` +
      `<td>${hcRateCell(monthHcM[m.key], prevMonthHcM[m.key], target, '前月同日数')}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function onPaceRatio(actual, target, elapsed, total){
  if(!target || !elapsed || !total) return null;
  const idealSoFar = target * (elapsed/total);
  if(!idealSoFar) return null;
  return actual / idealSoFar * 100;
}
function onPaceClass(ratio){
  if(ratio===null||ratio===undefined) return 'flat';
  if(ratio>=100) return 'good';
  if(ratio>=85) return 'mid';
  return 'low';
}
function onPacePill(ratio, isPrimary){
  if(!isPrimary) return `<span class="pill flat">${ratio===null?'—':ratio.toFixed(0)+'%'}（参考）</span>`;
  if(ratio===null||ratio===undefined) return '<span class="pill flat">—</span>';
  return `<span class="pill ${onPaceClass(ratio)}">${ratio.toFixed(0)}%</span>`;
}
function progressBar(ratio, isPrimary){
  const pct = ratio===null||ratio===undefined ? 0 : Math.max(0, Math.min(140, ratio));
  const color = !isPrimary ? 'var(--text-xs)' : (onPaceClass(ratio)==='good'?'var(--success)':onPaceClass(ratio)==='mid'?'var(--warn)':'var(--danger)');
  return `<div style="position:relative; background:var(--border); border-radius:6px; height:10px; width:160px; overflow:hidden;">
    <div style="position:absolute; left:0; top:0; bottom:0; width:${Math.min(100,pct/1.4)}%; background:${color};"></div>
    <div style="position:absolute; left:${100/1.4}%; top:-2px; bottom:-2px; width:1px; background:var(--text-sub);" title="理想進捗ライン(100%)"></div>
  </div>`;
}

function execKpiRows(){
  const d = execMonthData();
  const tot = d.totals;
  const elapsed = dayOfMonthOf(d.end);
  const total = daysInMonthOf(d.end);
  const comp = EXEC_CUSTOM_RANGE ? completionForRange(EXEC_CUSTOM_RANGE.start, EXEC_CUSTOM_RANGE.end)
    : (COMPLETION.available ? COMPLETION.month : null);
  const compNote = comp ? '' : (COMPLETION.available
    ? (EXEC_CUSTOM_RANGE ? 'この期間の完工数データは未取得（当月＋前月の日次内訳のみ対応）' : '')
    : '完工数データ未取得（--completion-dir未指定）');
  return [
    {label:'成約数', unit:'件', target:TARGETS.monthly.seiyaku, actual:tot.clo_seiyaku, primary:true},
    {label:'完工数', unit:'件', target:TARGETS.monthly.kanko, actual:comp?comp.count:null, primary:true, note: compNote},
    {label:'売上', unit:'円', target:TARGETS.monthly.uriage, actual:tot.uriage, primary:true, fmt:yen},
    {label:'アポ数', unit:'件', target:TARGETS.monthly.apo, actual:tot.apo_kakutoku, primary:false},
    {label:'商談数', unit:'件', target:TARGETS.monthly.shodan, actual:null, primary:false, note:'商談パイプラインデータ未取得のため空欄'},
  ].map(r=>{
    const ratio = (r.actual!==null && r.actual!==undefined) ? onPaceRatio(r.actual, r.target, elapsed, total) : null;
    return Object.assign(r, {elapsed, total, ratio});
  });
}

function renderExecSummary(){
  const rows = execKpiRows();
  const table = document.getElementById('t-exec-summary');
  const fmt = v => v===null||v===undefined ? '—' : (typeof v==='number' ? v.toLocaleString('ja-JP') : v);
  const thead = '<thead><tr><th>KPI</th><th class="num">目標</th><th class="num">実績</th><th>進捗(オンペース比)</th><th></th></tr></thead>';
  const tbody = '<tbody>' + rows.map(r=>{
    const targetTxt = r.target===null||r.target===undefined ? '未設定' : (r.fmt?r.fmt(r.target):fmt(r.target))+r.unit;
    const actualTxt = (r.actual===null||r.actual===undefined) ? '—' : (r.fmt?r.fmt(r.actual):fmt(r.actual))+r.unit;
    return `<tr><td class="name">${r.label}${r.note?`<div class="reason-text">${escapeHtml(r.note)}</div>`:''}</td>` +
      `<td class="num">${targetTxt}</td><td class="num">${actualTxt}</td>` +
      `<td>${progressBar(r.ratio, r.primary)}</td><td>${onPacePill(r.ratio, r.primary)}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function last4Weeks(){
  return WEEKLY_PERIOD_LIST.slice(-4);
}

function renderExecWeekly(){
  const weeks = last4Weeks();
  const table = document.getElementById('t-exec-weekly');
  const thead = '<thead><tr><th>週</th><th class="num">成約数</th><th class="num">前週比</th>' +
    '<th class="num">完工数</th><th class="num">前週比</th><th class="num">アポ数</th><th class="num">前週比</th>' +
    '<th class="num">稼働人員数</th></tr></thead>';
  const rowsData = weeks.map(w=>{
    const wd = WEEKLY_PERIODS[w.key];
    const comp = (COMPLETION.available && COMPLETION.weekly[w.key]) ? COMPLETION.weekly[w.key] : null;
    return {label: w.label, seiyaku: wd.totals.clo_seiyaku, apo: wd.totals.apo_kakutoku,
             kanko: comp ? comp.count : null, headcount: wd.total_headcount};
  });
  const arrow = (cur, prev) => {
    if(prev===null||prev===undefined||cur===null||cur===undefined) return '—';
    if(prev===0) return '—';
    const pct = (cur-prev)/prev*100;
    const cls = pct>=0 ? 'delta-up' : 'delta-down';
    const ar = pct>=0 ? '↑' : '↓';
    return `<span class="${cls}">${ar}${Math.abs(pct).toFixed(0)}%</span>`;
  };
  const tbody = '<tbody>' + rowsData.map((r,i)=>{
    const prev = i>0 ? rowsData[i-1] : null;
    const isLast = i === rowsData.length-1;
    return `<tr style="${isLast?'background:var(--blue-pale);':''}">` +
      `<td class="name">${escapeHtml(r.label)}</td>` +
      `<td class="num">${r.seiyaku}</td><td class="num">${prev?arrow(r.seiyaku,prev.seiyaku):'—'}</td>` +
      `<td class="num">${r.kanko===null?'—':r.kanko}</td><td class="num">${(prev&&prev.kanko!==null&&r.kanko!==null)?arrow(r.kanko,prev.kanko):'—'}</td>` +
      `<td class="num">${r.apo}</td><td class="num">${prev?arrow(r.apo,prev.apo):'—'}</td>` +
      `<td class="num">${r.headcount===null||r.headcount===undefined?'—':r.headcount}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

// 着地予測タイルに出すKPIと、FORECAST.metrics のキー・目標値の対応。
// 完工数はモデル対象外（完工は成約から遅れて発生するストック型で、日次の発生プロファイルが
// 成約と別物のため。データが揃うまで単純日割りのまま据え置く）。
const FORECAST_TILES = [
  {key:'seiyaku',      target:()=>TARGETS.monthly.seiyaku, unit:'件'},
  {key:'uriage',       target:()=>TARGETS.monthly.uriage,  unit:'円', fmt:yen},
  {key:'apo',          target:()=>TARGETS.monthly.apo,     unit:'件'},
  {key:'seiyaku_rate', target:()=>null,                    unit:'%'},
  {key:'workforce',    target:()=>TARGETS.monthly.chinin,  unit:'名'},
  {key:'apo_achiever', target:()=>null,                    unit:'名'},
];

function renderExecForecast(){
  const el = document.getElementById('execForecastTiles');
  const meta = document.getElementById('execForecastMeta');
  if(!FORECAST || !FORECAST.metrics){
    el.innerHTML = '<div class="topic-empty">着地予測データが未取得です。</div>';
    if(meta) meta.textContent = '';
    return;
  }
  if(meta){
    const mdl = FORECAST.model || {};
    meta.innerHTML = `基準日 <b>${escapeHtml(FORECAST.asof)}</b>（${FORECAST.elapsed_days}/${FORECAST.days_in_month}日経過）。` +
      `曜日ごとの稼働量の差が大きい事業特性に合わせ、<b>経過分の実績はそのまま確定値として使い、残り日数に「その日の区分（平日／土日／祝日／火曜）の過去${mdl.train_window_months}ヶ月平均」を加算する</b>方式で算出しています。` +
      `従来の単純日割り（実績÷経過日数×月日数）は過去15ヶ月の実データで平均9〜15%外していたため置き換えました。` +
      `<span style="color:var(--warn);">「参考値」表示の指標は、元データの蓄積月数が足りず精度検証ができていないものです。</span>` +
      (FORECAST.metrics.seiyaku && FORECAST.metrics.seiyaku.method === 'schedule' ? `<br>${forecastMethodNote()}` : '');
  }
  el.innerHTML = FORECAST_TILES.map(t=>{
    const m = FORECAST.metrics[t.key];
    if(!m || !m.available){
      const label = m ? m.label : t.key;
      return `<div class="tile"><div class="label">${escapeHtml(label)} 着地予測</div><div class="value">—</div>` +
        `<div class="sub">${escapeHtml((m && m.reason) || 'データ未取得')}</div></div>`;
    }
    const fmt = v => (v === null || v === undefined) ? '—' : (t.fmt ? t.fmt(v) : v.toLocaleString('ja-JP'));
    const target = t.target();
    const hasTarget = target!==null && target!==undefined;
    const diff = hasTarget ? m.forecast - target : null;
    const diffTxt = diff===null ? '' : `　差分 <span class="${diff>=0?'delta-up':'delta-down'}">${diff>=0?'+':''}${fmt(diff)}${t.unit}</span>`;
    const gaugePct = hasTarget && target ? (m.forecast/target*100) : null;
    // ストック型（人数）は backtest を持たないので、verified だけで判定せず存在チェックする
    const bt = m.backtest;
    const badge = !m.verified
      ? `<span class="pill mid" style="margin-left:6px;">参考値</span>`
      : (bt ? `<span class="pill good" style="margin-left:6px;">検証済 誤差±${bt.mape}%</span>`
            : `<span class="pill good" style="margin-left:6px;">検証済</span>`);
    const note = !m.verified
      ? (m.note || '精度未検証')
      : (bt ? `過去${bt.n_months}ヶ月で検証（平均絶対誤差${bt.mape}%・最大${bt.max_error}%）`
            : `過去${m.n_train_months}ヶ月の到達率（月末値の${Math.round(m.completion_ratio*100)}%が${FORECAST.elapsed_days}日時点で確定する傾向）から算出`);
    return `<div class="tile" style="display:flex; align-items:center; justify-content:space-between; gap:10px;">
      <div style="min-width:0;">
        <div class="label">${escapeHtml(m.label)} 着地予測${badge}</div>
        <div class="value">${fmt(m.forecast)}<span class="unit">${t.unit}</span></div>
        ${m.forecast_low != null ? `<div class="sub">幅 ${fmt(m.forecast_low)}〜${fmt(m.forecast_high)}${t.unit}</div>` : ''}
        <div class="sub">実績 ${fmt(m.actual)}${t.unit}　目標 ${hasTarget?fmt(target)+t.unit:'未設定'}${diffTxt}</div>
        <div class="reason-text">${escapeHtml(note)}</div>
      </div>
      ${gaugePct!==null?gaugeRing(gaugePct, {size:52, stroke:5}):''}
    </div>`;
  }).join('');
}

function renderExecTrendChart(){
  const el = document.getElementById('execTrendChart');
  const d = execMonthData();
  const dates = [...DAILY_DATES].filter(dt=>dt>=d.start && dt<=d.end).sort();
  if(!dates.length){ el.innerHTML = '<div class="topic-empty">データがありません</div>'; return; }
  let running = 0;
  const seiyakuCum = dates.map(dt=>{ running += DAILY_PERIODS[dt].totals.clo_seiyaku; return running; });
  const total = daysInMonthOf(d.end);
  const target = TARGETS.monthly.seiyaku || 0;
  const w = 760, h = 220, pad = 30;
  const maxY = Math.max(target, ...seiyakuCum, 1) * 1.1;
  const xAt = i => pad + i/(total-1||1) * (w-2*pad);
  const yAt = v => h-pad - v/maxY*(h-2*pad);
  const linePts = seiyakuCum.map((v,i)=>`${xAt(i)},${yAt(v)}`).join(' ');
  const idealPts = `${xAt(0)},${yAt(0)} ${xAt(total-1)},${yAt(target)}`;
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" style="width:100%; max-width:${w}px; height:auto;">
    <line x1="${pad}" y1="${h-pad}" x2="${w-pad}" y2="${h-pad}" stroke="var(--border)" />
    <line x1="${pad}" y1="${pad}" x2="${pad}" y2="${h-pad}" stroke="var(--border)" />
    <polyline points="${idealPts}" fill="none" stroke="var(--text-xs)" stroke-dasharray="4,4" stroke-width="1.5" />
    <polyline points="${linePts}" fill="none" stroke="var(--blue)" stroke-width="2.5" />
    <text x="${pad}" y="${pad-8}" font-size="11" fill="var(--text-sub)">成約数累計（実線）／理想進捗（点線・目標${target}件）</text>
  </svg>`;
}

function renderExecFunnelWeekly(){
  const weeks = last4Weeks();
  const table = document.getElementById('t-exec-funnelweekly');
  const apoSeries = weeks.map(w => WEEKLY_PERIODS[w.key].totals.apo_kakutoku);
  const seiSeries = weeks.map(w => WEEKLY_PERIODS[w.key].totals.clo_seiyaku);
  const trendEl = document.getElementById('execFunnelWeeklyTrend');
  if(trendEl){
    trendEl.innerHTML = `<div style="display:flex; gap:28px; align-items:center; flex-wrap:wrap;">
      <div><div style="font-size:11px; color:var(--text-sub); font-weight:600; margin-bottom:3px;">アポ数（直近4週）</div>${sparkline(apoSeries, {color:'var(--blue)'})}</div>
      <div><div style="font-size:11px; color:var(--text-sub); font-weight:600; margin-bottom:3px;">成約数（直近4週）</div>${sparkline(seiSeries, {color:'var(--success)'})}</div>
      <div style="font-size:11px; color:var(--text-xs);">商談数・アポ→商談・商談→成約は商談パイプラインデータ未取得のため「—」表示（Cyzen API連携フェーズ1で取得予定）</div>
    </div>`;
  }
  const thead = '<thead><tr><th>週</th><th class="num">アポ数</th><th class="num">商談数</th><th class="num">成約数</th>' +
    '<th class="num">アポ→商談</th><th class="num">商談→成約</th></tr></thead>';
  const tbody = '<tbody>' + weeks.map(w=>{
    const wd = WEEKLY_PERIODS[w.key];
    const apo = wd.totals.apo_kakutoku, sei = wd.totals.clo_seiyaku;
    return `<tr><td class="name">${escapeHtml(w.label)}</td><td class="num">${apo}</td>` +
      `<td class="num">—</td><td class="num">${sei}</td><td class="num">—</td><td class="num">—</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function renderExecArea(){
  const table = document.getElementById('t-exec-area');
  const areas = Object.keys(TARGETS.area || {});
  const thead = '<thead><tr><th>エリア</th><th class="num">目標件数</th><th class="num">成約件数</th><th class="num">進捗率</th></tr></thead>';
  const rows = areas.map(a => `<tr><td class="name">${escapeHtml(a)}</td><td class="num">${TARGETS.area[a]}</td><td class="num">—</td><td class="num">—</td></tr>`);
  const targetSum = areas.reduce((s,a)=>s+(TARGETS.area[a]||0),0);
  rows.push(`<tr style="font-weight:700;"><td class="name">合計</td><td class="num">${targetSum}</td><td class="num">—</td><td class="num">—</td></tr>`);
  table.innerHTML = thead + '<tbody>' + rows.join('') + '</tbody>';
}

function renderExecFunnelDiagram(d, tot){
  const el = document.getElementById('execFunnelDiagram');
  if(!el) return;
  const stages = [];
  if(d.visits){
    stages.push({label:'訪問', icon:'📍', value:d.visits.total_spots});
    stages.push({label:'対面', icon:'🤝', value:d.visits.taimen_count});
  }
  stages.push({label:'アポ獲得', icon:'📞', value:tot.apo_kakutoku});
  stages.push({label:'成約', icon:'🏆', value:tot.clo_seiyaku});
  el.innerHTML = funnelChart(stages);
}

function renderExecFunnelCompare(){
  const table = document.getElementById('t-exec-funnelcompare');
  const d = execMonthData();
  const tot = d.totals;
  renderExecFunnelDiagram(d, tot);
  const fr = TARGETS.funnel_rate || {};
  const apoShodanActual = null; // 商談データ未取得
  const shodanSeiyakuActual = null;
  // 訪問→対面・対面→アポの実績転換率（2026-07-29追加）: スポット台帳(--spot-csv)由来。
  // 訪問→対面 = 対面数 ÷ 全スポット数（aggregate_visits()と同じ分母定義）。
  // 対面→アポ = アポ獲得数(既存aggregate()のapo_kakutoku合計) ÷ 対面数。
  const houmonTaimenActual = d.visits ? d.visits.taimen_rate : null;
  const taimenApoActual = (d.visits && d.visits.taimen_count) ? round1(tot.apo_kakutoku / d.visits.taimen_count * 100) : null;
  const rows = [
    {label:'訪問→対面', target: fr.houmon_taimen, actual: houmonTaimenActual,
      note: d.visits ? '' : 'スポット別集計データ未取得（--spot-csv未指定）'},
    {label:'対面→アポ', target: fr.taimen_apo, actual: taimenApoActual,
      note: d.visits ? '' : 'スポット別集計データ未取得（--spot-csv未指定）'},
    {label:'アポ→商談', target: fr.apo_shodan, actual: apoShodanActual, note:'商談パイプラインデータ未取得'},
    {label:'商談→成約', target: fr.shodan_seiyaku, actual: shodanSeiyakuActual, note:'商談パイプラインデータ未取得'},
  ];
  const thead = '<thead><tr><th>段階</th><th>目標比（バレットチャート）</th><th class="num">目標転換率</th><th class="num">実績転換率</th><th class="num">乖離(pt)</th></tr></thead>';
  const tbody = '<tbody>' + rows.map(r=>{
    const gap = (r.actual!==null && r.target!==null && r.target!==undefined) ? (r.actual - r.target) : null;
    return `<tr><td class="name">${r.label}</td>` +
      `<td>${bulletChart(r.actual, r.target, {unit:'%', fmt:v=>v.toFixed(1)})}</td>` +
      `<td class="num">${r.target===undefined||r.target===null?'—':r.target+'%'}</td>` +
      `<td class="num">${r.actual===null?'—':r.actual.toFixed(1)+'%'}${r.actual===null?`<div class="reason-text">${escapeHtml(r.note)}</div>`:''}</td>` +
      `<td class="num">${gap===null?'—':(gap>=0?'+':'')+gap.toFixed(1)+'pt'}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function renderExecHeatmap(){
  const el = document.getElementById('execHeatmap');
  if(!DOW_HOUR || !DOW_HOUR.available){
    el.innerHTML = `<div class="topic-empty">アポ獲得履歴に時刻列が無いため、曜日×時間帯ヒートマップは集計できません（データ未取得）。</div>`;
    return;
  }
  el.innerHTML = heatmapGrid(DOW_HOUR.dow_labels, DOW_HOUR.hour_labels, DOW_HOUR.grid, {cell:27});
}

function renderExecGap(){
  const rows = execKpiRows().filter(r=>r.primary && r.actual!==null && r.actual!==undefined && r.target);
  const table = document.getElementById('t-exec-gap');
  const thead = '<thead><tr><th>KPI</th><th class="num">目標</th><th class="num">実績</th><th class="num">ギャップ</th><th>打ち手（AI分析サマリー欄）</th></tr></thead>';
  const tbody = '<tbody>' + rows.map(r=>{
    const gap = r.actual - r.target;
    const fmt = v => r.fmt ? r.fmt(v) : v.toLocaleString('ja-JP');
    return `<tr><td class="name">${r.label}</td><td class="num">${fmt(r.target)}${r.unit}</td><td class="num">${fmt(r.actual)}${r.unit}</td>` +
      `<td class="num ${gap<0?'delta-down':'delta-up'}">${gap>=0?'+':''}${fmt(gap)}${r.unit}</td>` +
      `<td style="color:var(--text-sub); font-size:12px;">${AI_SUMMARY && AI_SUMMARY.next_actions && AI_SUMMARY.next_actions.length ? escapeHtml(AI_SUMMARY.next_actions[0]) : '（AI分析サマリー未取得・手動記入欄）'}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function renderTargetForm(){
  const el = document.getElementById('targetForm');
  const monthlyFields = [['seiyaku','成約数(件)'],['kanko','完工数(件)'],['uriage','売上(円)'],['chinin','稼働人員数(名)'],['apo','アポ数(件)'],['shodan','商談数(件)']];
  const areaFields = Object.keys(TARGETS.area || {});
  const funnelFields = [['houmon_taimen','訪問→対面(%)'],['taimen_apo','対面→アポ(%)'],['apo_shodan','アポ→商談(%)'],['shodan_seiyaku','商談→成約(%)']];
  const inputRow = (id, label, val) => `<label style="display:flex; flex-direction:column; gap:3px; font-size:11.5px; color:var(--text-sub);">${escapeHtml(label)}
    <input type="number" data-target-id="${id}" value="${val===undefined||val===null?'':val}" style="padding:6px 8px; border:1px solid var(--border); border-radius:6px; font-family:inherit; width:120px;"></label>`;
  el.innerHTML = `
    <div style="font-size:12px; font-weight:700; margin-bottom:6px;">月間目標</div>
    <div style="display:flex; gap:14px; flex-wrap:wrap; margin-bottom:14px;">${monthlyFields.map(([k,l])=>inputRow('monthly.'+k, l, TARGETS.monthly[k])).join('')}</div>
    <div style="font-size:12px; font-weight:700; margin-bottom:6px;">エリア別目標件数</div>
    <div style="display:flex; gap:14px; flex-wrap:wrap; margin-bottom:14px;">${areaFields.map(a=>inputRow('area.'+a, a, TARGETS.area[a])).join('')}</div>
    <div style="font-size:12px; font-weight:700; margin-bottom:6px;">ファネル目標転換率</div>
    <div style="display:flex; gap:14px; flex-wrap:wrap;">${funnelFields.map(([k,l])=>inputRow('funnel_rate.'+k, l, TARGETS.funnel_rate[k])).join('')}</div>
  `;
}

function readTargetForm(){
  const t = {monthly:{}, area:{}, funnel_rate:{}};
  document.querySelectorAll('#targetForm input[data-target-id]').forEach(inp=>{
    const [group, key] = inp.dataset.targetId.split('.');
    const v = inp.value === '' ? null : Number(inp.value);
    t[group][key] = v;
  });
  return t;
}

// ---------- 企業別目標の編集フォーム（2026-08-31追加） ----------
const COMPANY_TARGET_FIELDS = [['apo','目標アポ数'], ['apo_seiyaku','目標アポ成約数'], ['clo_seiyaku','目標クロ成約数'], ['uriage','目標売上(円)'], ['chinin','目標稼働人員数']];
function renderCompanyTargetForm(companies){
  const el = document.getElementById('companyTargetForm');
  const inputCell = (company, key, val) => `<td><input type="number" data-ct-company="${escapeHtml(company)}" data-ct-key="${key}" ${COMPANY_TARGETS_LOCK.locked?'disabled':''}
    value="${val===undefined||val===null?'':val}" style="width:100px; padding:5px 6px; border:1px solid var(--border); border-radius:6px; font-family:inherit;"></td>`;
  // 2026-09-07: 稼働者アンケート(Googleフォーム)の回答から判明した「当月稼働予定者」をバイネームで
  // 参考表示する列。編集不可(入力欄ではない)・readCompanyTargetForm側で保存時に消えないよう保持する。
  const membersCell = (members) => `<td class="targetcol" style="max-width:240px; font-size:11.5px; color:var(--text-sub); white-space:normal;" title="${escapeHtml((members||[]).join('、'))}">${escapeHtml((members||[]).join('、')) || '—'}</td>`;
  // ロック中は目標が登録済みの会社だけを表示する（離脱した会社など目標対象外の会社を出さない）
  if(COMPANY_TARGETS_LOCK.locked) companies = companies.filter(c => Object.prototype.hasOwnProperty.call(COMPANY_TARGETS_DEFAULT, c));
  const rows = companies.map(company => {
    const t = COMPANY_TARGETS[company] || {};
    return `<tr><td class="name">${escapeHtml(company)}</td>${COMPANY_TARGET_FIELDS.map(([k])=>inputCell(company, k, t[k])).join('')}${membersCell(t.members)}</tr>`;
  }).join('');
  el.innerHTML = `<thead><tr><th>会社名</th>${COMPANY_TARGET_FIELDS.map(([,l])=>`<th>${l}</th>`).join('')}<th>稼働予定者（参考・フォーム回答）</th></tr></thead><tbody>${rows}</tbody>`;
  const lk = COMPANY_TARGETS_LOCK.locked;
  ['companyTargetSaveBtn','companyTargetResetBtn'].forEach(id=>{ const b=document.getElementById(id); if(b) b.style.display = lk ? 'none' : ''; });
  const ln = document.getElementById('companyTargetLockNote');
  if(ln){
    ln.style.display = lk ? '' : 'none';
    ln.textContent = lk ? `🔒 ${COMPANY_TARGETS_LOCK.month.replace('-','年')}月の目標は登録済みのため、当月中は変更できません（翌月に自動で解除されます）。変更が必要な場合はClaudeにご依頼ください。` : '';
  }
}
function readCompanyTargetForm(){
  // members等、入力フォームに存在しない既存フィールドを保存時に消さないよう、
  // 現在のCOMPANY_TARGETSをベースにして数値項目だけ上書きする。
  const t = {};
  Object.keys(COMPANY_TARGETS).forEach(company => { t[company] = Object.assign({}, COMPANY_TARGETS[company]); });
  document.querySelectorAll('#companyTargetForm input[data-ct-company]').forEach(inp=>{
    const company = inp.dataset.ctCompany, key = inp.dataset.ctKey;
    const v = inp.value === '' ? null : Number(inp.value);
    t[company] = t[company] || {};
    t[company][key] = v;
  });
  return t;
}

// ---------- 行動分析タブ（Cyzen行動履歴＝ルート自動記録+訪問等イベントのGPS集計） ----------
let ROUTE_SELECTED_DAY = null;
let ROUTE_SELECTED_PERSON = null;

function routeDates(){
  return Object.keys(ROUTE_HISTORY || {}).sort().reverse();
}

function routeEventCounts(u){
  let visitCount = 0, apoCount = 0;
  (u.events || []).forEach(e=>{
    if(e.status && e.status.indexOf('訪問') === 0) visitCount++;
    if(e.status === 'アポ獲得') apoCount++;
  });
  return {visitCount, apoCount};
}

function renderRoute(){
  const dates = routeDates();
  if(!dates.length){
    document.getElementById('routeDaySelect').innerHTML = '<option>データなし</option>';
    document.getElementById('routePersonSelect').innerHTML = '';
    document.getElementById('routePersonMeta').textContent = '';
    document.getElementById('t-route').innerHTML = '';
    ['routeDayUsers','routeDayTotal','routeDayVisits','routeDayApo'].forEach(id=>{ document.getElementById(id).textContent = '—'; });
    const svg = document.getElementById('routeMap');
    svg.innerHTML = '';
    const t = document.createElementNS('http://www.w3.org/2000/svg','text');
    t.setAttribute('x','450'); t.setAttribute('y','280'); t.setAttribute('text-anchor','middle');
    t.setAttribute('fill','#94A3B8'); t.setAttribute('font-size','14');
    t.textContent = '行動履歴データが未取得です（取得手順はSKILL.md参照）';
    svg.appendChild(t);
    return;
  }
  if(!ROUTE_SELECTED_DAY || !ROUTE_HISTORY[ROUTE_SELECTED_DAY]) ROUTE_SELECTED_DAY = dates[0];

  const daySelect = document.getElementById('routeDaySelect');
  daySelect.innerHTML = dates.map(d=>`<option value="${d}" ${d===ROUTE_SELECTED_DAY?'selected':''}>${d}</option>`).join('');
  daySelect.onchange = ()=>{ ROUTE_SELECTED_DAY = daySelect.value; ROUTE_SELECTED_PERSON = null; renderRoute(); };

  const dayData = ROUTE_HISTORY[ROUTE_SELECTED_DAY] || {};
  const names = Object.keys(dayData).sort((a,b)=>
    (dayData[a].company||'').localeCompare(dayData[b].company||'','ja') || a.localeCompare(b,'ja'));

  if(!names.length){
    document.getElementById('routePersonSelect').innerHTML = '<option>この日のデータなし</option>';
    ROUTE_SELECTED_PERSON = null;
  } else {
    if(!ROUTE_SELECTED_PERSON || !dayData[ROUTE_SELECTED_PERSON]) ROUTE_SELECTED_PERSON = names[0];
    const personSelect = document.getElementById('routePersonSelect');
    personSelect.innerHTML = names.map(n=>
      `<option value="${n}" ${n===ROUTE_SELECTED_PERSON?'selected':''}>${dayData[n].company} - ${n}</option>`).join('');
    personSelect.onchange = ()=>{ ROUTE_SELECTED_PERSON = personSelect.value; drawRouteMap(); updateRoutePersonMeta(); };
  }

  let totalRoute = 0, totalVisit = 0, totalApo = 0;
  names.forEach(n=>{
    const u = dayData[n];
    totalRoute += u.route_count || 0;
    const c = routeEventCounts(u);
    totalVisit += c.visitCount;
    totalApo += c.apoCount;
  });
  document.getElementById('routeDayUsers').textContent = yen(names.length);
  document.getElementById('routeDayTotal').textContent = yen(totalRoute);
  document.getElementById('routeDayVisits').textContent = yen(totalVisit);
  document.getElementById('routeDayApo').textContent = yen(totalApo);

  drawRouteMap();
  updateRoutePersonMeta();
  renderRouteTable(dayData, names);
}

function updateRoutePersonMeta(){
  const dayData = ROUTE_HISTORY[ROUTE_SELECTED_DAY] || {};
  const u = dayData[ROUTE_SELECTED_PERSON];
  const meta = document.getElementById('routePersonMeta');
  if(!u){ meta.textContent = ''; return; }
  const span = u.span_minutes != null ? Math.floor(u.span_minutes/60) + '時間' + (u.span_minutes%60) + '分' : '—';
  meta.textContent = '会社: ' + u.company + ' ｜ 稼働時間目安: ' + span + ' ｜ ルート打刻: ' + yen(u.route_count) + '件 ｜ 移動範囲目安: ' + (u.range_km != null ? u.range_km + 'km' : '—');
}

function drawRouteMap(){
  const svg = document.getElementById('routeMap');
  svg.innerHTML = '';
  const dayData = ROUTE_HISTORY[ROUTE_SELECTED_DAY] || {};
  const u = dayData[ROUTE_SELECTED_PERSON];
  const ns = 'http://www.w3.org/2000/svg';
  if(!u){
    const t = document.createElementNS(ns,'text');
    t.setAttribute('x','450'); t.setAttribute('y','280'); t.setAttribute('text-anchor','middle');
    t.setAttribute('fill','#94A3B8'); t.setAttribute('font-size','14');
    t.textContent = '担当者を選択してください';
    svg.appendChild(t);
    return;
  }
  const path = u.path || [];
  const events = u.events || [];
  const pts = [];
  path.forEach(p=> pts.push([p[0], p[1]]));
  events.forEach(e=>{ if(e.lat != null && e.lng != null) pts.push([e.lat, e.lng]); });
  if(!pts.length){
    const t = document.createElementNS(ns,'text');
    t.setAttribute('x','450'); t.setAttribute('y','280'); t.setAttribute('text-anchor','middle');
    t.setAttribute('fill','#94A3B8'); t.setAttribute('font-size','14');
    t.textContent = 'この担当者の当日分の位置情報がありません（出退勤打刻のみ・GPS権限オフ等の可能性）';
    svg.appendChild(t);
    return;
  }
  const lats = pts.map(p=>p[0]), lngs = pts.map(p=>p[1]);
  let minLat = Math.min(...lats), maxLat = Math.max(...lats), minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const padLat = Math.max((maxLat-minLat)*0.15, 0.004);
  const padLng = Math.max((maxLng-minLng)*0.15, 0.004);
  minLat -= padLat; maxLat += padLat; minLng -= padLng; maxLng += padLng;
  const W = 900, H = 560, M = 32;
  function project(lat, lng){
    const x = M + (lng-minLng)/(maxLng-minLng) * (W-2*M);
    const y = (H-M) - (lat-minLat)/(maxLat-minLat) * (H-2*M);
    return [x, y];
  }
  if(path.length > 1){
    const linePts = path.map(p=>project(p[0],p[1]).join(',')).join(' ');
    const poly = document.createElementNS(ns,'polyline');
    poly.setAttribute('points', linePts);
    poly.setAttribute('fill','none');
    poly.setAttribute('stroke','#93C5FD');
    poly.setAttribute('stroke-width','2');
    poly.setAttribute('stroke-linejoin','round');
    poly.setAttribute('opacity','0.85');
    svg.appendChild(poly);
    path.forEach((p,i)=>{
      const [x,y] = project(p[0], p[1]);
      const c = document.createElementNS(ns,'circle');
      c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', '2.5');
      c.setAttribute('fill', i===0 ? '#059669' : (i===path.length-1 ? '#DC2626' : '#60A5FA'));
      const title = document.createElementNS(ns,'title');
      title.textContent = p[2] + ' ルート自動記録';
      c.appendChild(title);
      svg.appendChild(c);
    });
  }
  const statusColor = (s)=>{
    if(s === 'アポ獲得') return '#059669';
    if(s && s.indexOf('訪問') === 0) return '#1A56DB';
    if(s === '出勤' || s === '勤務終了') return '#94A3B8';
    return '#D97706';
  };
  events.forEach(e=>{
    if(e.lat == null || e.lng == null) return;
    const [x,y] = project(e.lat, e.lng);
    const c = document.createElementNS(ns,'circle');
    c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', '6');
    c.setAttribute('fill', statusColor(e.status));
    c.setAttribute('stroke', '#fff'); c.setAttribute('stroke-width', '1.5');
    const title = document.createElementNS(ns,'title');
    title.textContent = e.t + ' ' + e.status + (e.spot ? (' / ' + e.spot) : '') + (e.loc ? (' / ' + e.loc) : '');
    c.appendChild(title);
    svg.appendChild(c);
  });
}

function renderRouteTable(dayData, names){
  const rows = names.map(n=>{
    const u = dayData[n];
    const c = routeEventCounts(u);
    return [u.company, n, u.route_count || 0, u.span_minutes, u.range_km, c.visitCount, c.apoCount];
  });
  renderTable('t-route', [
    {label:'会社'},
    {label:'担当者', cls:'clickable-name'},
    {label:'ルート打刻数', num:true},
    {label:'稼働時間目安', num:true, fmt:v=> v==null ? '—' : (Math.floor(v/60) + '時間' + (v%60) + '分')},
    {label:'移動範囲目安(km)', num:true, fmt:v=> v==null ? '—' : v},
    {label:'訪問イベント数', num:true},
    {label:'アポ獲得数', num:true},
  ], rows, {defaultSort:2, rowClick:(r)=>{
    ROUTE_SELECTED_PERSON = r[1];
    const sel = document.getElementById('routePersonSelect');
    if(sel) sel.value = r[1];
    drawRouteMap();
    updateRoutePersonMeta();
  }});
}

// ---------- 傾向分析タブ ----------
function renderTrend(){
  renderTrendWeekend();
  renderTrendArea();
  renderTrendTop();
  renderTrainingEffect();
  renderTenureAnalysis();
  renderApoReportTrend();
}

// ---------- ⑤ 在籍期間別の成績分析（2026-08-31追加） ----------
// 当月実績(PERIODS.month)を対象に、アポインター/クローザーそれぞれ本人の役割の指標(アポ数/クロ成約数)で
// 在籍区分(新人/中堅/ベテラン/不明)ごとに合算する。表示期間ピッカーとは連動しない独立集計。
function tenureBucketOf(name){
  const t = TENURE_BY_NAME.get(normNameJs(name));
  return t ? t.bucket : 'unknown';
}
function summarizeByTenure(rows, countIdx){
  const buckets = {new:{n:0, total:0}, mid:{n:0, total:0}, veteran:{n:0, total:0}, unknown:{n:0, total:0}};
  rows.forEach(r=>{
    const b = tenureBucketOf(r[1]);
    buckets[b].n++;
    buckets[b].total += r[countIdx] || 0;
  });
  return buckets;
}
function renderTenureAnalysis(){
  document.getElementById('tenureNewDays').textContent = TENURE.new_hire_days ?? '90';
  document.getElementById('tenureMidDays').textContent = TENURE.mid_days ?? '365';
  const wrap = document.getElementById('tenureAnalysisWrap');
  if(!TENURE.people || !Object.keys(TENURE.people).length){
    wrap.innerHTML = '<div class="note">在籍期間データが未取得です（--tenure-json未指定）。</div>';
    return;
  }
  const m = PERIODS.month;
  const apoBuckets = summarizeByTenure(m.apo_ranking, 4);      // r[4] = アポ数
  const closerBuckets = summarizeByTenure(m.closer_ranking, 3); // r[3] = クロ成約数
  const labels = [['new','🌱新人'], ['mid','中堅'], ['veteran','ベテラン'], ['unknown','不明（未取得）']];
  const row = (label, key) => {
    const a = apoBuckets[key], c = closerBuckets[key];
    const avgApo = a.n ? round1(a.total/a.n) : '—';
    const avgClo = c.n ? round1(c.total/c.n) : '—';
    return `<tr><td class="name">${label}</td>
      <td class="num">${a.n}名</td><td class="num">${a.total}件</td><td class="num">${avgApo}</td>
      <td class="num">${c.n}名</td><td class="num">${c.total}件</td><td class="num">${avgClo}</td></tr>`;
  };
  wrap.innerHTML = `<div class="card"><div class="tablewrap"><table>
    <thead><tr><th>在籍区分</th>
      <th class="num">アポインター人数</th><th class="num">アポ数合計</th><th class="num">1人あたり平均</th>
      <th class="num">クローザー人数</th><th class="num">クロ成約数合計</th><th class="num">1人あたり平均</th>
    </tr></thead>
    <tbody>${labels.map(([k,l])=>row(l,k)).join('')}</tbody>
  </table></div></div>
  <div class="note" style="margin-top:8px;">「不明（未取得）」はCyzenアカウント名がロースター/獲得報告データの表記と一致しなかった人、またはCyzenアカウント作成日が取得できなかった人です。名前の表記ゆれが原因の場合があります。</div>`;
}

// ---------- ④ 研修効果モニタリング（2026-08-04追加） ----------
// 研修実施日の前後1週間で、対象者の アポ数・スポット作成数・ルート自動記録数・出退勤打刻日数 を
// DAILY_PERIODS/ROUTE_HISTORYから日別に積み上げて比較する。研修後が「進行中」（1週間経っていない）
// 場合は取得できている日数分だけで集計し、その旨を明示する（黙って7日分と偽らない）。
function dateRangeAround(centerYMD, daysBefore, daysAfter){
  const center = dateFromYMD(centerYMD);
  const before = [];
  for(let i=daysBefore; i>=1; i--){
    const d = new Date(center.getFullYear(), center.getMonth(), center.getDate()-i);
    before.push(fmtYMD(d));
  }
  // 「後」は研修実施当日を含む（当日〜daysAfter-1日後）。「前」は実施日を含まない直近daysBefore日間。
  const after = [];
  for(let i=0; i<daysAfter; i++){
    const d = new Date(center.getFullYear(), center.getMonth(), center.getDate()+i);
    after.push(fmtYMD(d));
  }
  return {before, after};
}
// dates: 'YYYY/MM/DD'配列, normNames: normNameJs済みの氏名配列 → Map(normName -> {apo,spot,route,attendedDays})
function trainingWindowStats(dates, normNames){
  const acc = new Map(normNames.map(n=>[n, {apo:0, spot:0, route:0, attendedDays:0}]));
  dates.forEach(date=>{
    const dp = DAILY_PERIODS[date];
    if(!dp) return;
    const apoByNorm = new Map((dp.apo_ranking||[]).map(r=>[normNameJs(r[1]), r]));
    const attendedSet = new Set((dp.attendance_person_rows||[]).map(r=>normNameJs(r[0])));
    const routeDay = (ROUTE_HISTORY||{})[date.replaceAll('/','-')] || {};
    const routeByNorm = new Map(Object.keys(routeDay).map(n=>[normNameJs(n), routeDay[n]]));
    normNames.forEach(n=>{
      const rec = acc.get(n);
      const apoRow = apoByNorm.get(n);
      if(apoRow) rec.apo += apoRow[4] || 0;
      const pv = (dp.visits && dp.visits.person) ? dp.visits.person[n] : null;
      if(pv) rec.spot += (pv.new_visit_count||0) + (pv.revisit_count||0);
      const rt = routeByNorm.get(n);
      if(rt) rec.route += rt.route_count || 0;
      if(attendedSet.has(n)) rec.attendedDays++;
    });
  });
  return acc;
}
function pctDeltaTxt(before, after){
  if(!before) return after>0 ? '<span class="delta-up">新規発生</span>' : '<span class="pill flat">—</span>';
  const pct = round1((after-before)/before*100);
  const cls = pct>=0 ? 'delta-up' : 'delta-down';
  return `<span class="${cls}">${pct>=0?'+':''}${pct}%</span>`;
}
function groupTrainingSummary(names, beforeDates, afterDates){
  const normNames = names.map(normNameJs);
  const b = trainingWindowStats(beforeDates, normNames);
  const a = trainingWindowStats(afterDates, normNames);
  const sum = {n: names.length, apoB:0, apoA:0, spotB:0, spotA:0, routeB:0, routeA:0, attB:0, attA:0};
  normNames.forEach(n=>{
    const bb=b.get(n), aa=a.get(n);
    sum.apoB+=bb.apo; sum.apoA+=aa.apo; sum.spotB+=bb.spot; sum.spotA+=aa.spot;
    sum.routeB+=bb.route; sum.routeA+=aa.route; sum.attB+=bb.attendedDays; sum.attA+=aa.attendedDays;
  });
  return sum;
}
function renderOneTrainingEffect(tr){
  const allTargets = URGENT_TARGETS.targets || [];
  if(!allTargets.length){
    return `<div class="note">役員会ターゲットデータが未取得のため、研修効果の参加/欠席グループ比較は表示できません。</div>`;
  }
  const attendedNormSet = new Set((tr.participants||[]).map(normNameJs));
  const attendedTargets = allTargets.filter(t=>attendedNormSet.has(normNameJs(t.name)));
  const absentTargets = allTargets.filter(t=>!attendedNormSet.has(normNameJs(t.name)));

  const {before, after} = dateRangeAround(tr.date, 7, 7);
  const todayStr = DAILY_DATES[0] || null;
  const afterAvailable = todayStr ? after.filter(d => d <= todayStr) : [];
  const isPartial = afterAvailable.length < after.length;

  const gAttended = groupTrainingSummary(attendedTargets.map(t=>t.name), before, afterAvailable);
  const gAbsent = groupTrainingSummary(absentTargets.map(t=>t.name), before, afterAvailable);

  const groupRow = (label, g) => `<tr><td class="name">${label}（${g.n}名）</td>` +
    `<td class="num">${g.apoB}件</td><td class="num">${g.apoA}件</td><td class="num">${pctDeltaTxt(g.apoB, g.apoA)}</td>` +
    `<td class="num">${g.spotB}件</td><td class="num">${g.spotA}件</td><td class="num">${pctDeltaTxt(g.spotB, g.spotA)}</td>` +
    `<td class="num">${g.routeB}件</td><td class="num">${g.routeA}件</td><td class="num">${pctDeltaTxt(g.routeB, g.routeA)}</td>` +
    `<td class="num">${g.attB}日</td><td class="num">${g.attA}日</td></tr>`;

  const summaryTable = `<div class="tablewrap"><table>
    <thead><tr><th>グループ</th>
      <th class="num">アポ数(前)</th><th class="num">アポ数(後)</th><th class="num">増減</th>
      <th class="num">スポット作成(前)</th><th class="num">スポット作成(後)</th><th class="num">増減</th>
      <th class="num">ルート記録(前)</th><th class="num">ルート記録(後)</th><th class="num">増減</th>
      <th class="num">出勤日数(前・合計)</th><th class="num">出勤日数(後・合計)</th>
    </tr></thead>
    <tbody>${groupRow('研修参加', gAttended)}${groupRow('研修欠席', gAbsent)}</tbody>
  </table></div>`;

  const normNamesAttended = attendedTargets.map(t=>normNameJs(t.name));
  const bStats = trainingWindowStats(before, normNamesAttended);
  const aStats = trainingWindowStats(afterAvailable, normNamesAttended);
  const personRows = attendedTargets.map(t=>{
    const n = normNameJs(t.name);
    const b = bStats.get(n), a = aStats.get(n);
    return `<tr>
      <td class="name">${escapeHtml(t.name)}</td>
      <td>${escapeHtml(t.company || t.company_auto_resolved || '（不明）')}${t.company_confirmed?'':'<span class="sub" style="font-size:11px;">(自動推定)</span>'}</td>
      <td>${t.category}(#${t.rank_in_category})</td>
      <td class="num">${b.apo}件</td><td class="num">${a.apo}件</td><td class="num">${pctDeltaTxt(b.apo, a.apo)}</td>
      <td class="num">${b.spot}件</td><td class="num">${a.spot}件</td>
      <td class="num">${b.route}件</td><td class="num">${a.route}件</td>
      <td class="num">${b.attendedDays}/7日</td><td class="num">${a.attendedDays}/${afterAvailable.length}日</td>
    </tr>`;
  }).join('');
  const personTable = `<div class="tablewrap"><table>
    <thead><tr><th>氏名</th><th>会社</th><th>カテゴリ</th>
      <th class="num">アポ数(前)</th><th class="num">アポ数(後)</th><th class="num">増減</th>
      <th class="num">スポット作成(前)</th><th class="num">スポット作成(後)</th>
      <th class="num">ルート記録(前)</th><th class="num">ルート記録(後)</th>
      <th class="num">出勤日数(前)</th><th class="num">出勤日数(後)</th>
    </tr></thead>
    <tbody>${personRows}</tbody>
  </table></div>`;

  return `
    <div class="note" style="margin-bottom:10px;">
      <b>${escapeHtml(tr.label)}</b>（${tr.date}実施）— 前後1週間比較（前: ${before[0]}〜${before[before.length-1]}／
      後: ${afterAvailable.length?afterAvailable[0]+'〜'+afterAvailable[afterAvailable.length-1]:'データなし'}
      ${isPartial?`・研修後は${afterAvailable.length}/7日分のみ取得済み＝進行中）`:'）'}
      対象は役員会急落・下降ターゲット32名（研修参加${attendedTargets.length}名／欠席${absentTargets.length}名）。
      一般参加者がいた場合はこのデータに含まれません。
    </div>
    <div class="card" style="margin-bottom:12px;">${summaryTable}</div>
    <div class="table-caption">研修参加者${attendedTargets.length}名の個人別内訳</div>
    <div class="card" style="margin-bottom:16px;">${personTable}</div>
  `;
}
function renderTrainingEffect(){
  const wrap = document.getElementById('trainingEffectWrap');
  const trainings = TRAINING.trainings || [];
  if(!trainings.length){
    wrap.innerHTML = '<div class="note">研修参加者データが未取得です（--training-json未指定）。</div>';
    return;
  }
  wrap.innerHTML = trainings.map(tr => renderOneTrainingEffect(tr)).join('');
}

function renderTrendWeekend(){
  const rows = (TREND.weekend_comparison || []).map(w=>[
    w.month, w.start + '〜' + w.end + (w.partial ? '（進行中）' : ''),
    w.apo_kakutoku,
    w.seiyaku_data_available ? w.apo_seiyaku : null,
    w.seiyaku_data_available ? w.clo_seiyaku : null,
    w.seiyaku_data_available ? w.uriage : null,
    w.seiyaku_data_available ? w.rate : null,
  ]);
  renderTable('t-trend-weekend', [
    {label:'月'},
    {label:'対象期間'},
    {label:'アポ獲得', num:true},
    {label:'アポ成約', num:true, fmt:v=> v==null ? '—' : yen(v)},
    {label:'クロ成約', num:true, fmt:v=> v==null ? '—' : yen(v)},
    {label:'売上', num:true, fmt:v=> v==null ? '—' : yen(v) + '円'},
    {label:'成約率', num:true, fmt:v=> v==null ? '—' : v + '%'},
  ], rows, {defaultSort:0});
}

function renderTrendArea(){
  const g = TREND.area_time_grid;
  const meta = document.getElementById('trendAreaMeta');
  if(!g || !g.areas || !g.areas.length){
    meta.textContent = '行動履歴データがまだありません。';
    document.getElementById('t-trend-area').innerHTML = '';
    return;
  }
  meta.textContent = `集計対象: ${g.dates_covered[0]}〜${g.dates_covered[g.dates_covered.length-1]}（延べ訪問${yen(g.total_visit)}件・アポ獲得${yen(g.total_apo)}件）`;
  const cellMap = new Map();
  g.grid.forEach(c=> cellMap.set(c.area + '|' + c.hour, c));
  const table = document.getElementById('t-trend-area');
  let thead = '<thead><tr><th>エリア</th>' + g.hours.map(h=>`<th>${h}</th>`).join('') + '</tr></thead>';
  let tbody = '<tbody>' + g.areas.map(area=>{
    const cells = g.hours.map(h=>{
      const c = cellMap.get(area + '|' + h) || {visit:0, apo:0, rate:null};
      if(c.visit === 0) return '<td class="num" style="color:var(--text-xs);">—</td>';
      const rateTxt = c.rate==null ? '' : ` (${c.rate}%)`;
      const bg = c.rate==null ? '' : `background:rgba(26,86,219,${Math.min(c.rate/40,1)*0.35});`;
      return `<td class="num" style="${bg}">${c.visit}${c.apo?'（'+c.apo+'件'+rateTxt+'）':''}</td>`;
    }).join('');
    return `<tr><td>${escapeHtml(area)}</td>${cells}</tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
}

function renderTrendTop(){
  const t = TREND.top_performer_patterns;
  const wrap = document.getElementById('trendTopWrap');
  if(!t || !t.available || !t.top_stats || !t.all_stats){
    wrap.innerHTML = '<div class="note">行動履歴と獲得実績の両方が揃っている月がまだありません。</div>';
    return;
  }
  const rows = [
    ['対象人日数', t.top_stats.n_people_days, t.all_stats.n_people_days],
    ['ルート自動記録数/日', t.top_stats.avg_route_count, t.all_stats.avg_route_count],
    ['稼働時間目安（分）/日', t.top_stats.avg_span_minutes, t.all_stats.avg_span_minutes],
    ['移動範囲目安（km）/日', t.top_stats.avg_range_km, t.all_stats.avg_range_km],
    ['訪問イベント数/日', t.top_stats.avg_visit_count, t.all_stats.avg_visit_count],
    ['アポ獲得数/日', t.top_stats.avg_apo_count, t.all_stats.avg_apo_count],
    ['アポ獲得が多い時間帯', t.top_stats.common_apo_hour ?? '—', t.all_stats.common_apo_hour ?? '—'],
  ];
  const tableRows = rows.map(([label, topV, allV])=>{
    let diffTxt = '';
    if(typeof topV === 'number' && typeof allV === 'number' && allV !== 0){
      const diffPct = Math.round((topV - allV) / allV * 100);
      diffTxt = diffPct === 0 ? '±0%' : (diffPct > 0 ? `+${diffPct}%` : `${diffPct}%`);
    }
    return `<tr><td>${label}</td><td class="num">${topV}</td><td class="num">${allV}</td><td class="num">${diffTxt}</td></tr>`;
  }).join('');
  wrap.innerHTML = `
    <div class="note" style="margin-bottom:10px;">対象月: ${t.month}（行動履歴データが蓄積されている最新月）。好成績者＝この月のアポ成約 or クロ成約が多い上位${t.top_n_requested}名（${t.top_names.length}名該当）。</div>
    <div class="card"><div class="tablewrap"><table>
      <thead><tr><th>指標</th><th>好成績者平均</th><th>全体平均</th><th>差分</th></tr></thead>
      <tbody>${tableRows}</tbody>
    </table></div></div>
    <div class="note" style="margin-top:10px;">好成績者: ${t.top_names.map(escapeHtml).join('、')}</div>
  `;
}

function renderApoReportTrend(){
  const rt = TREND.apo_report_trends;
  const meta = document.getElementById('apoReportMeta');
  const wrap = document.getElementById('apoReportTrendWrap');
  if(!rt || !rt.available){
    meta.textContent = 'アポ獲得報告書の記載データがまだありません（--apo-report-json未取得）。';
    wrap.innerHTML = '';
    return;
  }
  meta.innerHTML = `Cyzenの「アポ獲得報告」フォーム記載内容（蓄積開始以降の全期間・${rt.total.toLocaleString('ja-JP')}件）から集計。獲得履歴シートには時刻情報が無いため、この報告書の「訪問時の対面時刻」を時間帯分析の一次情報源としています。`;

  const barRows = (obj, order) => {
    const total = Object.values(obj).reduce((a,b)=>a+b, 0) || 1;
    const keys = order ? order.filter(k=>k in obj).concat(Object.keys(obj).filter(k=>!order.includes(k))) : Object.keys(obj).sort((a,b)=>obj[b]-obj[a]);
    return keys.map(k=>{
      const v = obj[k] || 0;
      const pct = Math.round(v/total*1000)/10;
      return `<div style="margin-bottom:8px;">
        <div style="display:flex; justify-content:space-between; gap:8px; font-size:12px; margin-bottom:3px;">
          <span>${escapeHtml(k)}</span><span style="color:var(--text-sub); white-space:nowrap;">${v}件（${pct}%）</span>
        </div>
        <div style="background:var(--blue-pale); border-radius:4px; overflow:hidden; height:6px;">
          <div style="background:var(--blue); height:100%; width:${pct}%;"></div>
        </div>
      </div>`;
    }).join('');
  };
  const miniTable = (title, obj, order) => `
    <div style="flex:1; min-width:240px;">
      <div style="font-weight:700; font-size:12.5px; margin-bottom:8px;">${title}</div>
      ${barRows(obj, order)}
    </div>`;

  const ageBlock = rt.age ? `
    <div style="flex:1; min-width:240px;">
      <div style="font-weight:700; font-size:12.5px; margin-bottom:8px;">対面者の年齢（中央値${rt.age.median}歳・平均${rt.age.mean}歳・n=${rt.age.n}）</div>
      ${barRows(rt.age.buckets, ['20代以下','30代','40代','50代','60代','70代以上'])}
    </div>` : '';

  wrap.innerHTML = `
    <div class="card" style="margin-bottom:16px; padding:14px 18px;">
      <div style="font-weight:700; font-size:12.5px; margin-bottom:8px;">曜日×時間帯（対面時刻ベース・アポ獲得報告${rt.matched_time.toLocaleString('ja-JP')}件）</div>
      ${heatmapGrid(rt.dow_labels, rt.hour_labels, rt.grid, {cell:30})}
    </div>
    <div class="card" style="padding:14px 18px; display:flex; flex-wrap:wrap; gap:24px;">
      ${miniTable('会話相手', rt.aite, ['ご主人','奥さん','その他'])}
      ${miniTable('家族構成（簡易分類）', rt.kazoku, ['夫婦のみ','夫婦+子(多世代含む)','単身','その他/不明表記','不明・空欄'])}
      ${miniTable('オール電化かどうか', rt.all_electric, ['はい','いいえ','不明'])}
      ${miniTable('月の電気代（目安・聞き取り）', rt.denkidai)}
      ${miniTable('名乗りメーカー', rt.maker)}
      ${ageBlock}
    </div>
    <div class="note" style="margin-top:10px;">家族構成・電気代は未記入率が高め（記載件数が少ない項目は参考程度に）。年齢は10〜100歳の範囲外の入力ミスと思われる値を除外しています。</div>
  `;
}

function renderTsuji(){
  const meta = document.getElementById('tsujiMeta');
  if(TSUJI_WEEKLY.start){
    meta.innerHTML = `このタブは表示期間（日次/週次/月次）とは連動しない独立集計です。これまで毎週月曜朝に手動でお送りしていた実績CSV7点セットの内容を、日次自動更新のダッシュボードに統合したものです。集計期間は常に「直近の完了済み月曜〜日曜週」＝<b>${escapeHtml(TSUJI_WEEKLY.start)}〜${escapeHtml(TSUJI_WEEKLY.end)}</b>（今日がどの曜日でも自動で1つ前の週になります）。`;
  }
  if(TSUJI_WEEKLY.error){
    meta.innerHTML += `<br><span style="color:var(--danger, #c0392b);">⚠ 週次データの生成中にエラーが発生しました: ${escapeHtml(TSUJI_WEEKLY.error)}</span>`;
  }

  renderTable('t-tsuji-company', [
    {label:'会社名'}, {label:'アポ獲得数', num:true}, {label:'アポ成約数', num:true},
    {label:'クロ成約数', num:true}, {label:'売上(円)', num:true, fmt:v=>yen(v)},
    {label:'成約率(%)', num:true, fmt:v=>(v===''||v===null||v===undefined)?'—':v+'%'},
  ], TSUJI_WEEKLY.company || [], {defaultSort:3});

  renderTable('t-tsuji-apo', [
    {label:'順位', num:true}, {label:'氏名'}, {label:'所属会社'},
    {label:'アポ成約数', num:true}, {label:'アポ獲得数', num:true},
  ], TSUJI_WEEKLY.apo || [], {defaultSort:0, });

  renderTable('t-tsuji-closer', [
    {label:'順位', num:true}, {label:'氏名'}, {label:'所属会社'},
    {label:'クロ成約数', num:true}, {label:'売上(円)', num:true, fmt:v=>yen(v)},
  ], TSUJI_WEEKLY.closer || [], {defaultSort:0});

  renderTable('t-tsuji-hc3', [
    {label:'会社名'}, {label:'マスタ登録人数', num:true}, {label:'出勤打刻あり', num:true},
    {label:'スポット作成あり', num:true}, {label:'ルート自動記録あり', num:true},
  ], TSUJI_WEEKLY.hc3 || [], {defaultSort:1});

  renderTable('t-tsuji-hc', [
    {label:'会社名'}, {label:'マスタ登録人数', num:true}, {label:'稼働人員数(出勤打刻あり)', num:true},
    {label:'稼働率(%)', num:true, fmt:v=>(v===''||v===null||v===undefined)?'—':v+'%'},
  ], TSUJI_WEEKLY.hc || [], {defaultSort:1});

  const unworkedAll = TSUJI_WEEKLY.unworked || [];
  renderTable('t-tsuji-unworked', [
    {label:'氏名'}, {label:'所属会社'},
  ], unworkedAll.slice(0, 50), {defaultSort:1});

  renderTable('t-tsuji-crosstab', [
    {label:'稼働日数(GPS・7日間中)'}, {label:'人数', num:true}, {label:'アポ獲得者数', num:true},
    {label:'アポゼロ人数', num:true}, {label:'アポ獲得合計', num:true}, {label:'1人あたり平均', num:true},
  ], TSUJI_CROSSTAB || [], {defaultSort:1});

  const months = FUNNEL_MONTHLY.months || [];
  const pct = (a,b) => (!a) ? '—' : (b/a*100).toFixed(1)+'%';
  const funnelRows = months.map(m => [
    m.label, m.apo, m.shodan, m.seiyaku, m.kanko,
    pct(m.apo, m.shodan), pct(m.shodan, m.seiyaku), pct(m.seiyaku, m.kanko), pct(m.apo, m.kanko),
  ]);
  renderTable('t-tsuji-funnel', [
    {label:'年月'}, {label:'アポ数', num:true}, {label:'商談数', num:true}, {label:'成約数', num:true},
    {label:'完工数', num:true}, {label:'アポ→商談'}, {label:'商談→成約'}, {label:'成約→完工'}, {label:'アポ→完工(総合)'},
  ], funnelRows, {defaultSort:0});
}

function renderCamp(){
  const meta = document.getElementById('campMeta');
  const c = CAMP_ANALYSIS;
  if(!c || !c.available){
    meta.innerHTML = '合宿分析データが未取得です（--camp-roster-json未指定）。';
    document.getElementById('t-camp-groups').innerHTML = '';
    document.getElementById('t-camp-members').innerHTML = '';
    return;
  }
  const bw = c.before_window, aw = c.after_window;
  meta.innerHTML = `<b>${escapeHtml(c.title)}</b>（38名）。${escapeHtml(c.grouping_method)}<br>` +
    `合宿前後を同じ日数の窓で比較しています: <b>合宿前 ${bw.start}〜${bw.end}</b>（所定稼働${bw.scheduled_workdays}日）　vs　` +
    `<b>合宿後 ${aw.start}〜${aw.end}</b>（所定稼働${aw.scheduled_workdays}日・合宿から${c.elapsed_days_since_camp}日経過）。` +
    `<span style="color:var(--warn);">合宿からまだ${c.elapsed_days_since_camp}日しか経っていないため、個人の生産性は入金1件の有無で大きく振れます。判断は日数が積み上がってからにしてください。</span>` +
    (c.note ? `<br>${escapeHtml(c.note)}` : '');

  const GROUP_ORDER = ['ロットワイラー組', '柴犬組', 'ちわわ組'];
  const groupRows = GROUP_ORDER.filter(g=>c.groups[g]).map(g=>{
    const gr = c.groups[g];
    return [g, gr.n, gr.apo_before, gr.apo_after, gr.seiyaku_before, gr.seiyaku_after,
      gr.avg_productivity_before, gr.avg_productivity_after,
      gr.improved_rate===null ? null : `${gr.improved_count}/${gr.n_with_delta}名（${gr.improved_rate}%）`];
  });
  renderTable('t-camp-groups', [
    {label:'グループ'}, {label:'人数', num:true},
    {label:'アポ(前)', num:true}, {label:'アポ(後)', num:true},
    {label:'成約(前)', num:true}, {label:'成約(後)', num:true},
    {label:'平均生産性(前)', num:true, fmt:v=>v===null?'—':yen(v)+'円/日'},
    {label:'平均生産性(後)', num:true, fmt:v=>v===null?'—':yen(v)+'円/日'},
    {label:'改善者数', cls:'name'},
  ], groupRows, {defaultSort:0});

  const memberRows = c.members.map(m=>[
    m.name, m.company, m.group,
    m.before.apo, m.after.apo, m.before.seiyaku, m.after.seiyaku,
    m.before.uriage, m.after.uriage,
    m.productivity_before, m.productivity_after, m.productivity_delta,
  ]);
  renderTable('t-camp-members', [
    {label:'氏名', cls:'name'}, {label:'会社'}, {label:'グループ'},
    {label:'アポ(前)', num:true}, {label:'アポ(後)', num:true},
    {label:'成約(前)', num:true}, {label:'成約(後)', num:true},
    {label:'売上(前)', num:true, fmt:v=>yen(v)+'円'}, {label:'売上(後)', num:true, fmt:v=>yen(v)+'円'},
    {label:'生産性(前)', num:true, fmt:v=>v===null?'—':yen(v)+'円/日'},
    {label:'生産性(後)', num:true, fmt:v=>v===null?'—':yen(v)+'円/日'},
    {label:'変化', num:true, fmt:v=>{
      if(v===null||v===undefined) return '—';
      const cls = v>0?'delta-up':(v<0?'delta-down':'');
      return `<span class="${cls}">${v>=0?'+':''}${yen(v)}円/日</span>`;
    }},
  ], memberRows, {defaultSort:2});
}

const TERAKOYA_TREND_LABEL = {all:'全員', up:'📈伸びている', down:'📉下がっている', flat:'→横ばい'};
const TERAKOYA_TREND_CLS = {up:'delta-up', down:'delta-down', flat:''};
// ===== 新規・増員者タブ（2026-10-11追加） =====
let NS_STATE = '全員';
let NS_COHORT = '全員';
function nsPct(a,b){ return b ? Math.round(a/b*100)+'%' : '—'; }
function nsMD(iso){ return iso ? iso.slice(5).replace('-','/') : '—'; }
function nsShort(co){ return String(co||'').replace('株式会社','').replace('有限会社','').replace('合同会社','').trim(); }
function nsStatePill(s){
  const cls = {'稼働中':'delta-up','休眠':'','未稼働':'delta-down'}[s] || '';
  return `<span class="${cls}">${escapeHtml(s)}</span>`;
}
function nsPersonRow(r, label){
  const m = r.m;
  return [r.name, nsShort(r.company), label, r.created, r.state, r.first_apo||'', r.d2a===null||r.d2a===undefined?-1:r.d2a,
    r.days, r.apo, r.sei,
    `${m[2][0]}／${m[2][1]}／${m[2][2]+m[2][3]}`, `${m[3][0]}／${m[3][1]}／${m[3][2]+m[3][3]}`, r.last||''];
}
function nsPersonCols(){
  return [
    {label:'氏名', fmt:v=>escapeHtml(v)}, {label:'会社', fmt:v=>escapeHtml(v)}, {label:'増員月'},
    {label:'登録日', fmt:v=>nsMD(v)}, {label:'状態', fmt:v=>nsStatePill(v)},
    {label:'初アポ', fmt:v=>nsMD(v)}, {label:'初アポまで日数', num:true, fmt:v=>v<0?'—':v},
    {label:'稼働日(7〜10月)', num:true}, {label:'アポ計', num:true}, {label:'成約計', num:true},
    {label:'9月 稼働/アポ/成約', num:true}, {label:'10月 稼働/アポ/成約', num:true},
    {label:'最終稼働', fmt:v=>nsMD(v)}
  ];
}
function renderNewStarter(){
  const t = NEWSTARTER;
  const meta = document.getElementById('nsMeta');
  const tiles = document.getElementById('nsTiles');
  if(!t || !t.fall){
    meta.innerHTML = '新規・増員者データが未取得です（--newstarter-json未指定）。';
    tiles.innerHTML = '';
    ['t-ns-funnel','t-ns-months','t-ns-company','t-ns-people','t-ns-newcomp'].forEach(id=>{ const e=document.getElementById(id); if(e) e.innerHTML=''; });
    return;
  }
  const f = t.fall;
  meta.innerHTML = `${t.asof}時点。直近7日＝${nsMD(t.rec_start)}〜${nsMD(t.asof)}。7〜10月に増員した${f.n}名と、9・10月に加わった新規パートナーの稼働、初アポ、成約を、Cyzenの登録日から数えています。`;
  tiles.innerHTML = `
    <div class="tile"><div class="label">7〜10月の増員</div><div class="value">${f.n}<span class="unit">名</span></div><div class="sub">7月${t.f7.n}／8月${t.f8.n}／9月${t.f9.n}／10月${t.f10.n}</div></div>
    <div class="tile"><div class="label">初アポ到達</div><div class="value">${f.apo}<span class="unit">名</span></div><div class="sub">${nsPct(f.apo,f.n)}</div></div>
    <div class="tile"><div class="label">直近7日も稼働中</div><div class="value">${f.live}<span class="unit">名</span></div><div class="sub">${nsPct(f.live,f.n)}</div></div>
    <div class="tile"><div class="label">登録から初アポまで</div><div class="value">${f.med===null?'—':Math.round(f.med)}<span class="unit">日</span></div><div class="sub">中央値</div></div>
    <div class="tile"><div class="label">9・10月の新規パートナー</div><div class="value">${t.newcomp.length}<span class="unit">社</span></div></div>`;

  const NS_RANK = {'7月増員':5,'8月増員':4,'9月増員':3,'10月増員':2,'合計（7〜10月）':1};
  const frow = (lbl,x)=>[NS_RANK[lbl], x.n, x.act, x.apo, x.sei, x.live, x.med===null?-1:Math.round(x.med)];
  const fcols = [{label:'増員月',fmt:v=>Object.keys(NS_RANK).find(k=>NS_RANK[k]===v)},{label:'人数',num:true},
    {label:'稼働記録あり',num:true,fmt:(v,r)=>`${v}<small style="opacity:.65"> ${nsPct(v,r[1])}</small>`},
    {label:'初アポ到達',num:true,fmt:(v,r)=>`${v}<small style="opacity:.65"> ${nsPct(v,r[1])}</small>`},
    {label:'成約到達',num:true,fmt:(v,r)=>`${v}<small style="opacity:.65"> ${nsPct(v,r[1])}</small>`},
    {label:'稼働中',num:true,fmt:(v,r)=>`${v}<small style="opacity:.65"> ${nsPct(v,r[1])}</small>`},
    {label:'初アポまで日数(中央値)',num:true,fmt:v=>v<0?'—':v}];
  renderTable('t-ns-funnel', fcols, [frow('7月増員',t.f7),frow('8月増員',t.f8),frow('9月増員',t.f9),frow('10月増員',t.f10),frow('合計（7〜10月）',t.fall)], {defaultSort:0});

  const NS_MR = {'7月増員':4,'8月増員':3,'9月増員':2,'10月増員':1};
  const mcols=[{label:'増員月',fmt:v=>Object.keys(NS_MR).find(k=>NS_MR[k]===v)}];
  [7,8,9,10].forEach(mo=>{ mcols.push({label:`${mo}月 稼働日`,num:true},{label:'アポ',num:true},{label:'成約(アポ/クロ)'}); });
  const mrow=(lbl,x)=>{ const r=[NS_MR[lbl]]; x.months.forEach(c=>{ r.push(c[0],c[1],`${c[2]}／${c[3]}`); }); return r; };
  renderTable('t-ns-months', mcols, [mrow('7月増員',t.f7),mrow('8月増員',t.f8),mrow('9月増員',t.f9),mrow('10月増員',t.f10)], {defaultSort:0});

  const ccols=[{label:'会社',fmt:v=>escapeHtml(nsShort(v))},{label:'増員',num:true},{label:'稼働中',num:true},{label:'初アポ到達',num:true},{label:'成約到達',num:true},{label:'9月アポ',num:true},{label:'10月アポ',num:true}];
  renderTable('t-ns-company', ccols, t.companyAll.map(c=>[c.company,c.n,c.live,c.apo,c.sei,c.apo9,c.apo10]), {defaultSort:1});

  const cs = document.getElementById('nsCohortSwitch');
  const cohorts = ['全員','7月','8月','9月','10月'];
  cs.innerHTML = cohorts.map(s=>`<button class="period-btn ${NS_COHORT===s?'active':''}" data-ns-cohort="${s}">${s}</button>`).join('');
  cs.querySelectorAll('[data-ns-cohort]').forEach(b=>b.addEventListener('click',()=>{ NS_COHORT=b.dataset.nsCohort; renderNewStarter(); }));
  const sw = document.getElementById('nsStateSwitch');
  const states = ['全員','稼働中','休眠','未稼働'];
  sw.innerHTML = states.map(s=>`<button class="period-btn ${NS_STATE===s?'active':''}" data-ns-state="${s}">${s}</button>`).join('');
  sw.querySelectorAll('[data-ns-state]').forEach(b=>b.addEventListener('click',()=>{ NS_STATE=b.dataset.nsState; renderNewStarter(); }));
  const lbl = r=> String(parseInt(r.created.slice(5,7),10))+'月';
  const rowsAll = t.people.filter(r=>(NS_STATE==='全員' || r.state===NS_STATE) && (NS_COHORT==='全員' || lbl(r)===NS_COHORT)).map(r=>nsPersonRow(r,lbl(r)));
  renderTable('t-ns-people', nsPersonCols(), rowsAll, {defaultSort:8});

  const ncols=[{label:'会社',fmt:v=>escapeHtml(v)},{label:'最初の登録',fmt:v=>nsMD(v)},{label:'メンバー',num:true},{label:'稼働中',num:true},
    {label:'稼働日(9〜10月)',num:true},{label:'9月アポ',num:true},{label:'10月アポ',num:true},{label:'成約',num:true},{label:'10月KPI',fmt:v=>escapeHtml(v)}];
  const tg = co => { const d = (typeof COMPANY_TARGETS!=='undefined' && COMPANY_TARGETS) ? COMPANY_TARGETS[co] : null;
    if(!d) return '未受領'; const g=x=>(x===null||x===undefined)?'—':x; return `アポ${g(d.apo)}／成約${g(d.apo_seiyaku)}`; };
  renderTable('t-ns-newcomp', ncols, t.newcomp.map(c=>[c.company,c.first,c.members.length,c.f.live,c.f.months[2][0]+c.f.months[3][0],c.f.months[2][1],c.f.months[3][1],
    c.f.months.reduce((a,m)=>a+m[2]+m[3],0), tg(c.company)]), {defaultSort:5});
}
let TERAKOYA_VIEW = 'all'; // 'all' | 開催回ラベル（例:'第1回'）

function terakoyaDrillModal(title, sub, people, trendKey){
  document.getElementById('drillTitle').textContent = title;
  document.getElementById('drillSub').textContent = sub;
  const cols = ['氏名','会社','参加回','ベースライン(件/日)','直近(件/日)','傾向'];
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const thead = '<thead><tr>' + cols.map((c,i)=>`<th class="${i===0?'':'num'}">${escapeHtml(c)}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (people.length ? people.map(p=>
    `<tr><td class="name clickable-name" data-name="${escapeHtml(p.name)}">${escapeHtml(p.name)}</td>` +
    `<td>${escapeHtml(p.company)}</td>` +
    `<td>${(p.sessionsBadge||[]).map(s=>`<span class="pill flat">${escapeHtml(s)}</span>`).join(' ')}</td>` +
    `<td class="num">${p.before===null||p.before===undefined?'—':p.before}</td>` +
    `<td class="num">${p.after===null||p.after===undefined?'—':p.after}</td>` +
    `<td>${p.trend ? `<span class="${TERAKOYA_TREND_CLS[p.trend]}">${TERAKOYA_TREND_LABEL[p.trend]}</span>` : '<span class="note">データ不足</span>'}</td></tr>`
  ).join('') : `<tr><td colspan="${cols.length}" style="text-align:center;color:var(--text-sub);">該当者なし</td></tr>`) + '</tbody>';
  table.innerHTML = thead + tbody;
  table.querySelectorAll('.clickable-name').forEach(td=>{
    td.addEventListener('click', ()=> openTerakoyaPersonDetail(td.dataset.name));
  });
  document.getElementById('drillModal').classList.add('show');
}

function renderTerakoya(){
  const meta = document.getElementById('terakoyaMeta');
  const tilesEl = document.getElementById('terakoyaTiles');
  const t = TERAKOYA_ANALYSIS;
  const switchEl = document.getElementById('terakoyaSessionSwitch');
  if(!t || !t.members || !t.members.length){
    meta.innerHTML = '寺子屋参加者データが未取得です（--terakoya-json未指定）。';
    tilesEl.innerHTML = '';
    switchEl.innerHTML = '';
    document.getElementById('t-terakoya-overall').innerHTML = '';
    document.getElementById('t-terakoya-members').innerHTML = '';
    return;
  }

  switchEl.innerHTML = `<button class="period-btn ${TERAKOYA_VIEW==='all'?'active':''}" data-terakoya-view="all">累計</button>` +
    t.sessions.map(s=>`<button class="period-btn ${TERAKOYA_VIEW===s.label?'active':''}" data-terakoya-view="${escapeHtml(s.label)}">${escapeHtml(s.label)}(${s.date.slice(5)})</button>`).join('');
  switchEl.querySelectorAll('[data-terakoya-view]').forEach(btn=>{
    btn.addEventListener('click', ()=>{ TERAKOYA_VIEW = btn.dataset.terakoyaView; renderTerakoya(); });
  });

  if(TERAKOYA_VIEW === 'all') renderTerakoyaAll(t, meta, tilesEl);
  else renderTerakoyaSession(t, meta, tilesEl, TERAKOYA_VIEW);
}

function renderTerakoyaAll(t, meta, tilesEl){
  document.getElementById('terakoyaOverallTitle').textContent = '月別平均アポ数の推移（全参加者平均・1営業日あたり）';
  document.getElementById('terakoyaMembersTitle').textContent = '個人別 実績推移（累計）';
  document.getElementById('terakoyaMembersNote').textContent =
    '「傾向」は各自の初回参加月の前月（個人ベースライン）と直近月を比べたもの（研修回によって参加開始時期が違うため、全員一律の日付では比較できません）。列ヘッダーをクリックすると並べ替えできます。氏名クリックで日別実績を確認できます。';

  const sessionList = t.sessions.map(s=>`${escapeHtml(s.label)}(${s.date})`).join('・');
  meta.innerHTML = `隔週開催のFF寺子屋、累計${t.sessions.length}回の参加者${t.n_total}名の月次実績推移です（開催: ${sessionList}）。` +
    `講師は含みません。${t.n_no_data ? `<span style="color:var(--warn);">うち${t.n_no_data}名はロースターに実績データが見つかりません（表記ゆれ、または他事業部所属等でこのデータソースに存在しない可能性があります）。</span>` : ''}<br>` +
    (t.note ? `<span class="note">${escapeHtml(t.note)}</span><br>` : '') +
    `<span class="note">「傾向」は個人ごとの初回参加月の前月（ベースライン）と直近月（${t.months[t.months.length-1]}）の1営業日あたりアポ数を比較したものです（研修回によって参加開始時期が違うため全員一律の日付では比較できません）。</span>`;

  tilesEl.innerHTML = `
    <div class="tile clickable" data-terakoya-tile="all"><div class="label">参加者数（累計）</div><div class="value">${t.n_total}<span class="unit">名</span></div></div>
    <div class="tile clickable" data-terakoya-tile="up"><div class="label">📈 伸びている</div><div class="value">${t.improved_count}<span class="unit">名</span></div><div class="sub">ベースライン比+10%超</div></div>
    <div class="tile clickable" data-terakoya-tile="flat"><div class="label">→ 横ばい</div><div class="value">${t.flat_count}<span class="unit">名</span></div></div>
    <div class="tile clickable" data-terakoya-tile="down"><div class="label">📉 下がっている</div><div class="value">${t.declined_count}<span class="unit">名</span></div><div class="sub">ベースライン比-10%超</div></div>
  `;

  const overallRow = [t.months.map(lbl=>t.overall_avg_apo_by_month[lbl])];
  renderTable('t-terakoya-overall', t.months.map(lbl=>({label:lbl, num:true, fmt:v=>v===null?'—':`${v}件/日`})),
    overallRow, {});

  const memberCols = [
    {label:'氏名', cls:'name'},
    {label:'会社'},
    {label:'参加回', fmt:(v)=>v.map(s=>`<span class="pill flat">${escapeHtml(s)}</span>`).join(' ')},
    ...t.months.map(lbl=>({label:lbl, num:true, fmt:v=>v===null?'—':`${v}`})),
    {label:'直近月成約数(アポ+クロ)', num:true},
    {label:'傾向', fmt:v=>{
      if(!v) return '<span class="note">データ不足</span>';
      return `<span class="${TERAKOYA_TREND_CLS[v]}">${TERAKOYA_TREND_LABEL[v]}</span>`;
    }},
  ];
  const memberRows = t.members.map(m=>[
    m.name, m.company, m.sessions,
    ...t.months.map(lbl=>m.monthly[lbl].apo_avg_per_bizday),
    m.seiyaku_latest === null || m.seiyaku_latest === undefined ? null : m.seiyaku_latest,
    m.trend,
  ]);
  renderTable('t-terakoya-members', memberCols, memberRows,
    {defaultSort: memberCols.length - 1, rowClick: r=>openTerakoyaPersonDetail(r[0])});

  tilesEl.querySelectorAll('[data-terakoya-tile]').forEach(tile=>{
    tile.addEventListener('click', ()=>{
      const kind = tile.dataset.terakoyaTile;
      const people = (kind==='all' ? t.members : t.members.filter(m=>m.trend===kind)).map(m=>({
        name:m.name, company:m.company, sessionsBadge:m.sessions,
        before:m.baseline_apo_avg, after:m.latest_apo_avg, trend:m.trend,
      }));
      terakoyaDrillModal(`寺子屋参加者 ${TERAKOYA_TREND_LABEL[kind]||kind}`,
        `${people.length}名／個人ベースライン月 vs 直近月(${t.months[t.months.length-1]})の1営業日あたりアポ数比較`,
        people);
    });
  });
}

function renderTerakoyaSession(t, meta, tilesEl, label){
  const s = (t.sessions_breakdown || []).find(x=>x.label===label);
  if(!s){ meta.innerHTML = 'この回のデータがありません。'; tilesEl.innerHTML=''; return; }

  document.getElementById('terakoyaOverallTitle').textContent = `${label} 前後比較（開催前7日間 vs 開催後〜${s.after_window.in_progress ? '本日' : '次回開催前日'}）`;
  document.getElementById('terakoyaMembersTitle').textContent = `${label} 参加者・実績（${s.n_attendees}名）`;
  document.getElementById('terakoyaMembersNote').textContent =
    `1営業日あたりアポ数（所定稼働日ベース）で開催前後を比較しています。「他の参加回」はこの人が別の回にも参加していれば表示します。氏名クリックで全期間の日別実績を確認できます。`;

  const bw = s.before_window, aw = s.after_window;
  meta.innerHTML = `<b>${escapeHtml(label)}</b>（${s.date}開催）の参加者${s.n_attendees}名を対象にした前後比較です。` +
    `開催前 <b>${bw.start}〜${bw.end}</b>（所定稼働${bw.workdays}日） vs 開催後 <b>${aw.start}〜${aw.end}</b>（所定稼働${aw.workdays}日）。` +
    (aw.in_progress ? `<span style="color:var(--warn);"> 直近の回のため開催後はまだ${aw.elapsed_days}日しか経っていません。数値は参考程度に見てください。</span>` : '');

  tilesEl.innerHTML = `
    <div class="tile clickable" data-terakoya-tile="all"><div class="label">参加者数</div><div class="value">${s.n_attendees}<span class="unit">名</span></div></div>
    <div class="tile clickable" data-terakoya-tile="up"><div class="label">📈 伸びている</div><div class="value">${s.improved_count}<span class="unit">名</span></div><div class="sub">開催前比+10%超</div></div>
    <div class="tile clickable" data-terakoya-tile="flat"><div class="label">→ 横ばい</div><div class="value">${s.flat_count}<span class="unit">名</span></div></div>
    <div class="tile clickable" data-terakoya-tile="down"><div class="label">📉 下がっている</div><div class="value">${s.declined_count}<span class="unit">名</span></div><div class="sub">開催前比-10%超</div></div>
  `;

  const withAvg = s.attendees.filter(a=>a.avg_apo_before!==null && a.avg_apo_after!==null);
  const avgBefore = withAvg.length ? Math.round(withAvg.reduce((sum,a)=>sum+a.avg_apo_before,0)/withAvg.length*1000)/1000 : null;
  const avgAfter = withAvg.length ? Math.round(withAvg.reduce((sum,a)=>sum+a.avg_apo_after,0)/withAvg.length*1000)/1000 : null;
  renderTable('t-terakoya-overall',
    [{label:'開催前(平均件/日)', num:true, fmt:v=>v===null?'—':`${v}件/日`},
     {label:'開催後(平均件/日)', num:true, fmt:v=>v===null?'—':`${v}件/日`}],
    [[avgBefore, avgAfter]], {});

  const memberCols = [
    {label:'氏名', cls:'name'},
    {label:'会社'},
    {label:'他の参加回', fmt:(v)=>v.length ? v.map(x=>`<span class="pill flat">${escapeHtml(x)}</span>`).join(' ') : '<span class="note">—</span>'},
    {label:'開催前(件/日)', num:true, fmt:v=>v===null?'—':v},
    {label:'開催後(件/日)', num:true, fmt:v=>v===null?'—':v},
    {label:'開催前アポ計', num:true},
    {label:'開催後アポ計', num:true},
    {label:'傾向', fmt:v=>{
      if(!v) return '<span class="note">データ不足</span>';
      return `<span class="${TERAKOYA_TREND_CLS[v]}">${TERAKOYA_TREND_LABEL[v]}</span>`;
    }},
  ];
  const memberRows = s.attendees.map(a=>[
    a.name, a.company, a.other_sessions,
    a.avg_apo_before, a.avg_apo_after, a.before.apo, a.after.apo, a.trend,
  ]);
  renderTable('t-terakoya-members', memberCols, memberRows,
    {defaultSort: memberCols.length - 1, rowClick: r=>openTerakoyaPersonDetail(r[0])});

  tilesEl.querySelectorAll('[data-terakoya-tile]').forEach(tile=>{
    tile.addEventListener('click', ()=>{
      const kind = tile.dataset.terakoyaTile;
      const people = (kind==='all' ? s.attendees : s.attendees.filter(a=>a.trend===kind)).map(a=>({
        name:a.name, company:a.company, sessionsBadge:[label, ...a.other_sessions],
        before:a.avg_apo_before, after:a.avg_apo_after, trend:a.trend,
      }));
      terakoyaDrillModal(`${label} ${TERAKOYA_TREND_LABEL[kind]||kind}`,
        `${people.length}名／開催前(${bw.start}〜${bw.end}) vs 開催後(${aw.start}〜${aw.end})の1営業日あたりアポ数比較`,
        people);
    });
  });
}

function openTerakoyaPersonDetail(name){
  const m = TERAKOYA_ANALYSIS.members.find(x=>x.name===name);
  if(!m) return;
  document.getElementById('drillTitle').textContent = m.name;
  const totalApo = m.daily.reduce((s,r)=>s+r[1], 0);
  const totalApoSeiyaku = m.daily.reduce((s,r)=>s+r[2], 0);
  const totalCloSeiyaku = m.daily.reduce((s,r)=>s+r[3], 0);
  const first = m.daily[0][0], last = m.daily[m.daily.length-1][0];
  document.getElementById('drillSub').innerHTML =
    escapeHtml(`${m.company}／参加回: ${m.sessions.join('・')}／${first}〜${last} 日別実績（累計: アポ${totalApo}件・アポ成約${totalApoSeiyaku}件・クロ成約${totalCloSeiyaku}件）`);
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const cols = ['日付','アポ数','アポ成約','クロ成約','売上'];
  const thead = '<thead><tr>' + cols.map(c=>`<th class="${c==='日付'?'':'num'}">${c}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + m.daily.map(r=>
    `<tr><td>${r[0]}</td><td class="num">${r[1]}</td><td class="num">${r[2]}</td><td class="num">${r[3]}</td><td class="num">${yen(r[4])}</td></tr>`
  ).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
  document.getElementById('drillModal').classList.add('show');
}

let DECLINE_ROLE_FILTER = 'all'; // 'all' | 'apo' | 'clo'

function renderDecline(){
  const meta = document.getElementById('declineMeta');
  const roleFilterWrap = document.getElementById('declineRoleFilter');
  const tiles = document.getElementById('declineTiles');
  const chartWrap = document.getElementById('declineChart');
  if(!DECLINING || !DECLINING.rows){
    meta.textContent = '出退勤/GPSデータが未取得のため、下落メンバー検知は実行されていません。';
    roleFilterWrap.innerHTML = ''; tiles.innerHTML = ''; chartWrap.innerHTML = '';
    renderTable('t-decline', [{label:'氏名'}], [], {});
    return;
  }
  const allRows = DECLINING.rows;
  meta.textContent = `基準期間: ${DECLINING.baseline_start}〜${DECLINING.baseline_end}（週平均に正規化） / 比較期間: ${DECLINING.recent_start}〜${DECLINING.recent_end}（直近週）。基準期間の週平均が1件以上あった人のうち、直近週がその50%以下のまま戻っていない人を検知しています。アポインターはアポ獲得数、クローザーはクロ成約数、それぞれ本人の役割に応じた指標だけで判定しています（どちらも兼務の人は両方独立に判定）。日次のダッシュボード更新のたびに自動で再計算されます。`;

  const roleFilterDefs = [
    {key:'all', label:'すべて', filter: r=>true},
    {key:'apo', label:'アポインター視点（アポ獲得数で判定）', filter: r=> r['アポ低下フラグ']},
    {key:'clo', label:'クローザー視点（クロ成約数で判定）', filter: r=> r['クロ成約低下フラグ']},
  ];
  roleFilterWrap.innerHTML = roleFilterDefs.map(d=>
    `<span class="breakdown-item clickable-chip${DECLINE_ROLE_FILTER===d.key?' active':''}" data-role="${d.key}">${escapeHtml(d.label)}</span>`
  ).join('');
  roleFilterWrap.querySelectorAll('.clickable-chip').forEach(chip=>{
    chip.addEventListener('click', ()=>{
      DECLINE_ROLE_FILTER = chip.dataset.role;
      renderDecline();
    });
  });

  const activeDef = roleFilterDefs.find(d=>d.key===DECLINE_ROLE_FILTER);
  const rows = allRows.filter(activeDef.filter);

  const active = rows.filter(r=> r['直近週稼働(出退勤/GPS)']==='○');
  const inactive = rows.filter(r=> r['直近週稼働(出退勤/GPS)']==='×');
  const apoDecline = allRows.filter(r=> r['アポ低下フラグ']).length;
  const cloDecline = allRows.filter(r=> r['クロ成約低下フラグ']).length;

  tiles.innerHTML = `
    <div class="tile clickable" data-decline-tile="filtered"><div class="label">${DECLINE_ROLE_FILTER==='all'?'下落メンバー該当数':activeDef.label}</div><div class="value">${rows.length}<span class="unit">名</span></div><div class="sub">基準期間比50%以下のまま未回復</div></div>
    <div class="tile clickable" data-decline-tile="active" style="background:var(--warn-bg);"><div class="label">寺子屋対象（直近週も稼働中）</div><div class="value" style="color:var(--warn);">${active.length}<span class="unit">名</span></div><div class="sub">稼働中だが数値が戻っていない人（現在の絞り込み内）</div></div>
    <div class="tile clickable" data-decline-tile="inactive"><div class="label">要本人確認（Cyzen上活動停止）</div><div class="value">${inactive.length}<span class="unit">名</span></div><div class="sub">寺子屋より先に稼働実態の確認が必要（現在の絞り込み内）</div></div>
    <div class="tile clickable" data-decline-tile="apoAll"><div class="label">アポ低下（全体）</div><div class="value">${apoDecline}<span class="unit">名</span></div><div class="sub">役割がアポインター/どちらもで、アポ獲得数が基準の50%以下</div></div>
    <div class="tile clickable" data-decline-tile="cloAll"><div class="label">クロ成約低下（全体）</div><div class="value">${cloDecline}<span class="unit">名</span></div><div class="sub">役割がクローザー/どちらもで、クロ成約数が基準の50%以下</div></div>
  `;
  const declineTileDefs = {
    filtered: {title: DECLINE_ROLE_FILTER==='all'?'下落メンバー該当数':activeDef.label, rows: rows},
    active: {title: '寺子屋対象（直近週も稼働中）', rows: active},
    inactive: {title: '要本人確認（Cyzen上活動停止）', rows: inactive},
    apoAll: {title: 'アポ低下（全体）', rows: allRows.filter(r=> r['アポ低下フラグ'])},
    cloAll: {title: 'クロ成約低下（全体）', rows: allRows.filter(r=> r['クロ成約低下フラグ'])},
  };
  tiles.querySelectorAll('[data-decline-tile]').forEach(tile=>{
    tile.style.cursor = 'pointer';
    tile.addEventListener('click', ()=>{
      const def = declineTileDefs[tile.dataset.declineTile];
      openDeclinePeopleDrilldown(def.title, def.rows);
    });
  });

  const byCompany = new Map();
  rows.forEach(r=>{
    const co = r['所属会社'] || '（不明）';
    byCompany.set(co, (byCompany.get(co)||0) + 1);
  });
  const companyRows = [...byCompany.entries()].sort((a,b)=> b[1]-a[1]);
  const maxCount = Math.max(...companyRows.map(r=>r[1]), 1);
  chartWrap.innerHTML = companyRows.length ? (`<div class="card" style="padding:14px 18px;">` + companyRows.map(([co, n])=>{
    const pct = Math.round(n / maxCount * 100);
    return `<div class="decline-bar-row" data-company="${escapeHtml(co)}" style="display:flex; align-items:center; gap:10px; margin:6px 0; font-size:12px; cursor:pointer;">
      <div style="width:180px; flex-shrink:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(co)}</div>
      <div style="flex:1; background:var(--slate); border-radius:4px; height:16px; position:relative;">
        <div style="width:${pct}%; background:var(--blue); height:100%; border-radius:4px;"></div>
      </div>
      <div style="width:28px; text-align:right; flex-shrink:0;">${n}</div>
    </div>`;
  }).join('') + `</div>`) : '<div class="note">該当者なし</div>';
  chartWrap.querySelectorAll('.decline-bar-row').forEach(row=>{
    row.addEventListener('mouseenter', ()=> row.style.opacity = '0.75');
    row.addEventListener('mouseleave', ()=> row.style.opacity = '1');
    row.addEventListener('click', ()=> openDeclineCompanyDrilldown(row.dataset.company, rows));
  });

  const tableRows = rows.map(r=>[
    r['氏名'], r['所属会社'], r['役割区分'], r['評価軸'], r['要因分類'],
    r['基準週平均アポ獲得数'], r['直近週アポ獲得数'],
    r['基準週平均成約数(クロ側)'], r['直近週成約数(クロ側)'],
    r['基準週平均成約数(アポ側・参考)'], r['直近週成約数(アポ側・参考)'],
    r['直近週稼働(出退勤/GPS)'],
  ]);
  renderTable('t-decline', [
    {label:'氏名'}, {label:'所属会社'}, {label:'役割区分'}, {label:'評価軸'}, {label:'要因分類'},
    {label:'基準週平均アポ', num:true}, {label:'直近週アポ', num:true},
    {label:'基準週平均クロ成約', num:true}, {label:'直近週クロ成約', num:true},
    {label:'基準週平均成約(アポ側・参考)', num:true}, {label:'直近週成約(アポ側・参考)', num:true},
    {label:'直近週稼働', cls:'', fmt:v=> v==='○' ? '<span style="color:var(--success);">○</span>' : '<span style="color:var(--text-xs);">×</span>'},
  ], tableRows, {defaultSort:5});
}

// ---------- 下落メンバー：会社別バークリック→対象者内訳（既存drillModalを流用） ----------
function _fillDeclineDrillTable(people, includeCompanyCol){
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const cols = ['名前'];
  if(includeCompanyCol) cols.push('所属会社');
  cols.push('役割区分','評価軸','要因分類','基準週平均アポ','直近週アポ','基準週平均クロ成約','直近週クロ成約','基準週平均成約(アポ側・参考)','直近週成約(アポ側・参考)','直近週稼働');
  const numCols = new Set(['基準週平均アポ','直近週アポ','基準週平均クロ成約','直近週クロ成約','基準週平均成約(アポ側・参考)','直近週成約(アポ側・参考)']);
  const thead = '<thead><tr>' + cols.map(c=>`<th class="${numCols.has(c)?'num':''}">${c}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (people.length ? people.map(p=>{
    const active = p['直近週稼働(出退勤/GPS)'] === '○';
    let row = `<tr><td class="name clickable-name" data-name="${escapeHtml(p['氏名'])}" data-company="${escapeHtml(p['所属会社'] || '')}">${escapeHtml(p['氏名'])}</td>`;
    if(includeCompanyCol) row += `<td>${escapeHtml(p['所属会社']||'')}</td>`;
    row += `<td>${escapeHtml(p['役割区分']||'')}</td><td>${escapeHtml(p['評価軸']||'')}</td><td>${escapeHtml(p['要因分類']||'')}</td>` +
      `<td class="num">${p['基準週平均アポ獲得数']}</td><td class="num">${p['直近週アポ獲得数']}</td>` +
      `<td class="num">${p['基準週平均成約数(クロ側)']}</td><td class="num">${p['直近週成約数(クロ側)']}</td>` +
      `<td class="num">${p['基準週平均成約数(アポ側・参考)']}</td><td class="num">${p['直近週成約数(アポ側・参考)']}</td>` +
      `<td>${active ? '<span style="color:var(--success);">○</span>' : '<span style="color:var(--text-xs);">×</span>'}</td></tr>`;
    return row;
  }).join('') : `<tr><td colspan="${cols.length}" style="text-align:center;color:var(--text-sub);">対象者なし</td></tr>`) + '</tbody>';
  table.innerHTML = thead + tbody;
  table.querySelectorAll('.clickable-name').forEach(td=>{
    td.addEventListener('click', ()=> openPersonDetail(td.dataset.name, td.dataset.company));
  });
  document.getElementById('drillModal').classList.add('show');
}

function openDeclineCompanyDrilldown(company, rows){
  const people = rows.filter(r=> (r['所属会社']||'（不明）') === company);
  document.getElementById('drillTitle').textContent = company;
  document.getElementById('drillSub').textContent =
    `下落メンバー ${people.length}名／基準期間: ${DECLINING.baseline_start}〜${DECLINING.baseline_end}（週平均） vs 直近週: ${DECLINING.recent_start}〜${DECLINING.recent_end}`;
  _fillDeclineDrillTable(people, false);
}

function openDeclinePeopleDrilldown(title, people){
  document.getElementById('drillTitle').textContent = title;
  document.getElementById('drillSub').textContent =
    `${people.length}名／基準期間: ${DECLINING.baseline_start}〜${DECLINING.baseline_end}（週平均） vs 直近週: ${DECLINING.recent_start}〜${DECLINING.recent_end}`;
  _fillDeclineDrillTable(people, true);
}

function renderExecTab(){
  renderExecSummary();
  renderExecHeadcountRate();
  renderExecWeekly();
  renderKawakamiWeeklyCard();
  renderExecForecast();
  renderExecTrendChart();
  renderExecFunnelWeekly();
  renderExecArea();
  renderExecFunnelCompare();
  renderExecHeatmap();
  renderExecGap();
}

renderTargetForm();
document.getElementById('targetSaveBtn').addEventListener('click', ()=>{
  TARGETS = readTargetForm();
  saveTargets(TARGETS);
  renderExecTab();
  const msg = document.getElementById('targetSavedMsg');
  msg.style.display = 'inline';
  setTimeout(()=>{ msg.style.display = 'none'; }, 2500);
});
document.getElementById('targetResetBtn').addEventListener('click', ()=>{
  localStorage.removeItem(TARGETS_STORAGE_KEY);
  TARGETS = loadTargets();
  renderTargetForm();
  renderExecTab();
});

document.getElementById('companyTargetSaveBtn').addEventListener('click', ()=>{
  if(COMPANY_TARGETS_LOCK.locked) return;
  COMPANY_TARGETS = readCompanyTargetForm();
  saveCompanyTargets(COMPANY_TARGETS);
  renderAllTables();
  const msg = document.getElementById('companyTargetSavedMsg');
  msg.style.display = 'inline';
  setTimeout(()=>{ msg.style.display = 'none'; }, 2500);
});
document.getElementById('companyTargetResetBtn').addEventListener('click', ()=>{
  localStorage.removeItem(COMPANY_TARGETS_STORAGE_KEY);
  COMPANY_TARGETS = loadCompanyTargets();
  renderAllTables();
});
document.getElementById('companyTargetExportBtn').addEventListener('click', async ()=>{
  const btn = document.getElementById('companyTargetExportBtn');
  COMPANY_TARGETS = readCompanyTargetForm();
  await saveWithFallback(btn, 'company_targets.json', JSON.stringify(COMPANY_TARGETS, null, 1));
});

function renderOutreach(){
  if(!OUTREACH){
    // 2026-09-01: 以前はp-outreachパネル全体を上書きしていたが、それだと同パネル内の
    // 法人開拓・折衝ログセクション(renderHoujinCrm)まで消えてしまうため、
    // Notion候補者リスト部分(outreachCandidatesSection)だけに書き換え範囲を限定した。
    document.getElementById('outreachCandidatesSection').innerHTML = '<div class="note">開拓先パートナーのデータが未取得です。</div>';
    return;
  }
  const s = OUTREACH.summary;
  document.getElementById('outTotal').textContent = yen(s.total);
  document.getElementById('outActive').textContent = yen(s.active_target_count);
  document.getElementById('outUncontacted').textContent = yen(s.uncontacted_active_count);
  document.getElementById('outDm7d').textContent = yen(s.dm_sent_last_7d);
  document.getElementById('outResp7d').textContent = yen(s.response_updated_last_7d);
  document.getElementById('outUpdated').textContent = s.updated;

  const respRows = Object.entries(s.by_response).sort((a,b)=>b[1]-a[1]);
  const chipsHtml = respRows.map(([k,v])=>
    `<span class="breakdown-item clickable-chip" data-status="${escapeHtml(k)}">${escapeHtml(k)}: <b>${v}</b></span>`
  ).join('') + `<span class="breakdown-item clickable-chip" data-status="">すべて解除（優先順位付けリストに戻す）</span>`;
  document.getElementById('outResponseBreakdown').innerHTML = chipsHtml;
  document.querySelectorAll('#outResponseBreakdown .clickable-chip').forEach(chip=>{
    chip.addEventListener('click', ()=>{
      OUTREACH_FILTER = chip.dataset.status || null;
      document.querySelectorAll('#outResponseBreakdown .clickable-chip').forEach(c=>c.classList.remove('active'));
      chip.classList.add('active');
      renderOutreachTable();
    });
  });

  renderOutreachTable();
}

function escapeHtmlBr(s){ return escapeHtml(s).split(String.fromCharCode(10)).join('<br>'); }

function openOutreachDetail(c){
  document.getElementById('drillTitle').textContent = c.company;
  document.getElementById('drillSub').textContent = c.url ? '' : '';
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const rows = [
    ['優先度', c.priority], ['反応', c.response], ['積極アプローチ対象', c.active_target ? 'YES' : 'NO'],
    ['送付パターン', c.send_pattern], ['エリア', c.area], ['事業内容', c.business],
    ['フォロワー', c.followers], ['フォローバック有無', c.followback], ['発見経路', c.discovery],
    ['該当キーワード', c.keyword], ['リスト追加日', c.added || '—'],
    ['DM送付日時', c.dm_sent_at || '—'], ['反応更新日', c.response_updated_at || '—'],
    ['返信内容', c.reply_summary ? escapeHtmlBr(c.reply_summary) : '—'],
    ['備考', c.note ? escapeHtmlBr(c.note) : '—'],
  ];
  let bodyRows = rows.map(([k,v])=>{
    const val = (k==='返信内容'||k==='備考') ? v : escapeHtml(v);
    return `<tr><td class="name">${escapeHtml(k)}</td><td>${val}</td></tr>`;
  }).join('');
  if(c.sns){
    bodyRows += `<tr><td class="name">SNS(Instagram等)</td><td><a href="${c.sns.replace(/"/g,'&quot;')}" target="_blank" rel="noopener">${escapeHtml(c.sns)} →</a></td></tr>`;
  }
  if(c.url){
    bodyRows += `<tr><td class="name">Notion</td><td><a href="${c.url.replace(/"/g,'&quot;')}" target="_blank" rel="noopener">Notionで開く →</a></td></tr>`;
  }
  table.innerHTML = '<thead><tr><th>項目</th><th>内容</th></tr></thead><tbody>' + bodyRows + '</tbody>';
  document.getElementById('drillModal').classList.add('show');
}
function houjinDate(s){ return s ? s.replace(/-/g, '/') : '—'; }

function houjinStatusPill(c){
  if(c.resolved) return `<span class="pill attendance-ok">対応済</span>`;
  if(c.is_overdue) return `<span class="pill low">期限超過</span>`;
  if(c.is_due_soon) return `<span class="pill mid">まもなく期限</span>`;
  return `<span class="pill flat">${escapeHtml(c.deal_status || '—')}</span>`;
}

// 2026-09-01追加: 折衝ログの「対応済」チェックをダッシュボード上から直接更新する。
// スプレッドシートに紐づくApps ScriptをWebアプリとして公開し、そのURLを
// --houjin-writeback-urlでbuild_dashboard.pyに渡す(未設定ならチェック操作は無効)。
// Apps Script Webアプリはブラウザからの通常のCORS fetchに正しく応答しないことがある
// 既知の癖があるため、mode:'no-cors'で応答を読まない「投げっぱなし」方式にしている
// (実際の書き込みはApps Script側のdoPost内で完結し、応答を待つ必要が無いため)。
// そのため成功/失敗をJS側では判定できない点に注意(次回のデータ更新で正しい状態に揃う)。
function markHoujinResolved(entry, resolved, checkboxEl){
  if(!HOUJIN_WRITEBACK_URL){
    alert('「対応済」の書き込み機能がまだ設定されていません（管理者にご連絡ください）。');
    checkboxEl.checked = !resolved;
    return;
  }
  entry.resolved = resolved;
  checkboxEl.disabled = true;
  fetch(HOUJIN_WRITEBACK_URL, {
    method: 'POST',
    mode: 'no-cors',
    headers: {'Content-Type': 'text/plain;charset=utf-8'},
    body: JSON.stringify({row_number: entry.row_number, resolved: resolved}),
  }).catch(err => {
    console.error('対応済みの更新リクエストに失敗しました', err);
  }).finally(() => {
    checkboxEl.disabled = false;
  });
}

function renderHoujinCrm(){
  const wrap = document.getElementById('t-houjin-crm');
  if(!wrap) return;
  if(!HOUJIN_CRM){
    document.getElementById('houjinTotal').textContent = '—';
    document.getElementById('houjinOverdue').textContent = '—';
    document.getElementById('houjinDueSoon').textContent = '—';
    document.getElementById('houjinNoAction').textContent = '—';
    wrap.innerHTML = '<tbody><tr><td style="text-align:center;color:var(--text-sub);">法人開拓・折衝ログのデータが未取得です。</td></tr></tbody>';
    document.getElementById('houjinUpdated').textContent = '—';
    return;
  }
  const s = HOUJIN_CRM.summary;
  document.getElementById('houjinTotal').textContent = s.total_companies;
  document.getElementById('houjinOverdue').textContent = s.overdue_count;
  document.getElementById('houjinDueSoon').textContent = s.due_soon_count;
  document.getElementById('houjinNoAction').textContent = s.no_next_action_count;
  document.getElementById('houjinUpdated').textContent = HOUJIN_CRM.updated;

  const rows = HOUJIN_CRM.companies;
  const cols = ['状態', '法人名', '最新接触日', '折衝カテゴリ', '案件ステータス', '次回アクション', '期限', '先方担当者', '対応済'];
  const thead = '<thead><tr>' + cols.map(c => `<th>${escapeHtml(c)}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (rows.length ? rows.map((c, i) => {
    const rowCls = c.is_overdue ? 'houjin-overdue' : (c.is_due_soon ? 'houjin-due-soon' : '');
    return `<tr class="${rowCls}">` +
      `<td>${houjinStatusPill(c)}</td>` +
      `<td class="name clickable-name" data-idx="${i}">${escapeHtml(c.company)}</td>` +
      `<td>${houjinDate(c.latest_contact_date)}</td>` +
      `<td>${escapeHtml(c.category || '—')}</td>` +
      `<td>${escapeHtml(c.deal_status || '—')}</td>` +
      `<td>${escapeHtml(c.next_action || '—')}</td>` +
      `<td>${houjinDate(c.due_date)}</td>` +
      `<td>${escapeHtml(c.contact_person || '—')}</td>` +
      `<td style="text-align:center;"><input type="checkbox" class="houjin-resolve-cb" data-idx="${i}" ${c.resolved?'checked':''}></td></tr>`;
  }).join('') : `<tr><td colspan="${cols.length}" style="text-align:center;color:var(--text-sub);">接触中の法人はありません</td></tr>`) + '</tbody>';
  wrap.innerHTML = thead + tbody;
  wrap.querySelectorAll('.clickable-name').forEach(td => {
    td.addEventListener('click', () => openHoujinCrmDetail(rows[parseInt(td.dataset.idx)]));
  });
  wrap.querySelectorAll('.houjin-resolve-cb').forEach(cb => {
    cb.addEventListener('click', e => e.stopPropagation());
    cb.addEventListener('change', () => {
      const c = rows[parseInt(cb.dataset.idx)];
      markHoujinResolved(c, cb.checked, cb);
      const tr = cb.closest('tr');
      tr.classList.toggle('houjin-overdue', !cb.checked && c.is_overdue);
      tr.classList.toggle('houjin-due-soon', !cb.checked && !c.is_overdue && c.is_due_soon);
      tr.querySelector('td').innerHTML = houjinStatusPill({...c, resolved: cb.checked});
    });
  });
}

function openHoujinCrmDetail(c){
  document.getElementById('drillTitle').textContent = c.company;
  document.getElementById('drillSub').textContent = `折衝${c.contact_count}件・接触日の新しい順`;
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const cols = ['接触日', '折衝カテゴリ', '連絡種別', '案件ステータス', '内容（要点）', '次回アクション', '期限', '先方担当者', '関連リンク', '入力者', '対応済'];
  const thead = '<thead><tr>' + cols.map(c2 => `<th>${escapeHtml(c2)}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + c.history.map((h, i) =>
    `<tr><td>${houjinDate(h.contact_date)}</td><td>${escapeHtml(h.category || '—')}</td>` +
    `<td>${escapeHtml(h.contact_kind || '—')}</td><td>${escapeHtml(h.deal_status || '—')}</td>` +
    `<td>${escapeHtml(h.content || '—')}</td><td>${escapeHtml(h.next_action || '—')}</td>` +
    `<td>${houjinDate(h.due_date)}</td><td>${escapeHtml(h.contact_person || '—')}</td>` +
    `<td>${h.link ? `<a href="${h.link.replace(/"/g,'&quot;')}" target="_blank" rel="noopener">開く →</a>` : '—'}</td>` +
    `<td>${escapeHtml(h.email || '—')}</td>` +
    `<td style="text-align:center;"><input type="checkbox" class="houjin-resolve-cb-detail" data-idx="${i}" ${h.resolved?'checked':''}></td></tr>`
  ).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
  table.querySelectorAll('.houjin-resolve-cb-detail').forEach(cb => {
    cb.addEventListener('change', () => {
      const h = c.history[parseInt(cb.dataset.idx)];
      markHoujinResolved(h, cb.checked, cb);
      if(h.row_number === c.row_number) c.resolved = cb.checked;
    });
  });
  document.getElementById('drillModal').classList.add('show');
}

const ORIGINAL_TITLE = document.title;

function updateTitleForActiveTab(){
  const active = document.querySelector('.tab.active');
  const label = active ? TAB_LABELS[active.dataset.panel] : '';
  const d = currentData();
  const period = (d.start + '_' + d.end).replaceAll('/', '-');
  document.title = `パートナー_${label}_${period}`;
}

function switchPeriod(period){
  CURRENT_PERIOD = period;
  document.querySelectorAll('.period-btn').forEach(b=> b.classList.toggle('active', b.dataset.period===period));
  document.getElementById('dayPicker').style.display = (period === 'day') ? 'inline-block' : 'none';
  document.getElementById('weekPicker').style.display = (period === 'week') ? 'inline-block' : 'none';
  document.getElementById('monthPicker').style.display = (period === 'month') ? 'inline-block' : 'none';
  document.getElementById('customRangeBar').style.display = (period === 'custom') ? 'inline-flex' : 'none';
  document.getElementById('customRangeNote').style.display = (period === 'custom') ? 'block' : 'none';
  renderPeriodMeta();
  renderTiles();
  renderAlertBanner();
  renderAllTables();
  renderTopics();
  updateTitleForActiveTab();
}

document.querySelectorAll('.period-btn').forEach(btn=>{
  btn.addEventListener('click', ()=> switchPeriod(btn.dataset.period));
});

(function initDayPicker(){
  const picker = document.getElementById('dayPicker');
  picker.innerHTML = DAILY_DATES.map(d=> `<option value="${d}">${d}</option>`).join('');
  picker.value = CURRENT_DAY_DATE;
  picker.addEventListener('change', ()=>{
    CURRENT_DAY_DATE = picker.value;
    renderPeriodMeta();
    renderTiles();
    renderAlertBanner();
    renderAllTables();
    renderTopics();
    updateTitleForActiveTab();
  });
})();

(function initWeekPicker(){
  const picker = document.getElementById('weekPicker');
  picker.innerHTML = [...WEEKLY_PERIOD_LIST].reverse().map(w=> `<option value="${w.key}">${w.label}</option>`).join('');
  picker.value = CURRENT_WEEK_KEY;
  picker.addEventListener('change', ()=>{
    CURRENT_WEEK_KEY = picker.value;
    renderPeriodMeta();
    renderTiles();
    renderAlertBanner();
    renderAllTables();
    renderTopics();
    updateTitleForActiveTab();
  });
})();

(function initMonthPicker(){
  const picker = document.getElementById('monthPicker');
  picker.innerHTML = [...MONTHLY_PERIOD_LIST].reverse().map(m=> `<option value="${m.key}">${m.label}</option>`).join('');
  picker.value = CURRENT_MONTH_KEY;
  picker.addEventListener('change', ()=>{
    CURRENT_MONTH_KEY = picker.value;
    renderPeriodMeta();
    renderTiles();
    renderAlertBanner();
    renderAllTables();
    renderTopics();
    updateTitleForActiveTab();
  });
})();

(function initCustomRange(){
  const dates = Object.keys(DAILY_PERIODS).sort();
  if(!dates.length) return;
  const minD = dates[0].replaceAll('/', '-'), maxD = dates[dates.length-1].replaceAll('/', '-');
  const sEl = document.getElementById('customStart'), eEl = document.getElementById('customEnd');
  sEl.min = minD; sEl.max = maxD; eEl.min = minD; eEl.max = maxD;
  sEl.value = minD; eEl.value = maxD;
  document.getElementById('customApplyBtn').addEventListener('click', ()=>{
    if(!sEl.value || !eEl.value || sEl.value > eEl.value){
      alert('開始日は終了日以前の日付にしてください。');
      return;
    }
    CUSTOM_DATA = buildCustomRangeData(sEl.value, eEl.value);
    renderPeriodMeta();
    renderTiles();
    renderAlertBanner();
    renderAllTables();
    renderTopics();
    updateTitleForActiveTab();
  });
})();

(function initExecCustomRange(){
  const dates = Object.keys(DAILY_PERIODS).sort();
  if(!dates.length) return;
  const minD = dates[0].replaceAll('/', '-'), maxD = dates[dates.length-1].replaceAll('/', '-');
  const sEl = document.getElementById('execCustomStart'), eEl = document.getElementById('execCustomEnd');
  const label = document.getElementById('execCustomRangeLabel');
  sEl.min = minD; sEl.max = maxD; eEl.min = minD; eEl.max = maxD;
  sEl.value = PERIODS.month.start.replaceAll('/', '-');
  eEl.value = PERIODS.month.end.replaceAll('/', '-');
  const updateLabel = () => {
    label.textContent = EXEC_CUSTOM_RANGE ? '' : `既定: 今月（${PERIODS.month.start}〜${PERIODS.month.end}）`;
  };
  updateLabel();
  document.getElementById('execCustomApplyBtn').addEventListener('click', ()=>{
    if(!sEl.value || !eEl.value || sEl.value > eEl.value){
      alert('開始日は終了日以前の日付にしてください。');
      return;
    }
    EXEC_CUSTOM_RANGE = {start: sEl.value, end: eEl.value};
    updateLabel();
    renderExecTab();
  });
  document.getElementById('execCustomResetBtn').addEventListener('click', ()=>{
    EXEC_CUSTOM_RANGE = null;
    sEl.value = PERIODS.month.start.replaceAll('/', '-');
    eEl.value = PERIODS.month.end.replaceAll('/', '-');
    updateLabel();
    renderExecTab();
  });
})();

document.getElementById('diffToggle').addEventListener('change', (e)=>{
  document.body.classList.toggle('hide-diff', !e.target.checked);
});
document.getElementById('targetColToggle').addEventListener('change', (e)=>{
  document.body.classList.toggle('hide-target', !e.target.checked);
});

(function initCompanyScope(){
  const input = document.getElementById('companyScopeInput');
  const applyBtn = document.getElementById('companyScopeApplyBtn');
  const resetBtn = document.getElementById('companyScopeResetBtn');
  const apply = () => {
    const v = input.value.trim();
    const names = companyScopeNames(currentData());
    if(!v){ alert('会社名を入力または選択してください。'); return; }
    if(!names.includes(v)){ alert('この期間に該当する会社が見つかりません。候補から選択してください。'); return; }
    setCompanyScope(v);
  };
  applyBtn.addEventListener('click', apply);
  input.addEventListener('keydown', (e)=>{ if(e.key === 'Enter'){ e.preventDefault(); apply(); } });
  resetBtn.addEventListener('click', ()=> setCompanyScope(null));
})();

populateTopicChannelFilter();
document.getElementById('topicChannelFilter').addEventListener('change', renderTopics);
document.getElementById('topicKindFilter').addEventListener('change', renderTopics);

document.getElementById('attFilterApo').addEventListener('change', e=>{ attFilterState.apo = e.target.value; renderAllTables(); });
document.getElementById('attFilterSoutiku').addEventListener('change', e=>{ attFilterState.soutiku = e.target.value; renderAllTables(); });
document.getElementById('attFilterCloser').addEventListener('change', e=>{ attFilterState.closer = e.target.value; renderAllTables(); });
document.getElementById('tableSearchApo').addEventListener('input', e=>{ tableSearchState.apo = e.target.value; renderAllTables(); });
document.getElementById('tableSearchSoutiku').addEventListener('input', e=>{ tableSearchState.soutiku = e.target.value; renderAllTables(); });
document.getElementById('tableSearchCloser').addEventListener('input', e=>{ tableSearchState.closer = e.target.value; renderAllTables(); });
document.getElementById('personalCompanyFilter').addEventListener('change', renderPersonalKpi);

document.querySelectorAll('.tab').forEach(tab=>{
  tab.addEventListener('click', ()=>{
    document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p=>p.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById(tab.dataset.panel).classList.add('active');
    if(tab.dataset.panel === 'p-exec') renderExecTab();
    if(tab.dataset.panel === 'p-route') renderRoute();
    if(tab.dataset.panel === 'p-trend') renderTrend();
    if(tab.dataset.panel === 'p-decline') renderDecline();
    if(tab.dataset.panel === 'p-tsuji') renderTsuji();
    if(tab.dataset.panel === 'p-camp') renderCamp();
    if(tab.dataset.panel === 'p-terakoya') renderTerakoya();
    if(tab.dataset.panel === 'p-newstarter') renderNewStarter();
    if(tab.dataset.panel === 'p-personal') renderPersonalKpi();
    updateTitleForActiveTab();
    // URLの#以降を現在のタブに合わせておく（ブラウザ履歴は増やさない）。
    // これにより「.../#p-camp」のようなリンクで特定タブへ直接遷移できるようになる（2026-09-23追加）。
    if(history.replaceState) history.replaceState(null, '', '#' + tab.dataset.panel);
  });
});
// 初期表示時、URLに#p-campのようなタブ指定があればそのタブを開く（無ければ既定のp-companyのまま）。
(function openTabFromHash(){
  const id = location.hash.slice(1);
  if(id && document.querySelector(`.tab[data-panel="${id}"]`)){
    document.querySelector(`.tab[data-panel="${id}"]`).click();
  }
})();

document.getElementById('printBtn').addEventListener('click', ()=>{
  const btn = document.getElementById('printBtn');
  const originalText = btn.innerHTML;
  let printed = false;
  window.addEventListener('afterprint', function onAfterPrint(){
    printed = true;
    document.title = ORIGINAL_TITLE;
    window.removeEventListener('afterprint', onAfterPrint);
  });
  try{
    window.print();
  } catch(e){
    printed = false;
  }
  // 一部の環境（埋め込み表示など）では印刷ダイアログがブロックされ、
  // window.print()がエラーも投げず何も起きないことがある。afterprintが一定時間内に
  // 発火しなければ、その旨を表示してチャットでの代替手段を案内する。
  setTimeout(()=>{
    if(!printed){
      btn.textContent = '⚠ 印刷が開けません。Claudeに「PDFを作って」と伝えてください';
      setTimeout(()=>{ btn.innerHTML = originalText; }, 5000);
    }
  }, 800);
});

// ---------- 企業別実績表の右端「入力精度」列（2026-10-07追加・INPUT_ACCURACYから） ----------
function iaFor(company){
  return ((typeof INPUT_ACCURACY !== 'undefined' && INPUT_ACCURACY && INPUT_ACCURACY.companies) || []).find(x=>x.company===company) || null;
}
function iaScoreCell(company){
  const ia = iaFor(company);
  if(!ia) return '<span class="note">—</span>';
  const sc = ia.avg;
  const [bg, fg, mk] = sc>=90 ? ['#dcf5e7','#065f46','🟢'] : sc>=80 ? ['#eef2f7','#334155','⚪'] : sc>=70 ? ['#fff3c4','#92400e','🟡'] : ['#fddcdc','#991b1b','🔴'];
  return `<span class="pill ia-link" data-co="${escapeHtml(company)}" onclick="event.stopPropagation(); inputAccuracyDrill(this.dataset.co)" style="background:${bg}; color:${fg}; font-weight:700; cursor:pointer;" title="クリックで担当者別スコアを表示">${mk} ${sc.toFixed(1)}点${ia.n<=2?'※':''}</span>`;
}
function iaSummaryCell(company){
  const ia = iaFor(company);
  if(!ia) return '<span class="note">対象外（出勤3日以上の担当者なし）</span>';
  const pc = v => v===null||v===undefined ? '－' : Math.round(v*100)+'%';
  const worst = ia.weak ? `最低：${escapeHtml(ia.weak.replace('打刻率','').replace('セット率','').replace('充足率','').replace('報告率',''))} ${pc(ia.weak_val)}` : '';
  const low = ia.low_n>0 ? `<span style="color:#991b1b; font-weight:700;">70点未満 ${ia.low_n}名</span>` : '<span style="color:var(--success);">70点未満なし</span>';
  return `<div style="font-size:12px; line-height:1.5; white-space:nowrap;">${worst}<br>${low}（全体比 ${ia.diff>0?'+':''}${ia.diff.toFixed(1)}）</div>`;
}
// ---------- Cyzen入力精度スコア表示（2026-10-07追加） ----------
function renderInputAccuracy(){
  const card = document.getElementById('inputAccuracyCard');
  if(!card) return;
  const d = INPUT_ACCURACY;
  if(!d || !d.companies || !d.companies.length){ card.style.display = 'none'; return; }
  const pc = v => v===null||v===undefined ? '－' : Math.round(v*100)+'%';
  const mk = sc => sc>=90 ? '🟢' : sc>=80 ? '⚪' : sc>=70 ? '🟡' : '🔴';
  const M = d.metrics;
  const short = n => n==='株式会社Fit Founder' ? 'Fit Founder直販' : n.replace('株式会社','').replace('有限会社','').trim();
  const tgt = d.targets || {};
  document.getElementById('inputAccuracyMeta').innerHTML =
    `毎週月曜更新（最終更新：${escapeHtml(d.updated)}／対象期間：${escapeHtml(d.period)}）。出勤3日以上の担当者の平均です（個人名は載せていません）。` +
    `🟢 90点以上／⚪ 80〜89点／🟡 70〜79点／🔴 70点未満。スコアは<b>入力の取りこぼし</b>を見る指標で、営業成績の優劣ではありません。`;
  const ov = d.overall;
  const ovRow = (lab, o) => `<tr><td><b>${lab}</b></td><td>${o.n}名</td><td><b>${o.avg.toFixed(1)}</b></td>` + M.map(k=>`<td>${pc(o[k])}</td>`).join('') + '</tr>';
  document.getElementById('t-input-accuracy-overall').innerHTML =
    '<thead><tr><th>区分</th><th>人数</th><th>スコア</th>' + M.map(k=>`<th>${escapeHtml(k)}</th>`).join('') + '</tr></thead><tbody>' +
    ovRow('全体（直販含む）', ov.all) + ovRow('パートナーのみ', ov.partner) +
    '<tr><td>10月末の目標案</td><td>－</td><td>－</td>' + M.map(k=>`<td>${pc(tgt[k])}</td>`).join('') + '</tr></tbody>';
  const wk = d.weeks || [];
  document.getElementById('t-input-accuracy').innerHTML =
    '<thead><tr><th>順位</th><th>企業</th><th>人数</th><th>平均スコア</th><th>全体比</th><th>状態</th>' +
    M.map(k=>`<th>${escapeHtml(k)}</th>`).join('') + '<th>最も低い指標</th>' + wk.map(w=>`<th>${escapeHtml(w)}</th>`).join('') + '</tr></thead><tbody>' +
    d.companies.map(r => {
      const bg = r.avg<70 ? ' style="background:rgba(220,38,38,.18);"' : r.avg<80 ? ' style="background:rgba(234,179,8,.24);"' : '';
      return `<tr${bg}><td>${r.rank}</td><td class="name clickable-name ia-co" data-co="${escapeHtml(r.company)}" style="cursor:pointer; text-decoration:underline; text-decoration-style:dotted;" title="クリックで担当者別スコアを表示">${escapeHtml(short(r.company))}${r.n<=2?'※':''}</td><td>${r.n}</td><td><b>${r.avg.toFixed(1)}</b></td>` +
        `<td>${r.diff>0?'+':''}${r.diff.toFixed(1)}</td><td>${mk(r.avg)}</td>` + M.map(k=>`<td>${pc(r.metrics[k])}</td>`).join('') +
        `<td>${r.weak ? escapeHtml(r.weak)+' '+pc(r.weak_val) : '－'}</td>` + (r.weekly||[]).map(v=>`<td>${v===null?'－':Math.round(v)}</td>`).join('') + '</tr>';
    }).join('') + '</tbody>';
  document.querySelectorAll('#t-input-accuracy .ia-co').forEach(td=>{
    td.addEventListener('click', ()=> inputAccuracyDrill(td.dataset.co));
  });
  document.getElementById('inputAccuracyFoot').innerHTML =
    '※＝人数が2名以下（1人の影響が大きい）。右端の週別列は、その週に出勤のあった担当者の平均スコアです（最新週は暫定）。' +
    '各指標の定義：退勤＝出勤日に同日の勤務終了報告もある割合／整合＝報告を出した日に出勤打刻もある割合／後確＝アポ獲得報告にアポ後確依頼も出ている割合／' +
    'ヒアリング＝電気代・家族構成・会話内容の充足度／予定→結果＝商談予定日〜+3日以内に結果報告がある割合（クローザーのみ）。';
}
// 企業名クリック→その企業の担当者別スコア（既存のドリルダウンモーダルを流用）
function inputAccuracyDrill(company){
  const d = INPUT_ACCURACY;
  const r = (d.companies||[]).find(x=>x.company===company);
  if(!r) return;
  const pc = v => v===null||v===undefined ? '－' : Math.round(v*100)+'%';
  const mk = sc => sc===null||sc===undefined ? '' : sc>=90 ? '🟢' : sc>=80 ? '⚪' : sc>=70 ? '🟡' : '🔴';
  const M = d.metrics, wk = d.weeks || [];
  const short = n => n==='株式会社Fit Founder' ? 'Fit Founder直販' : n.replace('株式会社','').replace('有限会社','').trim();
  document.getElementById('drillTitle').textContent = `${short(company)}｜担当者別 Cyzen入力精度スコア`;
  document.getElementById('drillSub').textContent =
    `平均 ${r.avg.toFixed(1)}点（出勤3日以上 ${r.n}名・70点未満 ${r.low_n}名）／対象期間 ${d.period}。スコアは入力の取りこぼしを見る指標で、営業成績の優劣ではありません。出勤3日未満は参考扱いです。`;
  const cols = ['氏名','全体順位','スコア','状態','出勤日数','アポ数'].concat(M).concat(wk.map(w=>w+'スコア'));
  const thead = '<thead><tr>' + cols.map((c,i)=>`<th class="${i===0?'':'num'}">${escapeHtml(c)}</th>`).join('') + '</tr></thead>';
  const body = (r.members||[]).map(m=>{
    const bg = m.score!==null && m.score<70 ? ' style="background:rgba(220,38,38,.18);"' : m.score!==null && m.score<80 ? ' style="background:rgba(234,179,8,.24);"' : '';
    return `<tr${bg}><td class="name">${escapeHtml(m.name)}${m.ref?' <span class="pill flat">参考</span>':''}</td>` +
      `<td class="num">${m.rank===null?'－':m.rank}</td><td class="num"><b>${m.score===null?'－':m.score.toFixed(1)}</b></td><td class="num">${mk(m.score)}</td>` +
      `<td class="num">${m.days===null||m.days===undefined?'－':m.days}</td><td class="num">${m.apo===null||m.apo===undefined?'－':m.apo}</td>` +
      M.map(k=>`<td class="num">${pc(m.metrics[k])}</td>`).join('') +
      (m.weekly||[]).map(v=>`<td class="num">${v===null?'－':Math.round(v)}</td>`).join('') + '</tr>';
  }).join('');
  document.getElementById('drillTable').innerHTML = thead + '<tbody>' + (body || `<tr><td colspan="${cols.length}" style="text-align:center;color:var(--text-sub);">該当者なし</td></tr>`) + '</tbody>';
  document.getElementById('drillModal').classList.add('show');
}
try{ renderInputAccuracy(); }catch(e){ console.error('renderInputAccuracy', e); }

// ---------- 企業名クリック→企業スコープに切り替え(2026-08-31改訂) ----------
// 以前はモーダルで担当者別内訳を表示していたが、小宮山さんの依頼で「検索欄から絞り込んだ時と
// 同じ挙動」に統一。setCompanyScope()を呼びページ上部のKPI進捗ゲージ（companyKpiGaugeTopCard）
// までスクロールする。担当者別の内訳は企業別タブ側の「指標チップ」をクリックした時に見る形になった
// （renderCompanyScopedView参照）。
function openDrilldown(company){
  setCompanyScope(company);
  document.querySelector('[data-panel="p-company"]').click();
  const target = document.getElementById('companyKpiGaugeTopCard');
  (target.style.display !== 'none' ? target : document.querySelector('.tiles')).scrollIntoView({behavior:'smooth', block:'start'});
}

// ---------- 個人名クリック→日別実績 ----------
function personalKpiSummaryHtml(name, company){
  const entry = personalTargetFor(name, company);
  const month = PERSONAL_TARGETS?.month;
  if(!month || !hasPersonalGoal(entry?.member)){
    return '<div class="note personal-kpi-no-answer">個人目標の回答がありません</div>';
  }
  const monthData = [MONTHLY_PERIODS[month], PERIODS.month].find(personalTargetMonthMatches);
  const latestDay = DAILY_DATES.find(date => date.slice(0, 7) === month);
  const periods = monthData ? [monthData] : personalMonthToDate(month, latestDay);
  const end = periods?.at(-1)?.end;
  const std = end ? standardProgressFor(month, end) : null;
  const counts = periods ? personalActuals(periods).get(company || entry.company)?.get(normNameJs(name)) : null;
  const rows = PERSONAL_KPI_METRICS.map(({label, key}) => {
    const actual = periods ? counts?.[key] ?? 0 : null;
    const target = personalGoal(entry.member, key);
    const signal = signalFor(actual, target, std);
    const rate = signal ? personalRate(actual, target, std) : '—';
    const remaining = actual != null && target > 0 ? Math.max(0, target - actual) : '—';
    return `<tr><td>${label}</td><td class="num">${actual ?? '—'}</td><td class="num">${target ?? '—'}</td>
      <td class="num">${rate}</td><td class="num">${remaining}</td><td>${signal ? signalPill(signal) : '—'}</td></tr>`;
  }).join('');
  return `<section class="personal-kpi-summary">
    <h3>${Number(month.slice(5))}月の個人KPI</h3>
    <div class="note">${end ? `${end} 時点の月累計` : '目標月の実績データなし'} ／ 標準進捗率 ${pct(std === null ? null : 100 * std)}</div>
    <div class="tablewrap"><table aria-label="月次個人KPI">
      <thead><tr><th>指標</th><th class="num">実績</th><th class="num">目標</th><th class="num">達成率</th><th class="num">残り件数</th><th>信号</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>
  </section>`;
}

function openPersonDetail(name, company = ''){
  const dates = [...DAILY_DATES].sort();
  const nameKey = normNameJs(name);
  const findRow = ranking => {
    const matches = ranking.filter(r => normNameJs(r[1]) === nameKey);
    return matches.find(r => r[2] === company) || (matches.length === 1 ? matches[0] : null);
  };
  let latestCompany = '';
  const rows = dates.map(date=>{
    const dp = DAILY_PERIODS[date];
    const apoRow = findRow(dp.apo_ranking);
    const cloRow = findRow(dp.closer_ranking);
    latestCompany = apoRow?.[2] || cloRow?.[2] || latestCompany;
    return [date, apoRow ? apoRow[4] : 0, apoRow ? apoRow[3] : 0, cloRow ? cloRow[3] : 0, cloRow ? cloRow[4] : 0];
  });
  const totalApo = rows.reduce((s,r)=>s+r[1], 0);
  const totalApoSeiyaku = rows.reduce((s,r)=>s+r[2], 0);
  const totalCloSeiyaku = rows.reduce((s,r)=>s+r[3], 0);

  document.getElementById('drillTitle').textContent = name;
  const summaryLine =
    `${company || latestCompany || '会社不明'}／${dates[0]}〜${dates[dates.length-1]} 日別実績（累計: アポ${totalApo}件・アポ成約${totalApoSeiyaku}件・クロ成約${totalCloSeiyaku}件）`;
  document.getElementById('drillSub').innerHTML = escapeHtml(summaryLine) + attendanceDetailHtml(name);

  const table = document.getElementById('drillTable');
  table.onclick = null;
  const cols = ['日付','アポ数','アポ成約','クロ成約','売上'];
  const thead = '<thead><tr>' + cols.map(c=>`<th class="${c==='日付'?'':'num'}">${c}</th>`).join('') + '</tr></thead>';
  // 件数のある日は行クリックで内訳（どのスポットか）を開く（2026-11-06追加）
  const tbody = '<tbody>' + rows.map(r=>{
    const has = r[1] || r[2] || r[3];
    return `<tr${has ? ` class="day-row" data-date="${r[0]}" style="cursor:pointer;" title="クリックでスポット内訳を表示"` : ''}>`
      + `<td>${has ? '▸ ' : ''}${r[0]}</td><td class="num">${r[1]}</td><td class="num">${r[2]}</td><td class="num">${r[3]}</td><td class="num">${yen(r[4])}</td></tr>`;
  }).join('') + '</tbody>';
  table.innerHTML = thead + tbody;
  table.onclick = ev => {
    const tr = ev.target.closest && ev.target.closest('tr.day-row');
    if(!tr) return;
    const next = tr.nextElementSibling;
    if(next && next.classList.contains('day-detail')){ next.remove(); tr.firstElementChild.textContent = '▸ ' + tr.dataset.date; return; }
    const detail = document.createElement('tr');
    detail.className = 'day-detail';
    detail.innerHTML = `<td colspan="5" style="background:var(--bg-soft,#f7f9fc);padding:10px 14px;">${dayBreakdownHtml(name, tr.dataset.date)}</td>`;
    tr.after(detail);
    tr.firstElementChild.textContent = '▾ ' + tr.dataset.date;
  };
  document.getElementById('drillExtra').innerHTML = personalKpiSummaryHtml(name, company || latestCompany) + kakuhoCasesHtml(name);

  document.getElementById('drillModal').classList.add('show');
}

// 担当者の詳細画面に「通過案件（アポ後確 完了）」の一覧を出す（2026-11-06）。データは build_kakuho_cases.py が
// kintone「アポ後確」と Cyzen を電話番号で突合して作る。電話番号・お客様名は含まれない（スポットコードのみ）。
function kakuhoCasesHtml(name){
  const all = (KAKUHO && KAKUHO.cases) || [];
  if(!all.length) return '';
  const key = normNameJs(name);
  const mine = all.filter(c => normNameJs(c.apointer) === key);
  const head = `<div class="note" style="margin:14px 0 6px;font-weight:700;">通過案件（アポ後確「完了」）：${mine.length}件`
    + `<span style="font-weight:400;color:var(--text-sub);">　${escapeHtml(KAKUHO.since || '')}以降／更新 ${escapeHtml(KAKUHO.generated || '')}</span></div>`;
  if(!mine.length) return head + '<div class="note">この期間の通過案件はありません。</div>';
  const badge = (t, kind) => {
    const col = ({'確定':'var(--success)','後確後':'var(--blue)','仮予定':'#B7791F','なし':'var(--danger)'})[t] || 'var(--text-sub)';
    return `<span style="color:${col};font-weight:700;">${escapeHtml(t)}</span>`;
  };
  const resColor = r => ({'成約':'var(--success)','敗戦':'var(--danger)','提案中':'#B7791F','未報告':'var(--danger)','予定':'var(--text-sub)'})[r] || 'var(--text-sub)';
  const rows = mine.map(c => `<tr>`
    + `<td>${escapeHtml(c.apo_date.slice(5).replace('-','/'))}</td>`
    + `<td>${c.code ? `<span class="spotcode" data-code="${escapeHtml(c.code)}" title="クリックでコピー（Cyzenのスポット検索に貼れます）" style="cursor:pointer;font-family:monospace;">${escapeHtml(c.code)}</span>` : '—'}</td>`
    + `<td>${(c.sched === 'なし' && ['成約','敗戦','提案中'].includes(c.result)) ? '<span style="color:var(--text-sub);font-weight:700;">報告のみ</span>' : badge(c.sched)}</td>`
    + `<td>${c.sched_date ? escapeHtml(c.sched_date.slice(5).replace('-','/')) : '—'}</td>`
    + `<td>${escapeHtml(c.closer || '—')}</td>`
    + `<td style="color:${resColor(c.result)};font-weight:700;">${escapeHtml(c.result || '—')}</td>`
    + `</tr>`).join('');
  const none = mine.filter(c => c.sched === 'なし' && !['成約','敗戦','提案中'].includes(c.result)).length;
  const foot = `<div class="note" style="margin-top:6px;">商談予定が未登録の通過案件：${none}件（「報告のみ」は予定は見つからないが結果報告があるもの）。`
    + `スポットコードをクリックするとコピーできます（Cyzenのスポット検索で探せます）。電話番号・お客様名は載せていません。`
    + `予定は Cyzen のスポットに紐づく予定（確定／後確後／仮予定）を、クローザーは予定の参加者のうちアポインター本人以外を表示しています。`
    + `電話番号の突合で取りこぼした案件は載りません。</div>`;
  return head + `<div class="tablewrap"><table><thead><tr><th>獲得日</th><th>スポットコード</th><th>商談予定</th><th>予定日</th><th>クローザー</th><th>結果</th></tr></thead><tbody>${rows}</tbody></table></div>` + foot;
}
// 日別表の行を開いたときの内訳。アポ数は 406「完了」、アポ成約・クロ成約は獲得報告シートの1行を Cyzen成約報告と
// 照合してスポットコードを付けたもの（build_kakuho_cases.py）。表の件数と一覧の件数がずれる分は「特定できず」として明示する。
function dayBreakdownHtml(name, dateSlash){
  const iso = dateSlash.replace(/\//g, '-');
  const key = normNameJs(name);
  const cases = (KAKUHO && KAKUHO.cases) || [];
  const sei = (KAKUHO && KAKUHO.sei) || [];
  const byCode = {}; cases.forEach(c => { if(c.code) byCode[c.code] = c; });
  const codeCell = code => code
    ? `<span class="spotcode" data-code="${escapeHtml(code)}" title="クリックでコピー" style="cursor:pointer;font-family:monospace;">${escapeHtml(code)}</span>`
    : '<span style="color:var(--text-sub);">スポット未特定</span>';
  const md = d => d ? escapeHtml(d.slice(5).replace('-','/')) : '—';
  const resColor = r => ({'成約':'var(--success)','敗戦':'var(--danger)','提案中':'#B7791F','未報告':'var(--danger)','予定':'var(--text-sub)'})[r] || 'var(--text-sub)';
  const dp = DAILY_PERIODS[dateSlash];
  const apoRow = dp && dp.apo_ranking.find(r => normNameJs(r[1]) === key);
  const cloRow = dp && dp.closer_ranking.find(r => normNameJs(r[1]) === key);
  const nApo = apoRow ? apoRow[4] : 0, nApoSei = apoRow ? apoRow[3] : 0, nCloSei = cloRow ? cloRow[3] : 0;
  const myApo = cases.filter(c => c.apo_date === iso && normNameJs(c.apointer) === key);
  const myApoSei = sei.filter(x => x.date === iso && normNameJs(x.apointer) === key);
  const myCloSei = sei.filter(x => x.date === iso && normNameJs(x.closer) === key);
  const gap = (shown, total) => (total > shown)
    ? `<div class="note" style="margin:4px 0 0;">表の件数（${total}件）のうち ${total - shown}件は一覧に出せませんでした（突合できなかった／データの更新時差）。</div>` : '';
  const section = (title, n, body) => `<div style="margin:6px 0 10px;"><div style="font-weight:700;margin-bottom:4px;">${title}：${n}件</div>${body}</div>`;
  const tbl = (head, rows) => `<div class="tablewrap"><table><thead><tr>${head.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  let html = '';
  if(nApo || myApo.length){
    const rows = myApo.map(c => `<tr><td>${codeCell(c.code)}</td>`
      + `<td>${c.sched === 'なし' && ['成約','敗戦','提案中'].includes(c.result) ? '報告のみ' : escapeHtml(c.sched)}</td>`
      + `<td>${md(c.sched_date)}</td><td style="color:${resColor(c.result)};font-weight:700;">${escapeHtml(c.result || '—')}</td>`
      + `<td>${c.cancel ? '<span style="color:var(--danger);font-weight:700;">キャンセル有</span>' : ''}</td></tr>`).join('');
    html += section('アポ', nApo, (myApo.length ? tbl(['スポットコード','商談予定','予定日','結果','備考'], rows) : '') + gap(myApo.length, nApo));
  }
  const seiTbl = (list, who) => list.length ? tbl(['スポットコード', who, '獲得日→成約'], list.map(x => {
    const c = x.code ? byCode[x.code] : null;
    const lag = c ? Math.round((new Date(x.date) - new Date(c.apo_date)) / 86400000) : null;
    return `<tr><td>${codeCell(x.code)}</td><td>${escapeHtml(who === 'クローザー' ? (x.closer || '—') : (x.apointer || '—'))}</td>`
      + `<td>${c ? md(c.apo_date) + ' → ' + md(x.date) + '（' + lag + '日）' : '獲得日不明'}</td></tr>`;
  }).join('')) : '';
  if(nApoSei || myApoSei.length) html += section('アポ成約（本人がアポを取った成約）', nApoSei, seiTbl(myApoSei, 'クローザー') + gap(myApoSei.length, nApoSei));
  if(nCloSei || myCloSei.length) html += section('クロ成約（本人がクローズした成約）', nCloSei, seiTbl(myCloSei, 'アポインター') + gap(myCloSei.length, nCloSei));
  return html || '<div class="note">この日の内訳データはありません。</div>';
}
document.addEventListener('click', e => {
  const el = e.target.closest && e.target.closest('.spotcode');
  if(!el) return;
  const code = el.dataset.code;
  try { navigator.clipboard.writeText(code); el.textContent = '✔ コピーしました'; setTimeout(()=>{ el.textContent = code; }, 1200); } catch(err) {}
});
// 「稼働人員数・詳細」タイル用のドリルダウン定義（2026-08-11・小宮山さんの依頼＝出勤打刻がある人を
// クリックで一覧表示し、各人の出勤/退勤時刻（記録があれば）とアポ獲得数・成約数を見たい、に対応）。
// 2026-08-25修正：上部の表示期間ピッカーで選択中の期間（日次/週次/月次/カスタム）に連動するよう変更
// （それまでは常に「本日」固定だった）。
function dailyHeadcountTileDef(){
  const d = currentData();
  if(!d || !d.start){
    return {title:'稼働人員数の内訳（個人別）', cols:['氏名'], rows: [], subLabel:'この期間の出勤データがありません'};
  }
  const startHyphen = d.start.replaceAll('/','-'), endHyphen = d.end.replaceAll('/','-');
  const timeOf = ts => (ts && ts.slice(0,10) >= startHyphen && ts.slice(0,10) <= endHyphen) ? ts.slice(11,16) : '—';
  const rows = (d.attendance_person_rows || []).map(r=>{
    const name = r[0], company = r[1] || '（不明）';
    const nameKey = normNameJs(name);
    const rec = ATTENDANCE_BY_NAME.get(nameKey);
    const apoRow = (d.apo_ranking || []).find(x=>normNameJs(x[1])===nameKey);
    const cloRow = (d.closer_ranking || []).find(x=>normNameJs(x[1])===nameKey);
    return [name, company, rec ? timeOf(rec.last_in) : '—', rec ? timeOf(rec.last_out) : '—',
            apoRow ? apoRow[4] : 0, apoRow ? apoRow[3] : 0, cloRow ? cloRow[3] : 0];
  }).sort((a,b)=> (b[4]-a[4]) || (b[5]-a[5]) || (b[6]-a[6]) || String(a[0]).localeCompare(String(b[0]),'ja'));
  const periodLabel = d.start === d.end ? d.start : `${d.start}〜${d.end}`;
  return {
    title: '稼働人員数の内訳（個人別・出勤打刻あり）',
    cols: ['氏名','会社名','出勤時刻','退勤時刻','アポ獲得','アポ成約','クロ成約'],
    rows,
    subLabel: `${periodLabel}時点／${rows.length}名（出勤打刻あり基準・出退勤時刻は選択期間内の打刻がある場合のみ表示）`,
  };
}
// ---------- ③ KPIタイルクリック→内訳ドリルダウン（既存drillModalを流用） ----------
// 企業スコープ中(COMPANY_SCOPE)は、会社別内訳ではなくその会社内の担当者別内訳を表示する
// （2026-08-31追加・小宮山さん依頼）。対面数/スポット更新数は担当者別データを持たないため
// スコープ中はドリルダウン自体を出さない（存在しないデータを捏造しない）。
function openTileDrillScoped(kind, d, company){
  const people = computeCompanyMembers(d, company);
  const scopedRecords = ((ATTENDANCE_ALERT && ATTENDANCE_ALERT.records) || []).filter(r=>r.company===company);
  const SCOPED_DEFS = {
    apo: {title:`${company} アポ獲得数の内訳（担当者別）`, cols:['氏名','アポ獲得数'],
      rows: people.filter(p=>p.apoCount>0).slice().sort((a,b)=>b.apoCount-a.apoCount).map(p=>[p.name, p.apoCount])},
    apoSei: {title:`${company} アポ成約数の内訳（担当者別）`, cols:['氏名','アポ成約'],
      rows: people.filter(p=>p.apoSeiyaku>0).slice().sort((a,b)=>b.apoSeiyaku-a.apoSeiyaku).map(p=>[p.name, p.apoSeiyaku])},
    // 成約数カードをアポ成約・クロ成約に分けた（2026-11-04）のに合わせ、内訳もアポ成約・クロ成約の両方を出す。
    // クローザーがいない会社はクロ成約の列を出さない。
    sei: (() => {
      const withClo = hasCloser(company);
      const ps = people.filter(p=>p.apoSeiyaku>0 || (withClo && p.cloSeiyaku>0)).slice()
        .sort((a,b)=>((b.apoSeiyaku||0)+(withClo?(b.cloSeiyaku||0):0))-((a.apoSeiyaku||0)+(withClo?(a.cloSeiyaku||0):0)) || String(a.name).localeCompare(String(b.name),'ja'));
      return {title:`${company} 成約数の内訳（担当者別・${withClo?'アポ成約／クロ成約':'アポ成約'}）`,
        cols: withClo ? ['氏名','アポ成約','クロ成約'] : ['氏名','アポ成約'],
        rows: ps.map(p => withClo ? [p.name, p.apoSeiyaku||0, p.cloSeiyaku||0] : [p.name, p.apoSeiyaku||0])};
    })(),
    uri: {title:`${company} 売上の内訳（担当者別）`, cols:['氏名','売上'],
      rows: people.filter(p=>p.uriage>0).slice().sort((a,b)=>b.uriage-a.uriage).map(p=>[p.name, yen(p.uriage)])},
    headcount: {title:`${company} 稼働人員数（出勤打刻あり）の内訳（担当者別）`, cols:['氏名','稼働日数'],
      rows: people.filter(p=>p.activeDays).slice().sort((a,b)=>b.activeDays-a.activeDays).map(p=>[p.name, p.activeDays])},
    apoAchievers: {title:`${company} アポ獲得達成者の内訳（担当者別）`, cols:['氏名','アポ獲得数'],
      rows: people.filter(p=>p.apoCount>0).slice().sort((a,b)=>b.apoCount-a.apoCount).map(p=>[p.name, p.apoCount])},
    seiyakuAchievers: {title:`${company} 成約達成者の内訳（担当者別）`, cols:['氏名','アポ成約','クロ成約'],
      rows: people.filter(p=>p.apoSeiyaku>0 || p.cloSeiyaku>0).slice()
        .sort((a,b)=>(b.apoSeiyaku+b.cloSeiyaku)-(a.apoSeiyaku+a.cloSeiyaku)).map(p=>[p.name, p.apoSeiyaku, p.cloSeiyaku])},
    spotActive: {title:`${company} 稼働人員数（スポット作成）の内訳（担当者別）`, cols:['氏名','スポット作成数'],
      rows: scopedRecords.filter(r=>r.spot_count>0).sort((a,b)=>b.spot_count-a.spot_count).map(r=>[r.name, r.spot_count])},
    routeActive: {title:`${company} 稼働人員数（ルート自動記録あり）の内訳（担当者別）`, cols:['氏名','ルート自動記録数'],
      rows: scopedRecords.filter(r=>r.route_count>0).sort((a,b)=>b.route_count-a.route_count).map(r=>[r.name, r.route_count])},
    resetAlert: {title:`${company} 要リセット（出勤放置）の内訳（担当者別）`, cols:['氏名','アラート判定'],
      rows: scopedRecords.filter(r=>r.alert==='要対応').map(r=>[r.name, r.alert])},
  };
  const def = SCOPED_DEFS[kind];
  if(!def) return; // 対面数/スポット更新数など担当者別データが無い指標はスコープ中は何もしない

  document.getElementById('drillTitle').textContent = def.title;
  document.getElementById('drillSub').textContent = `期間: ${d.start}〜${d.end}／${def.rows.length}名`;
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const thead = '<thead><tr>' + def.cols.map((c,i)=>`<th class="${i===0?'':'num'}">${escapeHtml(c)}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (def.rows.length ? def.rows.map(r=>
    `<tr><td class="name clickable-name" data-name="${escapeHtml(r[0])}">${escapeHtml(r[0])}</td>` +
    r.slice(1).map(v=>`<td class="num">${escapeHtml(v)}</td>`).join('') + '</tr>'
  ).join('') : `<tr><td colspan="${def.cols.length}" style="text-align:center;color:var(--text-sub);">該当データなし</td></tr>`) + '</tbody>';
  table.innerHTML = thead + tbody;
  table.querySelectorAll('.clickable-name').forEach(td=>{
    td.addEventListener('click', ()=> openPersonDetail(td.dataset.name, company));
  });
  document.getElementById('drillModal').classList.add('show');
}
function openTileDrill(kind){
  const d = currentData();
  if(COMPANY_SCOPE) return openTileDrillScoped(kind, d, COMPANY_SCOPE);
  const alertRecords = (ATTENDANCE_ALERT && ATTENDANCE_ALERT.records) || [];
  const headcountDrill = (isTodayDaySelected() && ATTENDANCE_ALERT) ? (() => {
    const active = realtimeActiveRecords();
    const byCompany = new Map();
    active.forEach(r => {
      const co = r.company || '（不明）';
      byCompany.set(co, (byCompany.get(co) || 0) + 1);
    });
    return {title:'リアルタイム稼働中人数の内訳（会社別）', cols:['会社名','人数'],
      rows: [...byCompany.entries()].sort((a,b)=>b[1]-a[1]),
      subLabel: '直近の自動更新時点で出勤打刻あり・退勤未打刻の人数（最大5分ラグ）'};
  })() : {title:'稼働人員数（出勤打刻あり）の内訳（会社別）', cols:['会社名','稼働人員数'],
      rows: d.companies.filter(c=>c.headcount).slice().sort((a,b)=>b.headcount-a.headcount).map(c=>[c.company, c.headcount])};
  const TILE_DEFS = {
    apo: {title:'アポ獲得数の内訳（会社別）', cols:['会社名','アポ獲得数'],
      rows: d.companies.slice().sort((a,b)=>b.apo_kakutoku-a.apo_kakutoku).map(c=>[c.company, c.apo_kakutoku])},
    // 成約数カードをアポ成約・クロ成約に分けた（2026-11-04）のに合わせ、内訳も両方出す。クローザーがいない会社のクロ成約は「—」。
    sei: {title:'成約数の内訳（会社別・アポ成約／クロ成約）', cols:['会社名','アポ成約','クロ成約'],
      rows: d.companies.filter(c=>(c.apo_seiyaku||0)>0 || (c.clo_seiyaku||0)>0).slice()
        .sort((a,b)=>((b.apo_seiyaku||0)+(b.clo_seiyaku||0))-((a.apo_seiyaku||0)+(a.clo_seiyaku||0)) || (b.clo_seiyaku||0)-(a.clo_seiyaku||0))
        .map(c=>[c.company, c.apo_seiyaku||0, hasCloser(c.company) ? (c.clo_seiyaku||0) : '—'])},
    uri: {title:'売上の内訳（会社別）', cols:['会社名','売上'],
      rows: d.companies.slice().sort((a,b)=>b.uriage-a.uriage).map(c=>[c.company, yen(c.uriage)])},
    headcount: headcountDrill,
    apoAchievers: {title:'アポ獲得達成者の内訳（会社別）', cols:['会社名','達成者数'],
      rows: d.companies.filter(c=>c.apo_achiever_count).slice().sort((a,b)=>b.apo_achiever_count-a.apo_achiever_count).map(c=>[c.company, c.apo_achiever_count])},
    seiyakuAchievers: {title:'成約達成者の内訳（会社別）', cols:['会社名','達成者数'],
      rows: d.companies.filter(c=>c.seiyaku_achiever_count).slice().sort((a,b)=>b.seiyaku_achiever_count-a.seiyaku_achiever_count).map(c=>[c.company, c.seiyaku_achiever_count])},
    spotActive: {title:'稼働人員数（スポット作成）の内訳（個人別）', cols:['氏名','会社名','スポット作成数'],
      rows: alertRecords.filter(r=>r.spot_count>0).sort((a,b)=>b.spot_count-a.spot_count).map(r=>[r.name, r.company, r.spot_count])},
    routeActive: {title:'稼働人員数（ルート自動記録あり）の内訳（個人別）', cols:['氏名','会社名','ルート自動記録数'],
      rows: alertRecords.filter(r=>r.route_count>0).sort((a,b)=>b.route_count-a.route_count).map(r=>[r.name, r.company, r.route_count])},
    resetAlert: {title:'要リセット（出勤放置）の内訳（個人別）', cols:['氏名','会社名','アラート判定'],
      rows: alertRecords.filter(r=>r.alert==='要対応').map(r=>[r.name, r.company, r.alert])},
    taimen: {title:'対面数の内訳（会社別・新規/再訪問問わず）', cols:['会社名','対面数','対面率(%)'],
      rows: d.companies.filter(c=>c.taimen_count).slice().sort((a,b)=>b.taimen_count-a.taimen_count)
        .map(c=>[c.company, c.taimen_count, c.taimen_rate===null||c.taimen_rate===undefined?'—':c.taimen_rate.toFixed(1)])},
    spotTags: {title:'スポット更新数の内訳（スポットタグ別）', cols:['スポットタグ','件数','割合(%)'],
      rows: d.visits && d.visits.by_status ? Object.entries(d.visits.by_status)
        .sort((a,b)=>b[1]-a[1])
        .map(([tag,count])=>[tag, count, d.visits.total_spots ? (count/d.visits.total_spots*100).toFixed(1) : '—']) : []},
    dailyHeadcount: dailyHeadcountTileDef(),
  };
  const def = TILE_DEFS[kind];
  if(!def) return;
  document.getElementById('drillTitle').textContent = def.title;
  document.getElementById('drillSub').textContent = def.subLabel || `期間: ${d.start}〜${d.end}／${def.rows.length}件`;
  document.getElementById('drillExtra').innerHTML = '';
  const table = document.getElementById('drillTable');
  table.onclick = null;
  const thead = '<thead><tr>' + def.cols.map((c,i)=>`<th class="${i===0?'':'num'}">${escapeHtml(c)}</th>`).join('') + '</tr></thead>';
  const tbody = '<tbody>' + (def.rows.length ? def.rows.map(r=>
    '<tr>' + r.map((v,i)=>`<td class="${i===0?'':'num'}">${escapeHtml(v)}</td>`).join('') + '</tr>'
  ).join('') : `<tr><td colspan="${def.cols.length}" style="text-align:center;color:var(--text-sub);">該当データなし</td></tr>`) + '</tbody>';
  table.innerHTML = thead + tbody;
  document.getElementById('drillModal').classList.add('show');
}
document.querySelectorAll('.tile.clickable').forEach(tile=>{
  tile.addEventListener('click', ()=> openTileDrill(tile.dataset.tile));
});

document.getElementById('drillClose').addEventListener('click', ()=>{
  document.getElementById('drillModal').classList.remove('show');
});
document.getElementById('drillModal').addEventListener('click', (e)=>{
  if(e.target.id === 'drillModal') e.currentTarget.classList.remove('show');
});
document.addEventListener('keydown', (e)=>{
  if(e.key === 'Escape') document.getElementById('drillModal').classList.remove('show');
});

// ---------- CSV出力（役員会資料等への連携用） ----------
document.getElementById('csvBtn').addEventListener('click', async ()=>{
  const active = document.querySelector('.tab.active');
  const label = active ? TAB_LABELS[active.dataset.panel] : 'データ';
  const d = currentData();
  const period = (d.start + '_' + d.end).replaceAll('/', '-');
  const exp = currentTableExport(active.dataset.panel);
  const btn = document.getElementById('csvBtn');
  const originalText = btn.innerHTML;
  if(!exp){
    btn.textContent = 'このタブはCSV出力非対応です';
    setTimeout(()=>{ btn.innerHTML = originalText; }, 2500);
    return;
  }
  const csv = toCSV(exp.header, exp.rows);
  if(!window.claude || !window.claude.downloads){
    btn.textContent = '⚠ このビューでは出力できません';
    setTimeout(()=>{ btn.innerHTML = originalText; }, 2500);
    return;
  }
  try{
    await window.claude.downloads.save({filename: `パートナー_${label}_${period}.csv`, data: csv});
  } catch(err){
    const code = err && err.code;
    if(code === 'declined'){
      // ユーザーがキャンセルしただけなので何もしない
    } else if(code === 'extension_not_enabled' || code === 'rejected_extension'){
      // CSV(拡張形式)がこのビューでは無効。txt(基本形式)は常に許可されるのでフォールバックする
      try{
        await window.claude.downloads.save({filename: `パートナー_${label}_${period}.txt`, data: csv});
        btn.textContent = '✓ txt形式で保存しました（拡張子をcsvに変更してご利用ください）';
        setTimeout(()=>{ btn.innerHTML = originalText; }, 4000);
      } catch(err2){
        if(err2 && err2.code === 'declined'){
          // キャンセルのみ
        } else {
          btn.textContent = '⚠ 出力に失敗しました';
          setTimeout(()=>{ btn.innerHTML = originalText; }, 3000);
        }
      }
    } else {
      btn.textContent = '⚠ 出力に失敗しました';
      setTimeout(()=>{ btn.innerHTML = originalText; }, 3000);
    }
  }
});

// ---------- ⑥ 全タブCSV一括出力 ----------
async function saveWithFallback(btn, filename, csv){
  const originalText = btn.innerHTML;
  if(!window.claude || !window.claude.downloads){
    btn.textContent = '⚠ このビューでは出力できません';
    setTimeout(()=>{ btn.innerHTML = originalText; }, 2500);
    return;
  }
  try{
    await window.claude.downloads.save({filename, data: csv});
    btn.textContent = '✓ 保存しました';
    setTimeout(()=>{ btn.innerHTML = originalText; }, 2500);
  } catch(err){
    const code = err && err.code;
    if(code === 'declined'){
      // キャンセルのみ
    } else if(code === 'extension_not_enabled' || code === 'rejected_extension'){
      const txtName = filename.replace(/\.(csv|json)$/i, '.txt');
      try{
        await window.claude.downloads.save({filename: txtName, data: csv});
        btn.textContent = `✓ txt形式で保存しました（拡張子を${filename.endsWith('.json')?'json':'csv'}に変更してご利用ください）`;
        setTimeout(()=>{ btn.innerHTML = originalText; }, 4000);
      } catch(err2){
        if(!(err2 && err2.code === 'declined')){
          btn.textContent = '⚠ 出力に失敗しました';
          setTimeout(()=>{ btn.innerHTML = originalText; }, 3000);
        }
      }
    } else {
      btn.textContent = '⚠ 出力に失敗しました';
      setTimeout(()=>{ btn.innerHTML = originalText; }, 3000);
    }
  }
}

document.getElementById('csvAllBtn').addEventListener('click', async ()=>{
  const btn = document.getElementById('csvAllBtn');
  const d = currentData();
  const period = (d.start + '_' + d.end).replaceAll('/', '-');
  const sections = [];
  const panelOrder = ['p-company','p-apo','p-soutiku','p-closer','p-naihan','p-topics','p-outreach','p-route','p-trend','p-exec'];
  panelOrder.forEach(panelId=>{
    const exp = currentTableExport(panelId);
    if(!exp || !exp.header.length) return;
    sections.push(`### ${TAB_LABELS[panelId]}`);
    sections.push(...toCSV(exp.header, exp.rows).replace(/^﻿/, '').split(String.fromCharCode(13)+String.fromCharCode(10)));
    sections.push('');
  });
  const CRLF = String.fromCharCode(13) + String.fromCharCode(10);
  const csv = '﻿' + sections.join(CRLF);
  await saveWithFallback(btn, `パートナー_全タブ_${period}.csv`, csv);
});

// ---------- ⑥ 資料作成用データを書き出す（責任者会議pptxスライド構成に対応したJSON） ----------
document.getElementById('materialExportBtn').addEventListener('click', async ()=>{
  const btn = document.getElementById('materialExportBtn');
  const d = currentData();
  const period = (d.start + '_' + d.end).replaceAll('/', '-');
  const payload = {
    generated_at: new Date().toISOString(),
    period: {start: d.start, end: d.end},
    "A-1_全体サマリー": {
      totals: d.totals,
      n_closing_in_period: d.n_closing_in_period,
      total_headcount: d.total_headcount,
      attendance_alert_summary: ATTENDANCE_ALERT,
      completion: COMPLETION.available ? COMPLETION.month : null,
    },
    "A-2_週次": last4Weeks().map(w=>{
      const wd = WEEKLY_PERIODS[w.key];
      return {label: w.label, start: w.start, end: w.end, totals: wd.totals, total_headcount: wd.total_headcount};
    }),
    "B系_直販": d.companies.filter(c=>c.company.includes('Fit Founder')),
    "C系_パートナー": d.companies.filter(c=>!c.company.includes('Fit Founder')).sort((a,b)=>b.apo_kakutoku-a.apo_kakutoku),
    "D系_エリア": (DOW_HOUR && DOW_HOUR.available) ? DOW_HOUR : {available:false},
    apo_ranking_top20: d.apo_ranking.slice(0,20).map(r=>({rank:r[0], name:r[1], company:r[2], apo_seiyaku:r[3], apo_count:r[4]})),
    closer_ranking_top20: d.closer_ranking.slice(0,20).map(r=>({rank:r[0], name:r[1], company:r[2], clo_seiyaku:r[3], uriage:r[4]})),
    targets: (typeof TARGETS !== 'undefined') ? TARGETS : null,
    note: "このJSONをClaudeに渡すと責任者会議資料（役員会pptx）のA-1/A-2/B系/C系/D系構成に沿って更新できます。",
  };
  await saveWithFallback(btn, `資料作成用データ_${period}.json`, JSON.stringify(payload, null, 2));
});

switchPeriod('month');
renderOutreach();
renderHoujinCrm();
renderRoute();
renderTrend();
renderAiSummary();
renderExecTab();
renderShiftStatus();
renderShodanPipeline();
renderDecline();
</script>
</body>
</html>
"""


HOUR_BUCKETS = [(6, 9), (9, 12), (12, 14), (14, 16), (16, 18), (18, 20), (20, 23)]


def _hour_bucket_label(hour):
    for lo, hi in HOUR_BUCKETS:
        if lo <= hour < hi:
            return f"{lo}-{hi}時"
    return None


def _first_weekend_of_month(year, month):
    """月初（1〜7日）で最初の土曜日と、その翌日（日曜日）を返す。月は必ず7日以上あるので月をまたがない。"""
    for d in range(1, 8):
        dt = datetime(year, month, d)
        if dt.weekday() == 5:  # 0=月, 5=土
            return dt, dt + timedelta(days=1)
    raise AssertionError("first week has no Saturday (should not happen)")


def _weekend_comparison(roster_csv, closing_csv, end_dt, lookback_months):
    """月初の土日（最初の土曜+日曜の2日間）の実績を、直近Nヶ月について並べる（③）。
    当月分の週末がまだ来ていなければ省く（未来の期間を集計してゼロ件と誤解させないため）。"""
    out = []
    cursor = end_dt.replace(day=1)
    months = []
    for _ in range(lookback_months):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    months.reverse()
    for m_start_dt in months:
        sat, sun = _first_weekend_of_month(m_start_dt.year, m_start_dt.month)
        if sat > end_dt:
            continue
        w_end_dt = min(sun, end_dt)
        wd = aggregate(roster_csv, closing_csv, sat.strftime("%Y/%m/%d"), w_end_dt.strftime("%Y/%m/%d"))
        # aggregate()はcompaniesの合計をtotalsとして持たないため、月次_period_data同様に自前で合算する
        apo_kakutoku = sum(c["apo_kakutoku"] for c in wd["companies"])
        apo_seiyaku = sum(c["apo_seiyaku"] for c in wd["companies"])
        clo_seiyaku = sum(c["clo_seiyaku"] for c in wd["companies"])
        uriage = sum(c["uriage"] for c in wd["companies"])
        out.append({
            "month": m_start_dt.strftime("%Y年%m月"),
            "start": sat.strftime("%Y/%m/%d"), "end": w_end_dt.strftime("%Y/%m/%d"),
            "partial": w_end_dt < sun,
            # 獲得報告データのシートが2026/07/01より前を持たないため、それ以前の週末は成約/売上が
            # 実質ゼロではなく「比較対象データが無いだけ」（UI側で「—」表示に使う）。
            "seiyaku_data_available": sat >= datetime(2026, 7, 1),
            "apo_kakutoku": apo_kakutoku, "apo_seiyaku": apo_seiyaku,
            "clo_seiyaku": clo_seiyaku, "uriage": uriage,
            "rate": round(clo_seiyaku / apo_kakutoku * 100, 1) if apo_kakutoku else 0,
        })
    return out


def _route_area_time_grid(route_history):
    """行動履歴の実イベント（訪問・アポ獲得）から、エリア×時間帯のアポ獲得傾向を集計する（②）。
    ロースターCSVは獲得日のみで時刻を持たないため、実際にGPS+時刻が付いている行動履歴イベントを使う
    （route_historyは既にbuild_route_history.pyで日別・担当者別に間引き済みの軽量データ）。
    全蓄積期間（表示中の月次期間とは連動しない独立集計＝開拓先パートナー・行動分析タブと同じ設計）を対象にする。"""
    areas = {}
    total_visit = total_apo = 0
    for date, users in route_history.items():
        for name, rec in users.items():
            area = rec.get("group") or "（不明）"
            for e in rec.get("events", []):
                t = e.get("t")
                status = e.get("status", "")
                if not t or len(t) < 2:
                    continue
                try:
                    hour = int(t[:2])
                except ValueError:
                    continue
                bucket = _hour_bucket_label(hour)
                if not bucket:
                    continue
                is_visit = status.startswith("訪問")
                is_apo = status == "アポ獲得"
                if not (is_visit or is_apo):
                    continue
                cell = areas.setdefault(area, {}).setdefault(bucket, {"visit": 0, "apo": 0})
                if is_visit:
                    cell["visit"] += 1
                    total_visit += 1
                if is_apo:
                    cell["apo"] += 1
                    total_apo += 1
    hour_labels = [f"{lo}-{hi}時" for lo, hi in HOUR_BUCKETS]
    area_labels = sorted(areas.keys())
    grid = []
    for area in area_labels:
        for bucket in hour_labels:
            cell = areas.get(area, {}).get(bucket, {"visit": 0, "apo": 0})
            rate = round(cell["apo"] / cell["visit"] * 100, 1) if cell["visit"] else None
            grid.append({"area": area, "hour": bucket, "visit": cell["visit"], "apo": cell["apo"], "rate": rate})
    return {
        "areas": area_labels, "hours": hour_labels, "grid": grid,
        "total_visit": total_visit, "total_apo": total_apo,
        "dates_covered": sorted(route_history.keys()),
    }


def _top_performer_patterns(roster_csv, closing_csv, route_history, top_n=10):
    """行動履歴データが存在する最新月について、成約上位者（好成績者）の動き方統計を全体平均と比べる（④）。
    表示中の期間とは独立に、route_historyがカバーする最新の月を対象にする
    （行動履歴と獲得実績の両方が揃っている月でないと意味のある比較にならないため）。"""
    dates = sorted(route_history.keys())
    if not dates:
        return {"available": False, "reason": "行動履歴データがまだありません"}
    latest_date = dates[-1]
    y, m = int(latest_date[:4]), int(latest_date[5:7])
    m_start_dt = datetime(y, m, 1)
    next_month_first = (m_start_dt.replace(day=28) + timedelta(days=4)).replace(day=1)
    m_end_dt = next_month_first - timedelta(days=1)
    m_start, m_end = m_start_dt.strftime("%Y/%m/%d"), m_end_dt.strftime("%Y/%m/%d")

    data = aggregate(roster_csv, closing_csv, m_start, m_end)
    # apo_ranking/closer_ranking は with_rank() 済み ＝ [rank, name, company, seiyaku数, ...] の形（rankが先頭に入る）
    top_names = set()
    for r in sorted(data["apo_ranking"], key=lambda r: -r[3])[:top_n]:
        if r[3] > 0:
            top_names.add(r[1])
    for r in sorted(data["closer_ranking"], key=lambda r: -r[3])[:top_n]:
        if r[3] > 0:
            top_names.add(r[1])

    def _stats_for(names_filter):
        route_counts, spans, ranges, visit_counts, apo_counts, hours = [], [], [], [], [], []
        for date, users in route_history.items():
            if date < m_start.replace("/", "-") or date > m_end.replace("/", "-"):
                continue
            for name, rec in users.items():
                if names_filter is not None and name not in names_filter:
                    continue
                if rec.get("route_count", 0) == 0 and not rec.get("events"):
                    continue
                route_counts.append(rec.get("route_count", 0))
                if rec.get("span_minutes") is not None:
                    spans.append(rec["span_minutes"])
                if rec.get("range_km") is not None:
                    ranges.append(rec["range_km"])
                v = sum(1 for e in rec.get("events", []) if e.get("status", "").startswith("訪問"))
                a = sum(1 for e in rec.get("events", []) if e.get("status") == "アポ獲得")
                visit_counts.append(v)
                apo_counts.append(a)
                for e in rec.get("events", []):
                    if e.get("status") == "アポ獲得" and e.get("t") and len(e["t"]) >= 2:
                        try:
                            hours.append(int(e["t"][:2]))
                        except ValueError:
                            pass
        n = len(route_counts)
        if n == 0:
            return None

        def avg(lst):
            return round(sum(lst) / len(lst), 1) if lst else None

        common_hour = None
        if hours:
            counts = {}
            for h in hours:
                counts[h] = counts.get(h, 0) + 1
            common_hour = max(counts, key=counts.get)
        return {
            "n_people_days": n,
            "avg_route_count": avg(route_counts),
            "avg_span_minutes": avg(spans),
            "avg_range_km": avg(ranges),
            "avg_visit_count": avg(visit_counts),
            "avg_apo_count": avg(apo_counts),
            "common_apo_hour": (f"{common_hour}時台" if common_hour is not None else None),
        }

    top_stats = _stats_for(top_names) if top_names else None
    all_stats = _stats_for(None)
    return {
        "available": True, "month": m_start_dt.strftime("%Y年%m月"),
        "top_names": sorted(top_names), "top_n_requested": top_n,
        "top_stats": top_stats, "all_stats": all_stats,
    }


def _trend_analysis(roster_csv, closing_csv, route_history, end_dt, lookback_months=6, apo_report_json=None):
    if apo_report_json:
        apo_report_trends = aggregate_apo_report_trends(apo_report_json, "2020-01-01", end_dt.strftime("%Y-%m-%d"))
    else:
        apo_report_trends = {"available": False, "reason": "records未取得"}
    return {
        "weekend_comparison": _weekend_comparison(roster_csv, closing_csv, end_dt, lookback_months),
        "area_time_grid": _route_area_time_grid(route_history),
        "top_performer_patterns": _top_performer_patterns(roster_csv, closing_csv, route_history),
        "apo_report_trends": apo_report_trends,
    }


def _period_data(roster_csv, closing_csv, start, end, attendance_csv=None, status_notes=None,
                  prev_start=None, prev_end=None, alert_master=None, company_alert_counts=None,
                  spot_csv=None, closer_shodan_dir=None, apo_report_json=None):
    """1期間分の集計結果に、稼働人員数（attendance_csvがあれば）・前期間比・状態タグ等の運用列・取材候補をマージして返す。
    start/end は 'YYYY/MM/DD'（roster/closing用）。attendance側は内部で 'YYYY-MM-DD' に変換する。
    prev_start/prev_end を明示的に渡すと、それを前期間として使う（週次＝水〜日ターム用。前週の同じ水〜日と比較したいため、
    「同日数の直前期間」という汎用ルールではなく正確に7日前を使う）。省略時は prev_range()の汎用ルール。"""
    data = aggregate(roster_csv, closing_csv, start, end)
    data["closer_shodan_by_name"] = aggregate_closer_shodan(closer_shodan_dir, start, end) if closer_shodan_dir else {}
    attended_names = None
    if attendance_csv:
        a_start = start.replace("/", "-")
        a_end = end.replace("/", "-")
        att = aggregate_attendance(attendance_csv, a_start, a_end)
        attended_names = {p[0] for p in att["person_rows"]} | set(att["unresolved"])
        for c in data["companies"]:
            c["headcount"] = att["company_counts"].get(c["company"])
        # 表に出ていない（アポ/成約実績ゼロだが出勤打刻はある）会社も拾う
        existing = {c["company"] for c in data["companies"]}
        for co, cnt in att["company_counts"].items():
            if co not in existing:
                data["companies"].append({
                    "company": co, "apo_kakutoku": 0, "apo_seiyaku": 0, "clo_seiyaku": 0,
                    "uriage": 0, "rate": None, "headcount": cnt,
                    "apo_achiever_count": 0, "seiyaku_achiever_count": 0,
                })
        data["companies"].sort(key=lambda r: -r["apo_kakutoku"])
        data["attendance_person_rows"] = att["person_rows"]
        data["attendance_unresolved"] = att["unresolved"]
        data["total_headcount"] = sum(att["company_counts"].values())
    else:
        for c in data["companies"]:
            c["headcount"] = None
        data["attendance_person_rows"] = []
        data["attendance_unresolved"] = []
        data["total_headcount"] = None

    if prev_start is None or prev_end is None:
        prev_start, prev_end = prev_range(start, end)
    prev_data = aggregate(roster_csv, closing_csv, prev_start, prev_end)
    merge_diff(data["companies"], prev_data["companies"])
    data["prev_start"], data["prev_end"] = prev_start, prev_end
    # 獲得報告データのシートが2026/07/01より前を持たないため、前期間が7/1以前にかかる期間（月次・第1週など）は
    # 前期間の成約実績が実質ゼロになり、強化対象・取材候補（成約数ベースの判定）が正しく機能しない。
    # UIで注記を出すためのフラグ（値そのものを作り変えるのではなく、事実として空だったことを伝える）。
    data["prev_data_available"] = prev_data["totals"]["clo_seiyaku"] > 0

    for c in data["companies"]:
        c["suggested_reasons"] = suggest_reinforcement(c)
        notes = (status_notes or {}).get(c["company"], {})
        c["status_tag"] = notes.get("status_tag", "")
        c["cause"] = notes.get("cause", "")
        c["next_action"] = notes.get("next_action", "")
        # 出退勤放置アラートマスター（④・2026-07-28夜追加）: cyzen_dashboard_master.csvは期間フィルタを
        # 持たない最新スナップショットのため、どの表示期間でも同じ内訳（要対応/未打刻/正常の人数）を返す。
        if company_alert_counts:
            alert_counts = company_alert_counts.get(c["company"], {})
            c["attendance_alert_needsaction"] = alert_counts.get("要対応", 0)
            c["attendance_alert_noclockin"] = alert_counts.get("未打刻", 0)
            c["attendance_alert_ok"] = alert_counts.get("正常", 0)
        else:
            c["attendance_alert_needsaction"] = None
            c["attendance_alert_noclockin"] = None
            c["attendance_alert_ok"] = None

    data["apo_ranking"] = annotate_rankings(data["apo_ranking"], prev_data["apo_ranking"])
    data["soutiku_ranking"] = annotate_rankings(data["soutiku_ranking"], prev_data["soutiku_ranking"])
    data["closer_ranking"] = annotate_rankings(data["closer_ranking"], prev_data["closer_ranking"])

    # 出勤打刻なしで実績あり（2026-07-28調査で判明した実データの乖離。バグではなく運用上の実態）。
    # attendance_csvが無い期間ではNone扱い（未取得のだけであり「打刻なし」と混同しないようフラグ自体を立てない）。
    if attended_names is not None:
        data["apo_ranking"] = flag_attendance_mismatch(data["apo_ranking"], attended_names, count_idx=4)
        data["soutiku_ranking"] = flag_attendance_mismatch(data["soutiku_ranking"], attended_names, count_idx=4)
        data["closer_ranking"] = flag_attendance_mismatch(data["closer_ranking"], attended_names, count_idx=3)
        mismatch = []
        for r in data["apo_ranking"]:
            if r[-1]:
                mismatch.append({"name": r[1], "company": r[2], "role": "アポインター", "count": r[4]})
        for r in data["closer_ranking"]:
            if r[-1]:
                mismatch.append({"name": r[1], "company": r[2], "role": "クローザー", "count": r[3]})
        data["attendance_mismatch_people"] = mismatch
    else:
        data["apo_ranking"] = [list(r) + [False] for r in data["apo_ranking"]]
        data["soutiku_ranking"] = [list(r) + [False] for r in data["soutiku_ranking"]]
        data["closer_ranking"] = [list(r) + [False] for r in data["closer_ranking"]]
        data["attendance_mismatch_people"] = None

    # 出退勤放置アラートマスター（2026-07-28追加）: 「出勤打刻なし」を単一の注意表示にしていたのを、
    # ①稼働の実態=7月のスポット作成数 ②出退勤の打刻放置=別軸のアラート、に分けて可視化する。
    # このCSV自体が期間フィルタを持たない最新スナップショットのため、どの表示期間でも同じ値を返す
    # （alert_masterが無い場合は全員 [None,None,None,None] が付き、JS側は既存のlegacy flagにフォールバックする）。
    data["apo_ranking"] = augment_with_alert_master(data["apo_ranking"], alert_master)
    data["soutiku_ranking"] = augment_with_alert_master(data["soutiku_ranking"], alert_master)
    data["closer_ranking"] = augment_with_alert_master(data["closer_ranking"], alert_master)

    # 訪問種別（新規/再訪問）・対面率（2026-07-29追加）: --spot-csv 省略時は全て空欄扱い。
    # スポット台帳の '作成日' は 'YYYY-MM-DD' 表記のため、roster/closing用の 'YYYY/MM/DD' から変換する。
    if spot_csv:
        v_start = start.replace("/", "-")
        v_end = end.replace("/", "-")
        visits = aggregate_visits(spot_csv, v_start, v_end)
        data["visits"] = visits
        for c in data["companies"]:
            vc = visits["company"].get(c["company"])
            c["new_visit_count"] = vc["new_visit_count"] if vc else 0
            c["revisit_count"] = vc["revisit_count"] if vc else 0
            c["taimen_count"] = vc["taimen_count"] if vc else 0
            c["taimen_rate"] = vc["taimen_rate"] if vc else None
        # 表に出ていない（アポ/成約実績ゼロだがスポット実績はある）会社も拾う
        existing_co = {c["company"] for c in data["companies"]}
        for co, vc in visits["company"].items():
            if co not in existing_co and co != "（不明）":
                data["companies"].append({
                    "company": co, "apo_kakutoku": 0, "apo_seiyaku": 0, "clo_seiyaku": 0,
                    "uriage": 0, "rate": None, "headcount": None,
                    "apo_achiever_count": 0, "seiyaku_achiever_count": 0,
                    "rank": len(data["companies"]) + 1, "rank_change": None,
                    "prev_apo_kakutoku": None, "prev_clo_seiyaku": None, "prev_uriage": None, "prev_rate": None,
                    "delta_apo_kakutoku": None, "delta_apo_pct": None, "delta_clo_seiyaku": None, "delta_clo_pct": None,
                    "delta_uriage": None, "delta_uriage_pct": None, "delta_rate": None, "rank_prev": None,
                    "suggested_reasons": [], "status_tag": "", "cause": "", "next_action": "",
                    "attendance_alert_needsaction": None, "attendance_alert_noclockin": None, "attendance_alert_ok": None,
                    "new_visit_count": vc["new_visit_count"], "revisit_count": vc["revisit_count"],
                    "taimen_count": vc["taimen_count"], "taimen_rate": vc["taimen_rate"],
                })

        def _augment_person_visits(ranking_rows):
            out = []
            for r in ranking_rows:
                name = r[1]
                pv = visits["person"].get(norm_name(name))
                if pv:
                    out.append(list(r) + [pv["new_visit_count"], pv["revisit_count"], pv["taimen_count"],
                                           pv["taimen_rate"], pv["taimen_rate_new"], pv["taimen_rate_revisit"]])
                else:
                    out.append(list(r) + [0, 0, 0, None, None, None])
            return out

        data["apo_ranking"] = _augment_person_visits(data["apo_ranking"])
        data["soutiku_ranking"] = _augment_person_visits(data["soutiku_ranking"])
    else:
        data["visits"] = None
        for c in data["companies"]:
            c["new_visit_count"] = None
            c["revisit_count"] = None
            c["taimen_count"] = None
            c["taimen_rate"] = None
        data["apo_ranking"] = [list(r) + [None, None, None, None, None, None] for r in data["apo_ranking"]]
        data["soutiku_ranking"] = [list(r) + [None, None, None, None, None, None] for r in data["soutiku_ranking"]]

    # アポ獲得報告書の記載内容による傾向分析（2026-09-16追加）: --apo-report-json省略時は空。
    # ロースターCSVの'獲得日'は'YYYY/MM/DD'表記のため、レコードJSON側の'YYYY-MM-DD'に変換する。
    if apo_report_json:
        ar_start = start.replace("/", "-")
        ar_end = end.replace("/", "-")
        data["apo_report_trends"] = aggregate_apo_report_trends(apo_report_json, ar_start, ar_end)
    else:
        data["apo_report_trends"] = {"available": False, "reason": "records未取得"}

    return data


def build(roster_csv, closing_csv, start, end, out_path, attendance_csv=None, status_csv=None,
          slack_topics_json=None, outreach_json=None, ai_summary_json=None,
          targets_json=None, completion_dir=None, attendance_alert_csv=None, spot_csv=None,
          route_history_json=None, closer_shodan_dir=None,
          urgent_targets_json=None, training_json=None, shift_status_json=None,
          clockout_csv=None, shodan_json=None, tenure_json=None, company_targets_json=None,
          houjin_crm_json=None, houjin_writeback_url=None, apo_report_json=None, camp_roster_json=None,
          terakoya_json=None, newstarter_json=None, kakuho_json=None, personal_targets_json=None, terakoya_targets_json=None):
    end_dt = datetime.strptime(end, "%Y/%m/%d")
    start_dt = datetime.strptime(start, "%Y/%m/%d")
    day_start = end_dt.strftime("%Y/%m/%d")

    # 週次＝水曜〜日曜を1タームとする。weekday(): 月=0,火=1,水=2,木=3,金=4,土=5,日=6。
    # 月初を含む最初の水曜日（月初より前の日付になることもある）から7日刻みで、当日を超えない範囲で
    # ターム（第1週、第2週…）を列挙する。各タームは「水曜日始まり・終端は次の火曜前日(日曜)まで」だが、
    # 当日がターム内（進行中）ならそのタームだけ終端を当日に短縮する（他の期間と同じ「頭から今日まで」の考え方）。
    month_first_wed_dt = start_dt - timedelta(days=(start_dt.weekday() - 2) % 7)
    week_terms = []  # [(week_no, start_dt, end_dt), ...]
    w = month_first_wed_dt
    week_no = 1
    while w <= end_dt:
        term_end_dt = min(w + timedelta(days=4), end_dt)
        week_terms.append((week_no, w, term_end_dt))
        w += timedelta(days=7)
        week_no += 1

    status_notes = load_company_notes(status_csv) if status_csv else {}

    # 出退勤放置アラートマスター（省略可）: 稼働の実態=スポット作成数 / 出退勤放置=別軸アラート、を分けて出す。
    alert_master = load_attendance_alert_master(attendance_alert_csv) if attendance_alert_csv else None
    # ④ 企業別タブの出退勤状態内訳列（要対応/未打刻/正常）用: 氏名→会社名解決を介した会社別集計。
    # alert_master同様スナップショットのため期間に関わらず同じ値になる。
    company_alert_counts = company_attendance_alert_counts(alert_master) if alert_master else {}

    # 日次の日付ピッカー用: 当月1日〜当日に加え、カスタム期間ピッカー（buildCustomRangeData、JS側）が
    # 月をまたいだ範囲を選べるよう、過去DAILY_LOOKBACK_MONTHSヶ月分もさかのぼって日次集計する
    # （2026-08-03・パートナー推進課から「7月分の通しの情報がカスタム期間/月次で見れない」との指摘を受けて追加）。
    # roster/closingは元々全期間データを持つため件数自体は過去月も正しく出るが、attendance_csv/spot_csvに
    # その月のデータが無ければ稼働人員数・対面率はその日だけ空欄になる（存在しないものを捏造しない）。
    # 6ヶ月全部を日次展開すると計算コストが大きい割に大半の月はattendance/spotデータが無く実利が薄いため、
    # 当月＋前月の2ヶ月分に絞る（必要になれば増やせる）。
    DAILY_LOOKBACK_MONTHS = 2
    daily_start_dt = start_dt.replace(day=1)
    for _ in range(DAILY_LOOKBACK_MONTHS - 1):
        daily_start_dt = (daily_start_dt - timedelta(days=1)).replace(day=1)

    daily_periods = {}
    d = daily_start_dt
    while d <= end_dt:
        ds = d.strftime("%Y/%m/%d")
        daily_periods[ds] = _period_data(roster_csv, closing_csv, ds, ds, attendance_csv, status_notes,
                                          alert_master=alert_master, company_alert_counts=company_alert_counts,
                                          spot_csv=spot_csv, closer_shodan_dir=closer_shodan_dir,
                                          apo_report_json=apo_report_json)
        d += timedelta(days=1)

    # 週次ピッカー用: 各タームを個別に集計（前週比較は同日数の直前期間ではなく、正確に7日前の同タームと比較）
    weekly_periods = {}
    weekly_period_list = []  # [{key, label, start, end}, ...] 新しい週が先頭に来るようJS側で並び替える
    for week_no, w_start_dt, w_end_dt in week_terms:
        key = w_start_dt.strftime("%Y/%m/%d")
        prev_w_start = (w_start_dt - timedelta(days=7)).strftime("%Y/%m/%d")
        prev_w_end = (w_end_dt - timedelta(days=7)).strftime("%Y/%m/%d")
        weekly_periods[key] = _period_data(roster_csv, closing_csv, key, w_end_dt.strftime("%Y/%m/%d"),
                                            attendance_csv, status_notes,
                                            prev_start=prev_w_start, prev_end=prev_w_end,
                                            alert_master=alert_master, company_alert_counts=company_alert_counts,
                                            spot_csv=spot_csv, closer_shodan_dir=closer_shodan_dir,
                                            apo_report_json=apo_report_json)
        weekly_period_list.append({
            "key": key, "start": key, "end": w_end_dt.strftime("%Y/%m/%d"),
            "label": f"第{week_no}週 ({w_start_dt.strftime('%m/%d')}〜{w_end_dt.strftime('%m/%d')})",
        })

    latest_week_key = weekly_period_list[-1]["key"]
    week_start, week_end = weekly_period_list[-1]["start"], weekly_period_list[-1]["end"]

    # 月次ピッカー用（2026-08-02追加）: 「月次」が常に当月だけを指す仕様だと、月が変わった瞬間に前月の
    # 実績が見れなくなる（パートナー推進課からの指摘）。過去数ヶ月分を個別に集計し、月次タブでも
    # 日次/週次と同じように過去の月を選べるようにする。
    # 2026-08-03更新: 稼働人員数・スポット関連は、attendance_csv/spot_csvに過去月のデータが含まれていれば
    # （複数月をまたいで出力したCSVを渡していれば）過去月でも表示される――is_currentによる無条件封鎖はやめた
    # （aggregate_attendance/aggregate_visits は渡されたCSVを start/end で内部フィルタするだけなので、
    # 該当月の行が無ければ結果が0/空になるだけで、存在しないデータを捏造することにはならない）。
    # 出退勤放置アラート（alert_master）・運用列（status_notes）は「今この瞬間の状態」を表す一時スナップショットで
    # 過去月という概念自体がそぐわないため、これらは引き続き当月のみに限定する。
    # 前期間比は明示指定せず、既存の月次と同じ prev_range() の「同日数の直前期間」ルールに任せる。
    MONTHLY_LOOKBACK = 6
    monthly_periods = {}
    monthly_period_list = []
    months = []
    cursor = start_dt.replace(day=1)
    for _ in range(MONTHLY_LOOKBACK):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    months.reverse()
    for m_start_dt in months:
        is_current = (m_start_dt.year == end_dt.year and m_start_dt.month == end_dt.month)
        if is_current:
            m_end_dt = end_dt
        else:
            next_month_first = (m_start_dt.replace(day=28) + timedelta(days=4)).replace(day=1)
            m_end_dt = next_month_first - timedelta(days=1)
        key = m_start_dt.strftime("%Y/%m")
        m_start = m_start_dt.strftime("%Y/%m/%d")
        m_end = m_end_dt.strftime("%Y/%m/%d")
        monthly_periods[key] = _period_data(
            roster_csv, closing_csv, m_start, m_end,
            attendance_csv, status_notes if is_current else {},
            alert_master=alert_master if is_current else None,
            company_alert_counts=company_alert_counts if is_current else None,
            spot_csv=spot_csv,
            closer_shodan_dir=closer_shodan_dir,
            apo_report_json=apo_report_json,
        )
        monthly_period_list.append({
            "key": key, "start": m_start, "end": m_end,
            "label": m_start_dt.strftime("%Y年%m月") + ("（進行中）" if is_current else ""),
        })
    latest_month_key = monthly_period_list[-1]["key"]

    # 完工数（責任者会議資料フォーマット用）: 月次合計・週次内訳・日次累積（月内推移グラフ用）。
    # --completion-dir 省略時は全て空（"available": False）にして、UI側で欄を空欄表示する。
    if completion_dir and os.path.isdir(completion_dir):
        completion_month = aggregate_completion(completion_dir, start, end)
        completion_month["available"] = True
        completion_weekly = {}
        for week_no, w_start_dt, w_end_dt in week_terms:
            key = w_start_dt.strftime("%Y/%m/%d")
            completion_weekly[key] = aggregate_completion(
                completion_dir, key, w_end_dt.strftime("%Y/%m/%d"))
        # 2026-08-04: 責任者会議タブのカスタム期間ピッカー（completionForRange()、JS側）が前月にも
        # またがれるよう、daily_periodsと同じ当月＋前月（daily_start_dt）まで遡って日次累積を持たせる。
        # 差分計算にしか使わないため月境界でリセットする必要はなく、単純に連続で積み上げてよい。
        completion_daily_cum = []
        d = daily_start_dt
        running_count = running_uriage = 0
        while d <= end_dt:
            ds = d.strftime("%Y/%m/%d")
            day_agg = aggregate_completion(completion_dir, ds, ds)
            running_count += day_agg["count"]
            running_uriage += day_agg["uriage"]
            completion_daily_cum.append({"date": ds, "count": running_count, "uriage": running_uriage})
            d += timedelta(days=1)
        completion = {"available": True, "month": completion_month,
                      "weekly": completion_weekly, "daily_cumulative": completion_daily_cum}
    else:
        completion = {"available": False, "month": None, "weekly": {}, "daily_cumulative": []}

    # 曜日×時間帯ヒートマップ（アポ獲得件数）。ロースターCSVに時刻列が無ければ available=False。
    # 2026-09-16: ロースター側が恒常的にavailable=Falseだったため、アポ獲得報告書の「訪問時の対面時刻」
    # （--apo-report-json）が取得できていればそちらにフォールバックする。
    dow_hour = aggregate_dow_hour(roster_csv, start, end)
    if not dow_hour.get("available") and apo_report_json:
        ar_start = start.replace("/", "-")
        ar_end = end.replace("/", "-")
        fallback = aggregate_apo_report_trends(apo_report_json, ar_start, ar_end)
        if fallback.get("available"):
            dow_hour = {**fallback, "reason": "アポ獲得報告書の対面時刻ベース（ロースターに時刻列が無いため代替）"}

    # 責任者会議フォーマットの目標値デフォルト（targets.json）。ユーザーがUIで編集した値は
    # localStorageに保存され、そちらが優先される（JS側の実装。ここではデフォルト値のみ埋め込む）。
    targets_default = None
    if targets_json and os.path.exists(targets_json):
        with open(targets_json, encoding="utf-8") as f:
            targets_default = json.load(f)

    periods = {
        "day": daily_periods[day_start],
        "week": weekly_periods[latest_week_key],
        "month": _period_data(roster_csv, closing_csv, start, end, attendance_csv, status_notes,
                               alert_master=alert_master, company_alert_counts=company_alert_counts,
                               spot_csv=spot_csv, closer_shodan_dir=closer_shodan_dir,
                               apo_report_json=apo_report_json),
    }

    slack_topics = []
    if slack_topics_json and os.path.exists(slack_topics_json):
        with open(slack_topics_json, encoding="utf-8") as f:
            slack_topics = json.load(f)

    outreach = None
    if outreach_json and os.path.exists(outreach_json):
        with open(outreach_json, encoding="utf-8") as f:
            outreach = json.load(f)

    houjin_crm = None
    if houjin_crm_json and os.path.exists(houjin_crm_json):
        with open(houjin_crm_json, encoding="utf-8") as f:
            houjin_crm = json.load(f)

    # 行動分析タブ用（Cyzen行動履歴の日別・担当者別集計＝build_route_history.pyの出力）。
    # 表示期間（日次/週次/月次）とは連動しない独立ビュー（開拓先パートナータブと同じ設計）で、
    # 蓄積済みの全日付をそのまま埋め込み、タブ内の日付ピッカーで選ばせる。
    route_history = {}
    if route_history_json and os.path.exists(route_history_json):
        with open(route_history_json, encoding="utf-8") as f:
            route_history = json.load(f)

    # 傾向分析タブ用（2026-08-02追加）: 月初土日の月次比較・エリア×時間帯のアポ獲得傾向・好成績者の動き方傾向。
    # いずれも表示期間（日次/週次/月次）とは連動しない独立集計（開拓先パートナー・行動分析タブと同じ設計）。
    trend = _trend_analysis(roster_csv, closing_csv, route_history, end_dt, apo_report_json=apo_report_json)

    # 月末着地予測（2026-09-21追加）。従来の単純日割り（JS側でactual/elapsed*total）を置き換える。
    # モデルの詳細と検証結果は build_forecast.py のdocstringを参照。
    # 失敗してもダッシュボード全体は止めない（タイルが「データ未取得」表示になるだけ）。
    try:
        # 記録は定期更新（ci_refresh.py が FORECAST_WRITE_LEDGER=1 を設定）のときだけ書く。
        forecast = build_forecast(roster_csv, closing_csv, attendance_csv, end, shodan_json=shodan_json,
                                  write_ledger=os.environ.get("FORECAST_WRITE_LEDGER") == "1")
    except Exception as e:  # noqa: BLE001
        print(f"[forecast] 着地予測の算出に失敗しました: {e}", file=sys.stderr)
        forecast = {"metrics": {}, "error": str(e)}
    # 会社別の月末見込み（Canvasの着地予想が使う・合計は全体の見込みに一致）。失敗しても全体は止めない。
    try:
        _fy, _fm, _fd = (int(x) for x in end.split("/"))
        if forecast.get("metrics") and periods["month"]["start"] == f"{_fy}/{_fm:02d}/01":
            _py, _pm = _prev_months(_fy, _fm, 1)[0]
            _prev = aggregate(roster_csv, closing_csv, f"{_py}/{_pm:02d}/01", f"{_py}/{_pm:02d}/{_days_in(_py, _pm):02d}")
            forecast["companies"] = build_company_forecast(periods["month"]["companies"], _prev["companies"],
                                                           forecast, _fy, _fm, _fd)
    except Exception as e:  # noqa: BLE001
        print(f"[forecast] 会社別の着地予測の算出に失敗しました: {e}", file=sys.stderr)

    # 山中湖合宿（2026/09/14）前後比較（2026-09-22追加）。--camp-roster-json省略時は空。
    if camp_roster_json and os.path.exists(camp_roster_json):
        try:
            camp_analysis = build_camp_analysis(roster_csv, closing_csv, camp_roster_json, end)
            camp_analysis["available"] = True
        except Exception as e:  # noqa: BLE001
            print(f"[camp] 合宿分析の算出に失敗しました: {e}", file=sys.stderr)
            camp_analysis = {"available": False, "error": str(e)}
    else:
        camp_analysis = {"available": False}

    # FF寺子屋（隔週アポインター向け研修）累計参加者の月次実績推移（2026-09-24追加）。
    # --terakoya-json省略時は空（寺子屋参加者タブが空になる）。
    if terakoya_json and os.path.exists(terakoya_json):
        try:
            terakoya_analysis = build_terakoya_analysis(roster_csv, closing_csv, terakoya_json, end)
        except Exception as e:  # noqa: BLE001
            print(f"[terakoya] 寺子屋参加者分析の算出に失敗しました: {e}", file=sys.stderr)
            terakoya_analysis = {"members": []}
    else:
        terakoya_analysis = {"members": []}

    # 新規・増員者の立ち上がり（2026-10-11追加）。--newstarter-json省略時は空（タブに「未取得」と出る）。
    newstarter_data = {}
    if newstarter_json and os.path.exists(newstarter_json):
        try:
            with open(newstarter_json, encoding="utf-8") as _f:
                newstarter_data = json.load(_f)
        except Exception as e:  # noqa: BLE001
            print(f"[newstarter] 新規・増員者データの読込に失敗しました: {e}", file=sys.stderr)

    # 通過案件（kintone「アポ後確」完了×Cyzenスポット）。担当者の詳細画面で使う（2026-11-06追加）。
    kakuho_data = {"cases": [], "generated": "", "since": ""}
    if kakuho_json and os.path.exists(kakuho_json):
        try:
            with open(kakuho_json, encoding="utf-8") as _f:
                kakuho_data = json.load(_f)
        except Exception as e:  # noqa: BLE001
            print(f"[kakuho] 通過案件データの読込に失敗しました: {e}", file=sys.stderr)

    ai_summary = None
    if ai_summary_json and os.path.exists(ai_summary_json):
        with open(ai_summary_json, encoding="utf-8") as f:
            ai_summary = json.load(f)

    # 役員会（SH役職者定例）で正式決定した急落・下降ターゲット一覧（2026-08-04追加）。表示期間とは
    # 連動しない独立ビュー（開拓先パートナー・行動分析タブと同じ設計）。個人別ランキングにバッジ表示する。
    urgent_targets = {"targets": []}
    if urgent_targets_json and os.path.exists(urgent_targets_json):
        with open(urgent_targets_json, encoding="utf-8") as f:
            urgent_targets = json.load(f)

    # 研修参加者名簿（2026-08-04追加）。研修前後のアポ数・行動量モニタリングに使う。
    training = {"trainings": []}
    if training_json and os.path.exists(training_json):
        with open(training_json, encoding="utf-8") as f:
            training = json.load(f)

    # 在籍期間データ（2026-08-31追加・build_tenure_api.pyの出力）。Cyzen連携API /users の
    # created_at（アカウント作成日時）を登録日の代理指標として使う。クローザー昇格日に相当する
    # フィールドはCyzen側に無いため未搭載（2026/8/31の辻さん×小宮山さん打ち合わせで要望が出たが、
    # 今回は「新人(3ヶ月以内)/中堅/ベテラン」の区分のみ実装）。
    tenure = {"people": {}, "new_hire_days": None, "mid_days": None}
    if tenure_json and os.path.exists(tenure_json):
        with open(tenure_json, encoding="utf-8") as f:
            tenure = json.load(f)

    # 辻さん向けレポート（2026-09-15追加）: 毎週月曜に手動送付していた実績CSV7点セットを
    # ダッシュボードに統合し、送付作業を不要にする。表示期間ピッカーとは連動しない独立ビュー
    # （開拓先パートナー・行動分析タブと同じ設計）。期間は「直近の完了済み月〜日週」に固定
    # （今日がどの曜日でも、直近に終わった月曜〜日曜の週を指す）。
    this_monday = end_dt - timedelta(days=end_dt.weekday())
    tsuji_week_start = this_monday - timedelta(days=7)
    tsuji_week_end = this_monday - timedelta(days=1)
    tsuji_start_s = tsuji_week_start.strftime("%Y-%m-%d")
    tsuji_end_s = tsuji_week_end.strftime("%Y-%m-%d")

    tsuji_weekly = {"start": tsuji_start_s, "end": tsuji_end_s, "company": [], "apo": [],
                     "closer": [], "hc3": [], "hc": [], "unworked": []}
    tsuji_crosstab = []
    if attendance_csv and spot_csv:
        try:
            exec_result = build_exec_weekly_raw(
                roster_csv, closing_csv, tsuji_start_s, tsuji_end_s,
                attendance_csv, spot_csv, route_history_json)
            tsuji_weekly.update({
                "start": tsuji_start_s, "end": tsuji_end_s,
                "company": exec_result["company"], "apo": exec_result["apo"],
                "closer": exec_result["closer"], "hc3": exec_result["hc3"],
                "hc": exec_result["hc"], "unworked": exec_result["unworked"],
            })
        except Exception as e:
            tsuji_weekly["error"] = str(e)
        try:
            tsuji_crosstab = build_workrate_crosstab_raw(
                roster_csv, closing_csv, tsuji_start_s, tsuji_end_s, route_history_json)
        except Exception as e:
            tsuji_crosstab = []

    # ファネル月次推移（2026-09-15追加・辻さんの月次経営会議資料と同じ「アポ数→商談数→成約数→完工数」）。
    # hamakomi数値まとめGoogleシートの内容を静的JSONとして事前生成したもの（build_dashboard.py実行時に
    # 都度Sheets APIを叩くのではなく、日次更新フロー側でシートを更新した後にこのJSONも書き出す運用）。
    funnel_monthly = {"months": [], "note": ""}
    funnel_monthly_json_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                             "data", "funnel_monthly.json")
    if os.path.exists(funnel_monthly_json_path):
        with open(funnel_monthly_json_path, encoding="utf-8") as f:
            funnel_monthly = json.load(f)

    # 企業別の月次目標値（2026-08-31追加）。2026/8/31の打ち合わせで「パートナー企業単位でまず実装」と
    # 合意。実際の目標値は各パートナーから9月分を回収中（未回収の会社はnullのまま＝「未設定」表示）。
    # data/company_targets.json は人手で編集するファイル（CIが自動生成するものではない）。
    company_targets_default = {}
    if company_targets_json and os.path.exists(company_targets_json):
        with open(company_targets_json, encoding="utf-8") as f:
            company_targets_default = json.load(f)
    # 2026-10-05: "_locked_month"（例 "2026-10"）が入っていて、それがビルド時点(JST)の当月と一致する間は
    # 目標値フォームを読み取り専用にする（月替わりで自動的に解除）。JSには会社別目標だけを渡す。
    _locked_month = company_targets_default.pop("_locked_month", None)
    # 2026-10-05: 過去月の目標（{"YYYY/MM": {会社名: {...}}}）。月次ピッカーでその月を選んだとき、
    # 当月ではなくその月の目標で進捗率を出すために使う。
    company_targets_by_month = company_targets_default.pop("_by_month", {})
    overall_targets = company_targets_default.pop("_overall", {})
    _now_month = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m")
    company_targets_lock = {"locked": bool(_locked_month) and _locked_month == _now_month,
                            "month": _locked_month or ""}

    personal_targets = {}
    if personal_targets_json and os.path.exists(personal_targets_json):
        with open(personal_targets_json, encoding="utf-8") as f:
            personal_targets = json.load(f)

    # 寺子屋対象者（11月判定）。今月の生産性は画面側で月累計から計算する。
    terakoya_targets = {}
    if terakoya_targets_json and os.path.exists(terakoya_targets_json):
        with open(terakoya_targets_json, encoding="utf-8") as f:
            terakoya_targets = json.load(f)

    # パートナーごとのシフト提出状況（2026-08-09追加・build_shift_status.pyの出力）。
    # 表示期間とは連動しない独立スナップショット（開拓先パートナー・行動分析タブと同じ設計）。
    shift_status = None
    if shift_status_json and os.path.exists(shift_status_json):
        with open(shift_status_json, encoding="utf-8") as f:
            shift_status = json.load(f)

    # 商談パイプライン（2026-08-17追加・Cyzen連携API /schedules）。表示期間とは連動しない独立
    # スナップショット。build_shodan_api.pyの出力(cyzen_shodan.json)をそのまま読む。
    shodan_pipeline = None
    if shodan_json and os.path.exists(shodan_json):
        with open(shodan_json, encoding="utf-8") as f:
            sj = json.load(f)
        shodan_pipeline = {
            "generated": sj.get("generated"), "period": sj.get("period"),
            "totals": sj.get("totals", {}), "mappedNames": sj.get("mappedNames"),
            "report_gap": sj.get("report_gap"),
        }

    # 下落メンバー検知（2026-08-10追加・小宮山さんKPIオーナータスク「8月も続けて数値が落ちている人の
    # 抽出」「寺子屋対象者の抽出と要因分析」）。build_declining_performers.pyのロジックをそのまま
    # 毎日のダッシュボード生成に組み込み、日次で自動検知されるようにする。
    # 基準期間＝当月の前月まるごと、比較期間＝直近週（他タブと同じ週次ターム・week_start〜week_end）。
    baseline_end_dt = start_dt.replace(day=1) - timedelta(days=1)
    baseline_start_dt = baseline_end_dt.replace(day=1)
    declining_performers = []
    if attendance_csv and clockout_csv and route_history_json:
        try:
            declining_performers = build_declining_performers(
                roster_csv, closing_csv, attendance_csv, clockout_csv, route_history_json,
                baseline_start_dt.strftime("%Y/%m/%d"), baseline_end_dt.strftime("%Y/%m/%d"),
                week_start, week_end, min_july_weekly_apo=1.0, decline_ratio=0.5)
        except Exception as e:
            print(f"[warn] 下落メンバー検知に失敗: {e}", file=sys.stderr)
            declining_performers = []

    config_for_js = {
        "diff_drop_pct": config.DIFF_HIGHLIGHT_DROP_PCT,
        "diff_rise_pct": config.DIFF_HIGHLIGHT_RISE_PCT,
        "rate_drop_pt": config.RATE_DROP_PT,
        "rate_baseline_pct": config.RATE_BASELINE_PCT,
    }

    # GitHub Actionsのランナーはシステム時刻がUTCのため、datetime.now()をそのまま使うと
    # 「最終更新」表示が9時間ズレる。常にJSTへ明示変換する(2026-08-20・CI対応)。
    updated_label = (datetime.utcnow() + timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")

    attendance_alert_for_js = None
    if alert_master:
        attendance_alert_for_js = {
            "total": alert_master["total"],
            "spot_active_count": alert_master["spot_active_count"],
            "spot_active_rate": alert_master["spot_active_rate"],
            # ① 稼働人員数（ルート自動記録あり）: cyzen_dashboard_master.csvの「ルート自動記録」列>0の人数。
            "route_active_count": alert_master["route_active_count"],
            "route_active_rate": alert_master["route_active_rate"],
            # ③ KPIタイルのドリルダウン用: 会社別の要対応/未打刻/正常人数・個人別記録一式を埋め込む
            # （143名程度の小さいマスターなので、そのまま埋め込んで良い）。
            "company_counts": company_alert_counts,
            "records": [
                {"name": r["name"], "company": resolve_company(r["name"]) or "（不明）",
                 "alert": r["alert"], "spot_count": r["spot_count"], "route_count": r["route_count"],
                 "last_in": r["last_in"], "last_out": r["last_out"], "note": r["note"],
                 "attendance_status": r["attendance_status"],
                 "report_kind": r.get("report_kind", ""), "last_report": r.get("last_report", ""),
                 "report_mismatch": r.get("report_mismatch", False),
                 "chronic_days": r.get("chronic_days", 0), "chronic_stuck": r.get("chronic_stuck", False)}
                for r in alert_master["records"]
            ],
            "report_mismatch_count": sum(1 for r in alert_master["records"] if r.get("report_mismatch")),
            "chronic_stuck_count": sum(1 for r in alert_master["records"] if r.get("chronic_stuck")),
            "by_alert": alert_master["by_alert"],
        }

    html_out = TEMPLATE
    html_out = html_out.replace("__UPDATED__", html.escape(updated_label))
    html_out = html_out.replace("__PERIODS_JSON__", json.dumps(periods, ensure_ascii=False))
    html_out = html_out.replace("__DAILY_PERIODS_JSON__", json.dumps(daily_periods, ensure_ascii=False))
    html_out = html_out.replace("__WEEKLY_PERIODS_JSON__", json.dumps(weekly_periods, ensure_ascii=False))
    html_out = html_out.replace("__WEEKLY_PERIOD_LIST_JSON__", json.dumps(weekly_period_list, ensure_ascii=False))
    html_out = html_out.replace("__MONTHLY_PERIODS_JSON__", json.dumps(monthly_periods, ensure_ascii=False))
    html_out = html_out.replace("__MONTHLY_PERIOD_LIST_JSON__", json.dumps(monthly_period_list, ensure_ascii=False))
    html_out = html_out.replace("__TREND_JSON__", json.dumps(trend, ensure_ascii=False))
    html_out = html_out.replace("__FORECAST_JSON__", json.dumps(forecast, ensure_ascii=False))
    html_out = html_out.replace("__CAMP_ANALYSIS_JSON__", json.dumps(camp_analysis, ensure_ascii=False))
    html_out = html_out.replace("__TERAKOYA_ANALYSIS_JSON__", json.dumps(terakoya_analysis, ensure_ascii=False))
    html_out = html_out.replace("__NEWSTARTER_JSON__", json.dumps(newstarter_data, ensure_ascii=False, separators=(",", ":")))
    html_out = html_out.replace("__KAKUHO_JSON__", json.dumps(kakuho_data, ensure_ascii=False, separators=(",", ":")))
    # Cyzen入力精度スコア（週次・build_input_accuracy.pyが生成）。無い/壊れていれば空で、カードは非表示になる。
    input_accuracy = {}
    _here = os.path.dirname(os.path.abspath(__file__))
    for _p in (os.path.join(_here, "data", "input_accuracy.json"), os.path.join(_here, "..", "data", "input_accuracy.json"),
               "/Users/fitfounderkomiyamakyousuke/Documents/partner-dashboard-deploy/automation/data/input_accuracy.json"):
        try:
            with open(_p, encoding="utf-8") as _f:
                input_accuracy = json.load(_f)
            break
        except Exception:
            continue
    html_out = html_out.replace("__INPUT_ACCURACY_JSON__", json.dumps(input_accuracy, ensure_ascii=False))
    html_out = html_out.replace("__CONFIG_JSON__", json.dumps(config_for_js, ensure_ascii=False))
    html_out = html_out.replace("__SLACK_TOPICS_JSON__", json.dumps(slack_topics, ensure_ascii=False))
    html_out = html_out.replace("__OUTREACH_JSON__", json.dumps(outreach, ensure_ascii=False))
    html_out = html_out.replace("__HOUJIN_CRM_JSON__", json.dumps(houjin_crm, ensure_ascii=False))
    html_out = html_out.replace("__HOUJIN_WRITEBACK_URL_JSON__", json.dumps(houjin_writeback_url or ""))
    html_out = html_out.replace("__ROUTE_HISTORY_JSON__", json.dumps(route_history, ensure_ascii=False, separators=(",", ":")))
    html_out = html_out.replace("__AI_SUMMARY_JSON__", json.dumps(ai_summary, ensure_ascii=False))
    html_out = html_out.replace("__COMPLETION_JSON__", json.dumps(completion, ensure_ascii=False))
    html_out = html_out.replace("__URGENT_TARGETS_JSON__", json.dumps(urgent_targets, ensure_ascii=False))
    html_out = html_out.replace("__TRAINING_JSON__", json.dumps(training, ensure_ascii=False))
    html_out = html_out.replace("__DOWHOUR_JSON__", json.dumps(dow_hour, ensure_ascii=False))
    html_out = html_out.replace("__TARGETS_DEFAULT_JSON__", json.dumps(targets_default, ensure_ascii=False))
    html_out = html_out.replace("__ATTENDANCE_ALERT_JSON__", json.dumps(attendance_alert_for_js, ensure_ascii=False))
    html_out = html_out.replace("__SHIFT_STATUS_JSON__", json.dumps(shift_status, ensure_ascii=False))
    html_out = html_out.replace("__SHODAN_JSON__", json.dumps(shodan_pipeline, ensure_ascii=False))
    html_out = html_out.replace("__DECLINING_JSON__", json.dumps(
        {"baseline_start": baseline_start_dt.strftime("%Y-%m-%d"), "baseline_end": baseline_end_dt.strftime("%Y-%m-%d"),
         "recent_start": week_start.replace("/", "-"), "recent_end": week_end.replace("/", "-"),
         "rows": declining_performers}, ensure_ascii=False))
    html_out = html_out.replace("__TENURE_JSON__", json.dumps(tenure, ensure_ascii=False))
    html_out = html_out.replace("__TSUJI_WEEKLY_JSON__", json.dumps(tsuji_weekly, ensure_ascii=False))
    html_out = html_out.replace("__TSUJI_CROSSTAB_JSON__", json.dumps(tsuji_crosstab, ensure_ascii=False))
    html_out = html_out.replace("__FUNNEL_MONTHLY_JSON__", json.dumps(funnel_monthly, ensure_ascii=False))
    html_out = html_out.replace("__COMPANY_TARGETS_JSON__", json.dumps(company_targets_default, ensure_ascii=False))
    html_out = html_out.replace("__COMPANY_TARGETS_LOCK__", json.dumps(company_targets_lock))
    html_out = html_out.replace("__OVERALL_TARGETS__", json.dumps(overall_targets, ensure_ascii=False))
    html_out = html_out.replace("__COMPANY_TARGETS_BY_MONTH__", json.dumps(company_targets_by_month, ensure_ascii=False))
    html_out = html_out.replace("__PERSONAL_TARGETS_JSON__",
                                json.dumps(personal_targets, ensure_ascii=False).replace("<", r"\u003c"))
    html_out = html_out.replace("__TERAKOYA_TARGETS_JSON__",
                                json.dumps(terakoya_targets, ensure_ascii=False).replace("<", r"\u003c"))

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_out)

    month_data = periods["month"]
    tot = month_data["totals"]
    rate = round(tot["clo_seiyaku"] / tot["apo_kakutoku"] * 100, 1) if tot["apo_kakutoku"] else 0
    reinforcement_candidates = [c["company"] for c in month_data["companies"] if c["suggested_reasons"]]
    interview_candidates = {
        "apo": [r[1] for r in month_data["apo_ranking"] if r[5]],
        "closer": [r[1] for r in month_data["closer_ranking"] if r[5]],
    }
    person_reinforcement_candidates = {
        "apo": [r[1] for r in month_data["apo_ranking"] if r[6]],
        "closer": [r[1] for r in month_data["closer_ranking"] if r[6]],
    }
    summary = {
        "period": [start, end], "out_path": out_path, "totals": tot, "rate": rate,
        "n_companies": len(month_data["companies"]), "n_apo_people": len(month_data["apo_ranking"]),
        "n_closers": len(month_data["closer_ranking"]), "n_soutiku": len(month_data["soutiku_ranking"]),
        "unresolved_apo": month_data["unresolved_apo"], "unresolved_clo": month_data["unresolved_clo"],
        "name_alerts": month_data["name_alerts"],
        "total_headcount": month_data["total_headcount"],
        "attendance_unresolved": month_data["attendance_unresolved"],
        "reinforcement_candidates": reinforcement_candidates,
        "interview_candidates": interview_candidates,
        "person_reinforcement_candidates": person_reinforcement_candidates,
        "week_range": [week_start, week_end],
        "n_slack_topics": len(slack_topics),
        "outreach_summary": outreach["summary"] if outreach else None,
        "roster_csv": roster_csv, "closing_csv": closing_csv, "attendance_csv": attendance_csv,
        "status_csv": status_csv, "slack_topics_json": slack_topics_json, "outreach_json": outreach_json,
        "completion": completion["month"] if completion["available"] else None,
        "dow_hour_available": dow_hour["available"],
        "forecast": {k: {"forecast": v.get("forecast"), "verified": v.get("verified")}
                     for k, v in (forecast.get("metrics") or {}).items() if v.get("available")},
        "targets_json": targets_json,
        "attendance_alert_csv": attendance_alert_csv,
        "attendance_alert_summary": attendance_alert_for_js,
        "spot_csv": spot_csv,
        "visits": month_data.get("visits"),
        "route_history_json": route_history_json,
        "route_history_dates": len(route_history),
    }
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--downloads", default=os.path.expanduser("~/Downloads"))
    ap.add_argument("--roster-csv", default=None)
    ap.add_argument("--closing-csv", default=None)
    ap.add_argument("--attendance-csv", default=None,
                     help="Cyzen「報告閲覧」出勤報告のエクスポート（zipまたはcsv）。省略時は稼働人員数を出さない")
    ap.add_argument("--status-csv", default=None,
                     help="運用列（状態タグ/主因/次アクション）管理用Google SheetのCSVエクスポート。省略時は空欄で運用開始")
    ap.add_argument("--slack-topics-json", default=None,
                     help="Slack定性トピックス抽出結果のJSON（data/slack_topics.json）。省略時はSlackセクションが空になる")
    ap.add_argument("--outreach-json", default=None,
                     help="partner-outreachスキルのNotion CRMスナップショットJSON（data/outreach_candidates.json）。省略時は開拓先パートナータブが空になる")
    ap.add_argument("--ai-summary-json", default=None,
                     help="日次自動生成のAI分析サマリーJSON（data/ai_summary.json）。省略時はAI分析欄が空になる")
    ap.add_argument("--targets-json", default=None,
                     help="責任者会議フォーマットの月間目標デフォルト値JSON（data/targets.json）。省略時は目標欄が空欄になる")
    ap.add_argument("--completion-dir", default=None,
                     help="完工数実データCSV群のディレクトリ（data/completion_2607等）。省略時は完工数関連セクションが空になる")
    ap.add_argument("--attendance-alert-csv", default=None,
                     help="出退勤放置アラートのマスターCSV（data/cyzen_dashboard_master.csv）。"
                          "省略時は稼働人員数(スポット作成)・出退勤放置アラート関連の表示が全て空欄・非表示になる")
    ap.add_argument("--spot-csv", default=None,
                     help="スポット台帳CSV（cp932・例: data/spot_YYYYMMDD/spot_*.csv）。"
                          "省略時は訪問種別(新規/再訪問)・対面数・対面率関連の表示が全て空欄になる")
    ap.add_argument("--route-history-json", default=None,
                     help="Cyzen行動履歴の日別・担当者別集計JSON（data/route_history.json・build_route_history.pyの出力）。"
                          "省略時は行動分析タブが空になる")
    ap.add_argument("--closer-shodan-dir", default=None,
                     help="report-v2で報告書=クローザー：獲得（成約）/提案中/敗戦を複数選択エクスポートしたzipの展開先"
                          "（data/closer_shodan/・list_クローザー：*.csvの3ファイル）。"
                          "直販メンバータブのクローザー商談数（Cyzen報告書基準）に使う。省略時は「—」表示")
    ap.add_argument("--urgent-targets-json", default=None,
                     help="役員会（SH役職者定例）で正式決定した急落・下降ターゲット一覧JSON"
                          "（data/urgent_decline_targets.json）。省略時は🎯ターゲットバッジが非表示")
    ap.add_argument("--training-json", default=None,
                     help="研修参加者名簿JSON（data/training_participants.json）。"
                          "省略時は研修効果モニタリングが空になる")
    ap.add_argument("--shift-status-json", default=None,
                     help="パートナーごとのシフト提出状況JSON（data/shift_status.json・build_shift_status.pyの出力）。"
                          "省略時はシフト提出状況セクションが非表示")
    ap.add_argument("--shodan-json", default=None,
                     help="商談パイプラインJSON（build_shodan_api.pyの出力）。省略時は商談パイプラインセクションが非表示")
    ap.add_argument("--clockout-csv", default=None,
                     help="Cyzen「報告閲覧」勤務終了報告のマージ済みCSV（data/clockout_merged.csv）。"
                          "省略時は下落メンバータブが空になる")
    ap.add_argument("--tenure-json", default=None,
                     help="在籍期間データJSON（data/tenure.json・build_tenure_api.pyの出力）。"
                          "省略時は在籍区分列・傾向分析タブの在籍期間セクションが空になる")
    ap.add_argument("--company-targets-json", default=None,
                     help="企業別の月次目標値JSON（data/company_targets.json・人手で編集）。"
                          "省略時は企業別タブの目標/達成率列が「未設定」表示になる")
    ap.add_argument("--personal-targets-json", default=None,
                     help="個人別の月次目標値JSON（data/personal_targets.json）。"
                          "省略・ファイルなしの場合は個人KPIタブに未設定と表示する")
    ap.add_argument("--terakoya-targets-json", default=None,
                     help="寺子屋対象者JSON（data/terakoya_targets.json）。"
                          "省略・ファイルなしの場合は個人KPIタブの寺子屋対象者セクションを非表示にする")
    ap.add_argument("--houjin-crm-json", default=None,
                     help="法人開拓・折衝ログの集計JSON（data/houjin_crm.json・build_houjin_crm.pyの出力）。"
                          "省略時は開拓先パートナータブの接触ログセクションが空になる")
    ap.add_argument("--houjin-writeback-url", default=None,
                     help="折衝ログの「対応済」チェックをダッシュボードから書き込むためのApps Script "
                          "WebアプリURL。省略時はチェック操作が無効になる（表示のみ）")
    ap.add_argument("--apo-report-json", default=None,
                     help="アポ獲得報告書の記載内容レコード（data/apo_report_records.json・"
                          "build_apo_report_content_api.pyの出力）。省略時は傾向分析タブの"
                          "アポ獲得報告書セクションが空になる")
    ap.add_argument("--camp-roster-json", default=None,
                     help="山中湖合宿(2026/09/14)参加者名簿（data/camp_20260914_roster.json）。"
                          "省略時は合宿効果タブが空になる")
    ap.add_argument("--terakoya-json", default=None,
                     help="FF寺子屋(隔週アポインター向け研修)累計参加者名簿（data/terakoya_roster.json）。"
                          "省略時は寺子屋参加者タブが空になる")
    ap.add_argument("--kakuho-json", default=None,
                     help="通過案件データ（build_kakuho_cases.pyの出力）。省略時は担当者詳細に通過案件を出さない")
    ap.add_argument("--newstarter-json", default=None,
                     help="新規・増員者の立ち上がりデータ（build_newstarter.pyの出力）。省略時は新規・増員者タブが空になる")
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default=os.path.expanduser("~/Desktop/partner_dashboard.html"))
    args = ap.parse_args()

    roster = args.roster_csv or find_latest(args.downloads, "※新：アポインターの獲得履歴*.csv")
    closing = args.closing_csv or find_latest(args.downloads, "※新獲得報告データ*.csv")
    if not roster or not closing:
        print("ERROR: roster/closing CSV が見つかりません", file=sys.stderr)
        sys.exit(1)

    attendance = resolve_attendance_source(args.attendance_csv) if args.attendance_csv else None

    # GitHub Actionsのランナーはシステム時刻がUTCのため、datetime.now()をそのまま使うと
    # JST早朝(8-9時台等、UTCではまだ前日)に「今日」の判定がずれる。常にJSTへ明示変換する
    # (2026-08-20・CI対応)。
    now = datetime.utcnow() + timedelta(hours=9)
    start = args.start or now.strftime("%Y/%m/01")
    end = args.end or now.strftime("%Y/%m/%d")

    summary = build(roster, closing, start, end, args.out, attendance_csv=attendance,
                     status_csv=args.status_csv, slack_topics_json=args.slack_topics_json,
                     outreach_json=args.outreach_json, ai_summary_json=args.ai_summary_json,
                     targets_json=args.targets_json, completion_dir=args.completion_dir,
                     attendance_alert_csv=args.attendance_alert_csv, spot_csv=args.spot_csv,
                     route_history_json=args.route_history_json,
                     closer_shodan_dir=args.closer_shodan_dir,
                     urgent_targets_json=args.urgent_targets_json,
                     training_json=args.training_json,
                     shift_status_json=args.shift_status_json,
                     shodan_json=args.shodan_json,
                     clockout_csv=args.clockout_csv,
                     tenure_json=args.tenure_json,
                     company_targets_json=args.company_targets_json,
                     houjin_crm_json=args.houjin_crm_json,
                     houjin_writeback_url=args.houjin_writeback_url,
                     apo_report_json=args.apo_report_json,
                     camp_roster_json=args.camp_roster_json,
                     terakoya_json=args.terakoya_json,
                     newstarter_json=args.newstarter_json,
                     kakuho_json=args.kakuho_json,
                     personal_targets_json=args.personal_targets_json,
                     terakoya_targets_json=args.terakoya_targets_json)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
