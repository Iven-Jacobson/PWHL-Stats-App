"""Build output/dashboard.html (self-contained) and CSV exports."""
from __future__ import annotations

import csv
import datetime as dt
import json
import sqlite3
from pathlib import Path

from .analysis import build_dataset

LEADER_COLS = ["name", "team", "gp", "starts", "w", "l", "otl", "sol", "so", "minutes", "sa", "sv",
               "ga", "sv_pct", "gaa", "sa_per60", "qs", "qs_pct", "rbs", "gsaa", "xga", "gsax",
               "gsax_per60", "xsv_pct", "dsv_pct", "loc_coverage"]
SKATER_COLS = ["name", "team", "pos", "rookie", "gp", "g", "a", "pts", "pts_gp", "pm", "pim", "sog",
               "sh_pct", "ppg", "ppa", "ppp", "shg", "shp", "gwg", "otg", "eng", "first_goals",
               "primary_pts", "a1", "a2", "ev_pts", "toi_gp", "pts60", "ixg", "loc_goals", "gax",
               "hd_shots", "hd_goals", "hits", "blocks", "fow", "foa", "fo_pct", "multi_pt_games",
               "hat_tricks", "best_pt_streak", "cur_pt_streak", "streak_active"]


def build(con: sqlite3.Connection, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = build_dataset(con)
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    vpath = out_dir / "validation_report.txt"
    data["validation"] = vpath.read_text(encoding="utf-8") if vpath.exists() else \
        "Validation has not been run yet: python -m pwhl validate"
    data["last_update"] = meta.get("last_update")
    data["generated"] = dt.datetime.now().isoformat(timespec="seconds")

    _write_csvs(data, out_dir / "csv")
    data["csv_files"] = sorted(p.name for p in (out_dir / "csv").glob("*.csv"))
    html = TEMPLATE.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":"))
                            .replace("</", "<\\/"))
    path = out_dir / "dashboard.html"
    path.write_text(html, encoding="utf-8")
    return path


class _Writer:
    """csv.writer that prints floats with 6 decimals instead of full precision."""

    def __init__(self, f):
        self.w = csv.writer(f)

    def writerow(self, row):
        self.w.writerow([f"{v:.6f}".rstrip("0").rstrip(".") if isinstance(v, float) else v
                         for v in row])


def _write_csvs(data: dict, d: Path) -> None:
    csv_writer = _Writer
    d.mkdir(parents=True, exist_ok=True)
    for s in data["seasons"]:
        slug = s["name"].lower().replace(" ", "_").replace("-", "_").replace("__", "_")
        with open(d / f"goalies_{slug}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv_writer(f)
            w.writerow(LEADER_COLS + ["hd_shots", "hd_sv_pct", "md_sv_pct", "ld_sv_pct"])
            for g in s["goalies"]:
                z = g["zones"]
                w.writerow([g.get(c) for c in LEADER_COLS] + [
                    z["high"]["shots"], z["high"]["sv_pct"], z["medium"]["sv_pct"],
                    z["low"]["sv_pct"]])
        with open(d / f"skaters_{slug}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv_writer(f)
            w.writerow(SKATER_COLS)
            for p in s["skaters"]:
                w.writerow([p.get(c) for c in SKATER_COLS])
        if s["kind"] == "career":
            continue
        with open(d / f"skater_gamelogs_{slug}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv_writer(f)
            w.writerow(["player", "team"] + data["skater_game_cols"])
            for p in s["skaters"]:
                for row in p["games"]:
                    w.writerow([p["name"], p["team"]] + row)
        with open(d / f"gamelogs_{slug}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv_writer(f)
            cols = ["date", "game_id", "team", "opp", "home", "started", "dec", "toi", "sa",
                    "sv", "ga", "so", "gsaa", "xga", "gsax", "qs", "rbs"]
            w.writerow(["goalie"] + cols)
            for g in s["goalies"]:
                for row in g["games"]:
                    w.writerow([g["name"]] + [row.get(c) for c in cols])


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="apple-mobile-web-app-title" content="PWHL Goalies">
<title>PWHL Stats</title>
<style>
:root {
  color-scheme: light;
  --page:#f9f9f9; --surface:#ffffff; --ink:#191919; --ink2:#666666;
  --grid:#e7e7e7; --axis:#c2c2c2; --border:rgba(11,11,11,0.10);
  --s1:#257de0; --s2:#f47230; --good:#006c10; --bad:#dc3c3d; --wash:rgba(37,125,224,0.08);
}
@media (prefers-color-scheme: dark) {
  :root {
    color-scheme: dark;
    --page:#0b0b0b; --surface:#191919; --ink:#efefef; --ink2:#9c9c9c;
    --grid:#303030; --axis:#474747; --border:rgba(255,255,255,0.10);
    --s1:#338ced; --s2:#e76624; --good:#53c556; --bad:#eb6263; --wash:rgba(51,140,237,0.14);
  }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--page); color:var(--ink);
  font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; }
header { padding:16px 24px 0; }
h1 { font-size:20px; margin:0 0 4px; }
.sub { color:var(--ink2); font-size:12px; }
.controls { display:flex; gap:12px; flex-wrap:wrap; align-items:center; padding:12px 24px; }
select, input { font:inherit; padding:5px 8px; border:1px solid var(--axis); border-radius:6px;
  background:var(--surface); color:var(--ink); }
input[type=number] { width:64px; }
nav { display:flex; gap:4px; padding:0 24px; border-bottom:1px solid var(--grid); }
nav button { font:inherit; border:0; background:none; color:var(--ink2); padding:8px 12px;
  border-bottom:2px solid transparent; cursor:pointer; }
nav button.on { color:var(--ink); border-color:var(--s1); font-weight:600; }
main { padding:16px 24px 48px; }
.card { background:var(--surface); border:1px solid var(--border); border-radius:10px;
  padding:16px; margin-bottom:16px; }
.card h2 { font-size:15px; margin:0 0 4px; }
.card .note { color:var(--ink2); font-size:12px; margin:0 0 10px; }
table { border-collapse:collapse; width:100%; font-variant-numeric:tabular-nums; }
th, td { padding:5px 8px; text-align:right; border-bottom:1px solid var(--grid); white-space:nowrap; }
th { color:var(--ink2); font-weight:600; font-size:12px; cursor:pointer; user-select:none;
  position:sticky; top:0; background:var(--surface); }
th.sorted { color:var(--ink); }
td.l, th.l { text-align:left; }
tbody tr:hover { background:var(--wash); }
tr.click { cursor:pointer; }
.scroll { overflow:auto; max-height:70vh; }
.tiles { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:12px; }
.tile { background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:12px; }
.tile .k { color:var(--ink2); font-size:12px; }
.tile .v { font-size:26px; font-weight:600; }
.tile .r { color:var(--ink2); font-size:12px; }
.grid2 { display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; }
.pos { color:var(--good); } .neg { color:var(--bad); }
.legend { display:flex; gap:16px; font-size:12px; color:var(--ink2); margin-bottom:6px; }
.sw { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:5px;
  vertical-align:-1px; }
#tip { position:fixed; pointer-events:none; background:var(--surface); color:var(--ink);
  border:1px solid var(--border); border-radius:8px; padding:6px 9px; font-size:12px;
  box-shadow:0 4px 16px rgba(0,0,0,.15); display:none; z-index:10; max-width:260px; }
.insight { padding:10px 12px; border-left:3px solid var(--s1); background:var(--wash);
  border-radius:4px; margin:8px 0; display:flex; justify-content:space-between; gap:12px; }
.insight button, .btn { font:inherit; font-size:12px; border:1px solid var(--axis); background:var(--surface);
  color:var(--ink); border-radius:6px; padding:3px 8px; cursor:pointer; }
a { color:var(--s1); }
pre { white-space:pre-wrap; font-size:12px; color:var(--ink2); }
.badge { display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px; border:1px solid var(--border); }
.seg { display:inline-flex; border:1px solid var(--axis); border-radius:8px; overflow:hidden; }
.seg button { font:inherit; border:0; background:var(--surface); color:var(--ink2); padding:5px 14px; cursor:pointer; }
.seg button.on { background:var(--s1); color:#fff; font-weight:600; }
body:not(.skaters) .sk { display:none; }
.profile-head { display:flex; gap:16px; align-items:center; margin-bottom:16px; }
.profile-head img { width:84px; height:84px; border-radius:50%; object-fit:cover; background:var(--grid); }
svg text { fill:var(--ink2); font-size:11px; }
</style>
</head>
<body>
<header>
  <h1>PWHL Stats</h1>
  <div class="sub" id="sub"></div>
</header>
<div class="controls">
  <span class="seg" id="mode"><button data-m="goalies" class="on">Goalies</button><button data-m="skaters">Skaters</button></span>
  <label>Season <select id="season"></select></label>
  <label>Dates <select id="preset"><option value="">Whole season</option><option value="7">Last 7 days</option><option value="14">Last 14 days</option><option value="30">Last 30 days</option><option value="custom">Custom range</option></select></label>
  <span id="dates" hidden><input type="date" id="from" aria-label="From date"> to <input type="date" id="to" aria-label="To date"></span>
  <label>Min. GP <input type="number" id="mingp" min="0"></label>
  <label class="sk">Position <select id="pos"><option value="">All</option><option value="F">Forwards</option><option value="D">Defenders</option></select></label>
  <label class="sk"><input type="checkbox" id="rookies"> Rookies only</label>
  <label>Player <select id="goalie"></select></label>
  <span id="vbadge" class="badge"></span>
</div>
<nav>
  <button data-tab="leaders" class="on">Leaderboard</button>
  <button data-tab="profile">Player profile</button>
  <button data-tab="insights">Post ideas</button>
  <button data-tab="method">Data &amp; methods</button>
</nav>
<main id="main"></main>
<div id="tip"></div>
<script>
const DATA = /*__DATA__*/null;
const $ = s => document.querySelector(s);
const state = { mode: 'goalies', season: null, tab: 'leaders', goalie: null, skater: null,
  sorts: { goalies: ['sv_pct', -1], skaters: ['pts', -1] } };
Object.defineProperty(state, 'sort', { get() { return state.sorts[state.mode][0]; }, set(v) { state.sorts[state.mode][0] = v; } });
Object.defineProperty(state, 'dir', { get() { return state.sorts[state.mode][1]; }, set(v) { state.sorts[state.mode][1] = v; } });

// Round once, half away from zero (as the league site does); epsilon guards float error.
const rnd = (v, d) => { const m = 10 ** d; return Math.sign(v) * Math.round(Math.abs(v) * m + 1e-7) / m; };
const f3 = v => v == null ? '–' : rnd(v, 3).toFixed(3).replace(/^0/, '');
const f2 = v => v == null ? '–' : rnd(v, 2).toFixed(2);
const sgn = v => v == null ? '–' : (v > 0 ? '+' : '') + rnd(v, 2).toFixed(2);
const pct = v => v == null ? '–' : rnd(v * 100, 1).toFixed(1) + '%';
const cls = v => v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

function baseSeason() { return DATA.seasons.find(s => s.id === state.season); }
let rangeCache = {};
function season() {
  const b = baseSeason(); if (!state.range) return b;
  const k = `${b.id}|${state.range.from}|${state.range.to}`;
  if (rangeCache.k !== k) rangeCache = {k, v: rangeSeason(b, state.range.from, state.range.to)};
  return rangeCache.v;
}

// ---- date ranges: every number is rebuilt from the game-by-game rows ----
const pad2 = n => String(n).padStart(2, '0');
const addDays = (d, n) => { const [y, m, dd] = d.split('-').map(Number); return new Date(Date.UTC(y, m - 1, dd + n)).toISOString().slice(0, 10); };
const fmtDay = (d, yr) => new Date(d + 'T12:00:00Z').toLocaleDateString('en-US', yr ? {month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC'} : {month: 'short', day: 'numeric', timeZone: 'UTC'});
const rangeLabel = (f, t) => f === t ? fmtDay(f, 1) : `${fmtDay(f, f.slice(0, 4) !== t.slice(0, 4))} – ${fmtDay(t, 1)}`;
function extent(b) {
  const ds = b.goalies.flatMap(g => g.games.map(x => x.date)).filter(Boolean).sort();
  return ds.length ? [ds[0], ds[ds.length - 1]] : [null, null];
}
const sumBy = (rows, k) => rows.reduce((a, r) => a + (r[k] || 0), 0);
function teamsOf(rows) { const c = []; for (const r of rows) if (!c.includes(r.team)) c.push(r.team); return c.join('/') || '?'; }

function rangeGoalie(g, G) {
  const sa = sumBy(G, 'sa'), sv = sumBy(G, 'sv'), ga = sumBy(G, 'ga'), secs = sumBy(G, 'toi');
  const starts = G.filter(x => x.started).length, qs = G.filter(x => x.qs).length;
  const ls = sumBy(G, 'ls'), lg = sumBy(G, 'lg'), xga = sumBy(G, 'xga'), dsum = sumBy(G, 'dsum');
  const locSecs = sumBy(G.filter(x => x.ls > 0), 'toi');
  const z = Array(9).fill(0); for (const x of G) if (x.zn) x.zn.forEach((v, i) => z[i] += v);
  const zone = i => ({shots: z[i], goals: z[i + 1], sv_pct: z[i] ? (z[i] - z[i + 1]) / z[i] : null,
    xsv_pct: z[i] ? (z[i] - z[i + 2]) / z[i] : null, gsax: z[i + 2] - z[i + 1]});
  const gas = [0, 0, 0, 0]; for (const x of G) x.gas.forEach((v, i) => gas[i] += v);
  const ids = new Set(G.map(x => x.game_id)), dec = d => G.filter(x => x.dec === d).length;
  return {...g, team: teamsOf(G), gp: G.length, seconds: secs, minutes: `${Math.floor(secs / 60)}:${pad2(secs % 60)}`,
    w: dec('W'), l: dec('L'), otl: dec('OTL'), sol: dec('SOL'), so: G.filter(x => x.so).length,
    sa, sv, ga, en_ga: null, sv_pct: sa ? sv / sa : null, gaa: secs ? ga * 3600 / secs : null,
    sa_per60: secs ? sa * 3600 / secs : null, so_attempts: null, so_ga: null, so_sv_pct: null,
    starts, qs, qs_pct: starts ? qs / starts : null, rbs: G.filter(x => x.rbs).length,
    ga_by_strength: {ev: gas[0], pp: gas[1], sh: gas[2], ps: gas[3]},
    loc_shots: ls, loc_coverage: sa ? ls / sa : null, xga, gsax: ls ? xga - lg : null,
    gsax_per60: locSecs ? (xga - lg) * 3600 / locSecs : null, xsv_pct: ls ? (ls - xga) / ls : null,
    loc_sv_pct: ls ? (ls - lg) / ls : null, dsv_pct: ls ? (xga - lg) / ls : null, avg_shot_dist: ls ? dsum / ls : null,
    zones: {high: zone(0), medium: zone(3), low: zone(6)}, shot_types: null, periods: null, rebound: null, ht_quality: null,
    shot_map: g.shot_map.filter(p => ids.has(p[4])), games: G};
}

function rangeSkater(p, R) {
  const t = k => sumBy(R, k);
  const gp = R.length, g = t('g'), a = t('a'), sog = t('sog'), pts = g + a, ppg = t('ppg'), ppp = t('pp_pts');
  const fow = t('fow'), foa = t('foa'), ls = t('loc_shots'), lg = t('loc_goals'), ixg = t('ixg'), hds = t('hd_shots');
  let best = 0, cur = 0, bestG = 0, curG = 0, multi = 0, hats = 0, cum = 0, prev = null;
  const rows = R.map(r => {
    if (r.season_id !== prev) { cur = curG = 0; prev = r.season_id; }  // streaks reset each season
    const x = r.g + r.a; cum += x; cur = x ? cur + 1 : 0; curG = r.g ? curG + 1 : 0;
    best = Math.max(best, cur); bestG = Math.max(bestG, curG); multi += x >= 2; hats += r.g >= 3;
    return {...r, cum_pts: cum};
  });
  const ids = new Set(R.map(r => r.game_id));
  return {...p, team: teamsOf(R), gp, g, a, pts, pm: t('pm'), pim: t('pim'), sog, sh_pct: sog ? g / sog : null,
    ppg, ppa: ppp - ppg, ppp, shg: t('shg'), shp: t('sh_pts'), gwg: t('gwg'), otg: null, eng: null, first_goals: null,
    hits: t('hits'), blocks: t('blk'), fow, foa, fo_pct: foa ? fow / foa : null, so_g: null, so_att: null, minors: null, majors: null,
    toi: null, toi_gp: null, pts_gp: pts / gp, g_gp: g / gp, sog_gp: sog / gp, pts60: null, g60: null,
    primary_pts: t('pxp_g') + t('a1'), a1: t('a1'), a2: t('a2'), ev_pts: t('ev_pts'),
    pts_by_period: [t('pts_p1'), t('pts_p2'), t('pts_p3'), t('pts_p4')], multi_pt_games: multi, hat_tricks: hats,
    best_pt_streak: best, best_g_streak: bestG, streak_active: false, cur_pt_streak: cur, cur_g_streak: curG,
    loc_shots: ls, loc_coverage: sog ? t('cov_shots') / sog : null, ixg: ls ? ixg : null, loc_goals: ls ? lg : null,
    gax: ls ? lg - ixg : null, ixg_per_shot: ls ? ixg / ls : null, hd_shots: hds, hd_goals: t('hd_goals'),
    hd_share: ls ? hds / ls : null, avg_shot_dist: ls ? t('dist_sum') / ls : null, rebound_goals: t('rebound_goals'),
    shot_types: null, shot_map: p.shot_map.filter(q => ids.has(q[4])), games: rows, _rows: rows,
    seasons_played: new Set(R.map(r => r.season_id)).size};
}

function rangeSeason(b, from, to) {
  const inR = d => d >= from && d <= to, C = DATA.skater_game_cols;
  const goalies = [], teamGames = {}, gameIds = new Set();
  let lgSa = 0, lgSv = 0, lgLoc = 0;
  for (const g of b.goalies) {
    const G = g.games.filter(x => inR(x.date));
    for (const x of G) { (teamGames[x.team] ||= new Set()).add(x.game_id); gameIds.add(x.game_id); lgSa += x.sa; lgSv += x.sv; lgLoc += x.ls; }
    if (G.length) goalies.push(rangeGoalie(g, G));
  }
  // skater game rows live on the single-season groups (career pages don't repeat them)
  const groups = b.kind === 'career' ? DATA.seasons.filter(x => x.kind !== 'career' && b.season_ids.includes(+x.id)) : [b];
  const rowsBy = new Map();
  for (const grp of groups) for (const p of grp.skaters) for (const r of p.games) {
    const o = Object.fromEntries(C.map((c, i) => [c, r[i]]));
    if (!inR(o.date)) continue;
    if (!rowsBy.has(p.player_id)) rowsBy.set(p.player_id, []);
    rowsBy.get(p.player_id).push(o);
  }
  const skaters = []; let lgG = 0, lgS = 0;
  for (const p of b.skaters) {
    const R = (rowsBy.get(p.player_id) || []).sort((x, y) => x.date < y.date ? -1 : x.date > y.date ? 1 : x.game_id - y.game_id);
    if (!R.length) continue;
    const r = rangeSkater(p, R); skaters.push(r); lgG += r.g; lgS += r.sog;
  }
  skaters.sort((x, y) => y.pts - x.pts || y.g - x.g || x.gp - y.gp);
  return {...b, name: `${b.name}, ${rangeLabel(from, to)}`, isRange: true, complete: false, base: b,
    final_games: gameIds.size, max_team_games: Math.max(0, ...Object.values(teamGames).map(s => s.size)),
    league: {sv_pct: lgSa ? lgSv / lgSa : null, shots: lgSa, saves: lgSv, xg_shots: lgLoc, sh_pct: lgS ? lgG / lgS : null},
    goalies: goalies.map(g => ({...g, gsaa: lgSa ? g.sa * (1 - lgSv / lgSa) - g.ga : null})), skaters};
}
const gsaaOf = (x, s) => s.league.sv_pct == null ? null : x.sa * (1 - s.league.sv_pct) - x.ga;
const rangeNote = s => s.isRange ? ` <b>Date range ${esc(rangeLabel(state.range.from, state.range.to))}</b>: rebuilt from ${s.final_games} games' box scores and play-by-play.` : '';
function qualified(s) {
  const m = +$('#mingp').value || 0;
  return s.goalies.filter(g => g.gp >= m);
}
function defaultMin(s) {
  if (s.isRange) return Math.max(1, Math.round(s.max_team_games * (state.mode === 'skaters' ? 0.4 : 0.25)));
  if (state.mode === 'skaters') return s.kind === 'career' ? 20 : Math.max(1, Math.round(s.max_team_games * 0.4));
  return s.kind === 'career' ? 10 : Math.max(1, Math.round(s.max_team_games * 0.25));
}
function squalified(s) {
  const m = +$('#mingp').value || 0, pos = $('#pos').value, rk = $('#rookies').checked;
  return s.skaters.filter(p => p.gp >= m && (!pos || p.pos === pos) && (!rk || p.rookie));
}
function scopeDesc() {
  const pos = {F: 'forwards', D: 'defenders'}[$('#pos').value] || (state.mode === 'goalies' ? 'goalies' : 'skaters');
  return `${$('#rookies').checked && state.mode === 'skaters' ? 'rookie ' : ''}${pos} with ${+$('#mingp').value || 0}+ GP`;
}

// ---- tooltip ----
const tip = $('#tip');
function showTip(e, html) { tip.innerHTML = html; tip.style.display = 'block';
  const x = Math.min(e.clientX + 14, innerWidth - 270); tip.style.left = x + 'px'; tip.style.top = (e.clientY + 14) + 'px'; }
function hideTip() { tip.style.display = 'none'; }

// ---- columns ----
const COLS = [
  ['name','Goalie','l', g => `<b>${esc(g.name)}</b>${g.rookie ? ' <span class="sub">R</span>' : ''}`],
  ['team','Team','l', g => esc(g.team)],
  ['gp','GP'], ['w','W'], ['l','L'], ['otl','OTL'], ['sol','SOL'], ['so','SO'],
  ['sa','SA'], ['sv','SV'], ['ga','GA'],
  ['sv_pct','SV%',0,g=>f3(g.sv_pct)], ['gaa','GAA',0,g=>f2(g.gaa)], ['sa_per60','SA/60',0,g=>f2(g.sa_per60)],
  ['qs_pct','QS%',0,g=>pct(g.qs_pct)], ['rbs','RBS'],
  ['gsaa','GSAA',0,g=>`<span class="${cls(g.gsaa)}">${sgn(g.gsaa)}</span>`],
  ['xga','xGA',0,g=>f2(g.xga)], ['gsax','GSAx',0,g=>`<span class="${cls(g.gsax)}">${sgn(g.gsax)}</span>`],
  ['gsax_per60','GSAx/60',0,g=>`<span class="${cls(g.gsax_per60)}">${g.gsax_per60==null?'–':(g.gsax_per60>0?'+':'')+rnd(g.gsax_per60,3).toFixed(3)}</span>`],
  ['hd','HD SV%',0,g=>f3(g.zones.high.sv_pct), g=>g.zones.high.sv_pct],
  ['dsv_pct','dSV%',0,g=>`<span class="${cls(g.dsv_pct)}">${g.dsv_pct==null?'–':(g.dsv_pct>0?'+':'')+rnd(g.dsv_pct*100,1).toFixed(1)}</span>`],
];
const TITLES = {gsaa:'Goals saved above average: goals a league-average goalie would allow on her shots, minus her goals against', sa_per60:'Shots against per 60 min', qs_pct:'Quality start % (of starts)', rbs:'Really bad starts (SV% < .850)',
  xga:'Expected goals against (from shot locations)', gsax:'Goals saved above expected', gsax_per60:'GSAx per 60 minutes',
  hd:'Save % on high-danger shots', dsv_pct:'Actual SV% minus expected SV%, in percentage points', otl:'Overtime losses', sol:'Shootout losses'};

function leaders() {
  const s = season(); const rows = qualified(s).slice();
  const col = COLS.find(c => c[0] === state.sort) || COLS[11];
  const key = col[4] || (g => g[col[0]]);
  rows.sort((a, b) => { const x = key(a), y = key(b);
    if (x == null) return 1; if (y == null) return -1;
    return (typeof x === 'string' ? x.localeCompare(y) : x - y) * state.dir; });
  return `<div class="card"><h2>${esc(s.name)} goalie leaderboard</h2>
    <p class="note">${rows.length} goalies with at least ${+$('#mingp').value||0} GP. League SV% ${f3(s.league.sv_pct)}.${rangeNote(s)}${s.isRange ? ' QS uses each game\'s season league average, GSAA this range\'s; shootout and empty-net totals are season-only.' : ''}
    Official columns (GP through GAA) match thepwhl.com; QS%, GSAA, xGA, GSAx, HD SV% and dSV% are calculated here (GSAA from official totals only). Click a column to sort and a row to open the goalie.
    <button class="btn" id="csv">Copy as CSV</button></p>
    <div class="scroll"><table><thead><tr>
    ${COLS.map(c => `<th class="${c[2]||''} ${state.sort===c[0]?'sorted':''}" data-k="${c[0]}" title="${TITLES[c[0]]||''}">${c[1]}${state.sort===c[0]?(state.dir>0?' ▲':' ▼'):''}</th>`).join('')}
    </tr></thead><tbody>
    ${rows.map(g => `<tr class="click" data-p="${g.player_id}">${COLS.map(c => `<td class="${c[2]||''}">${c[3] ? c[3](g) : (g[c[0]] ?? '–')}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div></div>`;
}

function rankOf(s, g, key, higherBetter = true) {
  const pool = qualified(s).filter(x => key(x) != null);
  if (!pool.includes(g) || key(g) == null) return '';
  const better = pool.filter(x => higherBetter ? key(x) > key(g) : key(x) < key(g)).length;
  return `#${better + 1} of ${pool.length}`;
}

function profile() {
  const s = season(); const g = s.goalies.find(x => x.player_id === state.goalie) || qualified(s)[0];
  if (!g) return '<div class="card">No goalie selected.</div>';
  state.goalie = g.player_id;
  const tiles = [
    ['SV%', f3(g.sv_pct), rankOf(s, g, x => x.sv_pct)],
    ['GAA', f2(g.gaa), rankOf(s, g, x => x.gaa, false)],
    ['GSAx', sgn(g.gsax), rankOf(s, g, x => x.gsax)],
    ['GSAA', sgn(g.gsaa), rankOf(s, g, x => x.gsaa)],
    ['High-danger SV%', f3(g.zones.high.sv_pct), rankOf(s, g, x => x.zones.high.shots >= 20 ? x.zones.high.sv_pct : null)],
    ['Quality starts', `${g.qs}/${g.starts}`, pct(g.qs_pct)],
    ['Record', `${g.w}-${g.l}-${g.otl}-${g.sol}`, `W-L-OTL-SOL · ${g.so} SO`],
    ['Shots against / 60', f2(g.sa_per60), rankOf(s, g, x => x.sa_per60)],
    s.isRange ? ['Shootout', '–', 'season view only'] : ['Shootout', g.so_attempts ? `${g.so_attempts - g.so_ga}/${g.so_attempts}` : '–', g.so_attempts ? f3(g.so_sv_pct) + ' SV%' : 'no attempts'],
  ];
  const splitRows = (obj) => Object.entries(obj).filter(([k, v]) => v.shots).map(([k, v]) =>
    `<tr><td class="l">${k}</td><td>${v.shots}</td><td>${v.goals}</td><td>${f3(v.sv_pct)}</td><td>${f3(v.xsv_pct)}</td><td class="${cls(v.gsax)}">${sgn(v.gsax)}</td></tr>`).join('');
  const splitTable = (title, note, obj) => !obj ? `<div class="card"><h2>${title}</h2><p class="note">Shown in the whole-season view: it needs shot-by-shot detail that isn't split by date.</p></div>` : `<div class="card"><h2>${title}</h2><p class="note">${note}</p>
    <table><thead><tr><th class="l"></th><th>Shots</th><th>Goals</th><th>SV%</th><th>Expected SV%</th><th>GSAx</th></tr></thead>
    <tbody>${splitRows(obj)}</tbody></table></div>`;
  const str = g.ga_by_strength;
  const logs = g.games.slice().reverse();
  return `<div class="profile-head">${g.image ? `<img src="${esc(g.image)}" alt="">` : ''}
      <div><h1>${esc(g.name)}</h1><div class="sub">${esc(g.team)} · ${esc(s.name)} · catches ${esc(g.catches||'?')} · ${esc(g.hometown||'')}${g.rookie?' · rookie':''}</div>
      <div class="sub">${g.gp} GP, ${g.starts} starts, ${g.minutes} min, ${g.sv}/${g.sa} saves, ${g.ga} GA</div></div></div>
    <div class="tiles">${tiles.map(t => `<div class="tile"><div class="k">${t[0]}</div><div class="v">${t[1]}</div><div class="r">${t[2]||'&nbsp;'}</div></div>`).join('')}</div>
    <p class="sub">Ranks are among goalies with at least ${+$('#mingp').value||0} GP (high-danger SV% needs 20+ high-danger shots). Location-based stats cover ${g.loc_shots} of ${g.sa} shots (${pct(g.loc_coverage)}).</p>
    <div class="grid2" style="margin-top:16px">
      <div class="card"><h2>Shots faced, by location</h2><p class="note">Every tracked shot on goal against ${esc(g.last_name||g.name)}, net on the right. Average shot distance ${g.avg_shot_dist == null ? '–' : rnd(g.avg_shot_dist, 1).toFixed(1)} ft.</p>
        <div class="legend"><span><span class="sw" style="background:var(--s1)"></span>Save</span><span><span class="sw" style="background:var(--s2)"></span>Goal</span></div>
        <div id="rink"></div></div>
      <div class="card"><h2>Rolling 5-game SV%</h2><p class="note">Saves ÷ shots over the last 5 appearances; dashed line is the league average (${f3(s.league.sv_pct)}).</p>
        <div id="roll"></div></div>
    </div>
    <div class="grid2">
      ${splitTable('By danger zone', `High: ${DATA.definitions.high_danger}. Medium: ${DATA.definitions.medium_danger}.`, {High: g.zones.high, Medium: g.zones.medium, Low: g.zones.low})}
      ${splitTable('By shot type', 'As recorded by league scorers ("Unspecified" when no type was entered).', g.shot_types)}
      ${splitTable('By period', 'Shots with tracked locations only.', g.periods)}
      ${splitTable('Situations', 'Rebound = within 3 seconds of the same team\'s previous shot. HockeyTech quality = the league scorers\' own quality-chance flag.', g.rebound && {'Rebounds': g.rebound, 'HockeyTech quality chances': g.ht_quality})}
    </div>
    <div class="card"><h2>Goals against by situation</h2><p class="note">From the official play-by-play; excludes empty-net goals and shootouts.</p>
      <table><thead><tr><th class="l"></th><th>Even strength</th><th>Opponent power play</th><th>Opponent shorthanded</th><th>Penalty shot</th></tr></thead>
      <tbody><tr><td class="l">Goals against</td><td>${str.ev||0}</td><td>${str.pp||0}</td><td>${str.sh||0}</td><td>${str.ps||0}</td></tr></tbody></table></div>
    <div class="card"><h2>Game log</h2><p class="note">QS = quality start, RBS = really bad start. GSAA uses the league SV% of the season or date range shown. xGA/GSAx are blank when the play-by-play shot count didn't match the box score.</p>
      <div class="scroll"><table><thead><tr><th class="l">Date</th><th class="l">Opp</th><th class="l">Dec</th><th>TOI</th><th>SA</th><th>SV</th><th>GA</th><th>SV%</th><th title="Against the league SV% of this view">GSAA</th><th>xGA</th><th>GSAx</th><th class="l">Flags</th></tr></thead><tbody>
      ${logs.map(x => `<tr><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td class="l">${x.dec}${x.started?'':' (relief)'}</td>
        <td>${Math.floor(x.toi/60)}:${String(x.toi%60).padStart(2,'0')}</td><td>${x.sa}</td><td>${x.sv}</td><td>${x.ga}</td><td>${x.sa?f3(x.sv/x.sa):'–'}</td>
        <td class="${cls(gsaaOf(x, s))}">${sgn(gsaaOf(x, s))}</td><td>${f2(x.xga)}</td><td class="${cls(x.gsax)}">${sgn(x.gsax)}</td><td class="l">${[x.so?'SO':'',x.qs?'QS':'',x.rbs?'RBS':''].filter(Boolean).join(' ')}</td></tr>`).join('')}
      </tbody></table></div></div>`;
}

function drawRink(map, labNo = 'Save', labYes = 'Goal') {
  // rink units: 600 x 300 -> feet: /3 and /(300/85)
  const W = 520, ft = W / 100, H = 85 * ft, YS = 300 / 85;
  const X = x => (x / 3 - 100) * ft, Y = y => (y / YS) * ft;
  const fx = v => v * ft;
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Shot map">
    <path d="M 0.5 0.5 H ${fx(72)} A ${fx(28)} ${fx(28)} 0 0 1 ${W-0.5} ${fx(28)} V ${H-fx(28)} A ${fx(28)} ${fx(28)} 0 0 1 ${fx(72)} ${H-0.5} H 0.5" fill="none" stroke="var(--axis)"/>
    <line x1="${fx(25)}" x2="${fx(25)}" y1="0" y2="${H}" stroke="var(--s1)" stroke-opacity=".35" stroke-width="3"/>
    <line x1="${fx(89)}" x2="${fx(89)}" y1="${fx(1)}" y2="${H-fx(1)}" stroke="var(--bad)" stroke-opacity=".4"/>
    <circle cx="${fx(69)}" cy="${fx(20.5)}" r="${fx(15)}" fill="none" stroke="var(--grid)"/>
    <circle cx="${fx(69)}" cy="${fx(64.5)}" r="${fx(15)}" fill="none" stroke="var(--grid)"/>
    <path d="M ${fx(89)} ${fx(36.5)} A ${fx(6)} ${fx(6)} 0 0 0 ${fx(89)} ${fx(48.5)}" fill="var(--wash)" stroke="var(--grid)"/>
    <rect x="${fx(89)}" y="${fx(39.5)}" width="${fx(3.3)}" height="${fx(6)}" fill="none" stroke="var(--ink2)"/>
    <path d="M 0 0 L 0 ${H}" stroke="var(--axis)" stroke-dasharray="3 3"/>`;
  const pts = map.filter(p => p[0] >= 300);
  const saves = pts.filter(p => !p[2]), goals = pts.filter(p => p[2]);
  for (const [arr, col, r] of [[saves, 'var(--s1)', 3.2], [goals, 'var(--s2)', 4.5]])
    for (const p of arr) s += `<circle class="pt" cx="${X(p[0]).toFixed(1)}" cy="${Y(p[1]).toFixed(1)}" r="${r}" fill="${col}" fill-opacity="${p[2]?1:.55}" stroke="var(--surface)" stroke-width="1" data-t="${p[2]?labYes:labNo} · xG ${p[3].toFixed(2)}"/>`;
  s += `<text x="6" y="${H-6}">centre ice</text></svg>`;
  const el = $('#rink'); el.innerHTML = s + `<p class="sub">${pts.length} shots shown${map.length > pts.length ? ` (${map.length - pts.length} from the other half of the ice omitted)` : ''}.</p>`;
  el.querySelectorAll('.pt').forEach(c => { c.addEventListener('mousemove', e => showTip(e, c.dataset.t)); c.addEventListener('mouseleave', hideTip); });
}

function drawRoll(g, s) {
  const games = g.games.filter(x => x.sa > 0);
  const el = $('#roll');
  if (games.length < 2) { el.innerHTML = '<p class="sub">Not enough games.</p>'; return; }
  const pts = games.map((x, i) => { const w = games.slice(Math.max(0, i - 4), i + 1);
    const sa = w.reduce((a, b) => a + b.sa, 0), sv = w.reduce((a, b) => a + b.sv, 0); return {i, v: sv / sa, x}; });
  const W = 520, H = 260, m = {l: 44, r: 12, t: 10, b: 28};
  const lo = Math.min(.85, ...pts.map(p => p.v)) , hi = Math.max(.96, ...pts.map(p => p.v));
  const X = i => m.l + (W - m.l - m.r) * (pts.length === 1 ? 0 : i / (pts.length - 1));
  const Y = v => m.t + (H - m.t - m.b) * (1 - (v - lo) / (hi - lo));
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Rolling save percentage">`;
  const ticks = []; for (let t = Math.ceil(lo * 50) / 50; t <= hi + 1e-9; t += .02) ticks.push(t);
  for (const t of ticks) svg += `<line x1="${m.l}" x2="${W-m.r}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--grid)"/><text x="${m.l-6}" y="${Y(t)+4}" text-anchor="end">${f3(t)}</text>`;
  svg += `<line x1="${m.l}" x2="${W-m.r}" y1="${H-m.b}" y2="${H-m.b}" stroke="var(--axis)"/>`;
  if (s.league.sv_pct) svg += `<line x1="${m.l}" x2="${W-m.r}" y1="${Y(s.league.sv_pct)}" y2="${Y(s.league.sv_pct)}" stroke="var(--ink2)" stroke-dasharray="4 4"/>`;
  svg += `<path d="${pts.map((p, k) => (k ? 'L' : 'M') + X(p.i).toFixed(1) + ' ' + Y(p.v).toFixed(1)).join(' ')}" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linejoin="round"/>`;
  svg += `<text x="${m.l}" y="${H-8}">${esc(games[0].date)}</text><text x="${W-m.r}" y="${H-8}" text-anchor="end">${esc(games[games.length-1].date)}</text>`;
  svg += `<line id="xh" y1="${m.t}" y2="${H-m.b}" stroke="var(--axis)" visibility="hidden"/><circle id="xd" r="4" fill="var(--s1)" stroke="var(--surface)" stroke-width="2" visibility="hidden"/>`;
  svg += `<rect id="hit" x="${m.l}" y="0" width="${W-m.l-m.r}" height="${H}" fill="transparent"/></svg>`;
  el.innerHTML = svg;
  const svgEl = el.querySelector('svg'), xh = el.querySelector('#xh'), xd = el.querySelector('#xd');
  el.querySelector('#hit').addEventListener('mousemove', e => {
    const r = svgEl.getBoundingClientRect(); const px = (e.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(pts.length - 1, Math.round((px - m.l) / (W - m.l - m.r) * (pts.length - 1))));
    const p = pts[i]; xh.setAttribute('x1', X(i)); xh.setAttribute('x2', X(i)); xh.setAttribute('visibility', 'visible');
    xd.setAttribute('cx', X(i)); xd.setAttribute('cy', Y(p.v)); xd.setAttribute('visibility', 'visible');
    showTip(e, `<b>${esc(p.x.date)}</b> ${p.x.home?'vs':'@'} ${esc(p.x.opp)} (${p.x.dec||'ND'})<br>Game: ${p.x.sv}/${p.x.sa} saves<br>Rolling 5-game SV%: <b>${f3(p.v)}</b>`);
  });
  el.querySelector('#hit').addEventListener('mouseleave', () => { hideTip(); xh.setAttribute('visibility','hidden'); xd.setAttribute('visibility','hidden'); });
}

function insights() {
  const s = season(); const q = qualified(s); const out = [];
  const lead = (label, key, fmt, higher = true, filter = x => true) => {
    const pool = q.filter(g => key(g) != null && filter(g)).sort((a, b) => (key(b) - key(a)) * (higher ? 1 : -1));
    if (pool.length < 2) return;
    const top = fmt(key(pool[0]));
    const tied = pool.filter(g => fmt(key(g)) === top);
    const scope = `all goalies with ${+$('#mingp').value||0}+ GP`;
    if (tied.length > 1) {
      out.push(`${tied.map(g => `${g.name} (${g.team})`).join(', ').replace(/, ([^,]*)$/, ' and $1')} share the lead among ${scope} in ${label} at ${top}. [${esc(s.name)}]`);
    } else {
      const b = pool[1];
      out.push(`${pool[0].name} (${pool[0].team}) leads ${scope} in ${label} at ${top}, ahead of ${b.name} (${fmt(key(b))}). [${esc(s.name)}]`);
    }
  };
  lead('save percentage', g => g.sv_pct, f3);
  lead('goals-against average', g => g.gaa, f2, false);
  lead('goals saved above expected', g => g.gsax, sgn);
  lead('goals saved above average (GSAA)', g => g.gsaa, sgn);
  lead('high-danger save percentage (min. 20 HD shots)', g => g.zones.high.sv_pct, f3, true, g => g.zones.high.shots >= 20);
  lead('quality-start percentage', g => g.qs_pct, pct);
  lead('shutouts', g => g.so, v => v);
  lead('saves', g => g.sv, v => v);
  const busiest = q.slice().sort((a, b) => b.sa_per60 - a.sa_per60)[0];
  const scopeTxt = () => `goalies with ${+$('#mingp').value||0}+ GP`;
  if (busiest) out.push(`${busiest.name} (${busiest.team}) has faced the most shots per 60 minutes among ${scopeTxt()}: ${f2(busiest.sa_per60)}. [${esc(s.name)}]`);
  const over = q.filter(g => g.dsv_pct != null).sort((a, b) => b.dsv_pct - a.dsv_pct)[0];
  if (over) out.push(`Based on shot locations, ${over.name} (${over.team}) has an expected SV% of ${f3(over.xsv_pct)} and an actual SV% of ${f3(over.loc_sv_pct)} on those same shots: ${rnd(over.dsv_pct*100,1).toFixed(1)} percentage points above expected, the most among ${scopeTxt()}. [${esc(s.name)}]`);
  const allGames = s.goalies.flatMap(g => g.games.map(x => ({...x, name: g.name})));
  const bySaves = allGames.slice().sort((a, b) => b.sv - a.sv).slice(0, 5);
  const byGsax = allGames.filter(x => x.gsax != null).sort((a, b) => b.gsax - a.gsax).slice(0, 5);
  const shutouts = allGames.filter(x => x.so);
  return `<div class="card"><h2>Post ideas: ${esc(s.name)}</h2><p class="note">Auto-written from the data. Every number is from the same dataset as the leaderboard; double-check the "min. GP" filter before posting a "leads the league" claim.</p>
    ${out.map(t => `<div class="insight"><span>${t}</span><button class="btn cp">Copy</button></div>`).join('')}</div>
    <div class="grid2">
      <div class="card"><h2>Most saves in a game</h2><table><thead><tr><th class="l">Goalie</th><th class="l">Date</th><th class="l">Opp</th><th>Saves</th><th>SA</th><th class="l">Dec</th></tr></thead><tbody>
      ${bySaves.map(x => `<tr><td class="l">${esc(x.name)}</td><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td>${x.sv}</td><td>${x.sa}</td><td class="l">${x.dec}</td></tr>`).join('')}</tbody></table></div>
      <div class="card"><h2>Best single-game GSAx</h2><table><thead><tr><th class="l">Goalie</th><th class="l">Date</th><th class="l">Opp</th><th>SV/SA</th><th>xGA</th><th>GSAx</th></tr></thead><tbody>
      ${byGsax.map(x => `<tr><td class="l">${esc(x.name)}</td><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td>${x.sv}/${x.sa}</td><td>${f2(x.xga)}</td><td class="pos">${sgn(x.gsax)}</td></tr>`).join('')}</tbody></table></div>
      <div class="card"><h2>Shutouts (${shutouts.length})</h2><table><thead><tr><th class="l">Goalie</th><th class="l">Date</th><th class="l">Opp</th><th>Saves</th></tr></thead><tbody>
      ${shutouts.map(x => `<tr><td class="l">${esc(x.name)}</td><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td>${x.sv}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
}

function method() {
  const m = DATA.model, d = DATA.definitions;
  return `<div class="card"><h2>Downloads (CSV)</h2><p class="note">For Canva, Sheets or Numbers. Same numbers as this dashboard.</p>
    ${(DATA.csv_files || []).map(f => `<a href="csv/${encodeURIComponent(f)}" download>${esc(f)}</a>`).join('<br>')}</div>
    <div class="card"><h2>Where the data comes from</h2>
    <p>All data comes from the league's official stats provider (HockeyTech/LeagueStat), the same feed thepwhl.com displays. Raw responses are saved in <code>data/raw</code> so any number can be traced to the source.</p>
    <p><b>Official numbers</b> (GP, W/L, SA, SV, GA, SV%, GAA, SO, shootout) are the league's season totals. <b>Calculated numbers</b> (quality starts, xGA, GSAx, danger zones, splits) come from the official game summaries and play-by-play.</p></div>
    <div class="card"><h2>Definitions</h2><ul>
      <li><b>Quality start (QS)</b>: ${esc(d.quality_start)}.</li><li><b>Really bad start (RBS)</b>: ${esc(d.really_bad_start)}.</li>
      <li><b>GSAA</b>: ${esc(d.gsaa)}. In a date range it uses the league SV% over that range.</li>
      <li><b>xGA / GSAx</b>: ${esc(d.gsax)}. Positive GSAx = better than an average goalie on the same shots.</li>
      <li><b>High danger</b>: ${esc(d.high_danger)}. <b>Medium</b>: ${esc(d.medium_danger)}.</li>
      <li><b>HockeyTech quality chance</b>: ${esc(d.ht_quality)}.</li>
      <li><b>ixG (skaters)</b>: ${esc(d.ixg)}. <b>GAx</b>: ${esc(d.gax)}.</li>
      <li><b>Primary points (P1)</b>: ${esc(d.primary_points)}. <b>EVP</b>: points on goals that were neither power-play nor shorthanded (includes empty-net and 3-on-3 OT goals).</li>
      <li><b>TOI / P/60</b>: ${esc(d.toi)}.</li>
      <li><b>Point streaks</b>: consecutive games played with a point. "Active" means her most recent game was also her team's most recent game.</li>
      <li><b>Date ranges</b>: totals are rebuilt from every game in the range (box scores and play-by-play). Choosing a whole season's dates gives exactly the season numbers. Ice time, P/60, shootouts, empty-net goals against, OT/empty-net/first goals and shot-type/period splits exist only as season totals, so they show "–" or "season view only". Quality starts still use that season's league-average SV%.</li></ul></div>
    <div class="card"><h2>Expected-goals model</h2><p class="note">Logistic regression on ${m.n_shots.toLocaleString()} PWHL shots on goal (all regular seasons and playoffs; goal rate ${pct(m.goal_rate)}). Log-loss ${m.log_loss.toFixed(4)} vs ${m.log_loss_baseline.toFixed(4)} for a model that ignores shot details (lower is better).</p>
      <div class="grid2"><div><b>Calibration (shots grouped by predicted xG)</b><table><thead><tr><th>Group</th><th>Shots</th><th>Predicted goal %</th><th>Actual goal %</th></tr></thead><tbody>
      ${m.deciles.map((x, i) => `<tr><td>${i+1}</td><td>${x.n}</td><td>${pct(x.expected)}</td><td>${pct(x.actual)}</td></tr>`).join('')}</tbody></table></div>
      <div><b>Shooting % by distance</b><table><thead><tr><th class="l">Distance</th><th>Shots</th><th>Goal %</th></tr></thead><tbody>
      ${m.by_distance.map(x => `<tr><td class="l">${x.bin}</td><td>${x.n}</td><td>${pct(x.shooting_pct)}</td></tr>`).join('')}</tbody></table>
      <p class="sub">Weights: ${Object.entries(m.weights).map(([k, v]) => `${esc(k)} ${v.toFixed(3)}`).join(' · ')}</p></div></div></div>
    <div class="card"><h2>Validation report</h2><p class="note">Generated by <code>python -m pwhl validate</code>: compares the league's season totals with the sum of every game summary, and play-by-play shots with box-score shots.</p><pre>${esc(DATA.validation)}</pre></div>`;
}

// ================= skaters =================
const mmss = v => v == null ? '–' : `${Math.floor(v / 60)}:${String(Math.floor(v % 60)).padStart(2, '0')}`;
const sgn1 = v => v == null ? '–' : (v > 0 ? '+' : '') + v;
const SCOLS = [
  ['name','Player','l', p => `<b>${esc(p.name)}</b>${p.rookie ? ' <span class="sub">R</span>' : ''}`],
  ['team','Team','l', p => esc(p.team)], ['pos','Pos','l'],
  ['gp','GP'], ['g','G'], ['a','A'], ['pts','PTS'], ['pts_gp','P/GP',0,p=>f2(p.pts_gp)],
  ['pm','+/-',0,p=>sgn1(p.pm)], ['pim','PIM'], ['sog','SOG'], ['sh_pct','SH%',0,p=>pct(p.sh_pct)],
  ['ppp','PPP'], ['shp','SHP'], ['gwg','GWG'], ['primary_pts','P1',0], ['ev_pts','EVP'],
  ['toi_gp','TOI/GP',0,p=>mmss(p.toi_gp)], ['pts60','P/60',0,p=>f2(p.pts60)],
  ['ixg','ixG',0,p=>f2(p.ixg)], ['gax','GAx',0,p=>`<span class="${cls(p.gax)}">${sgn(p.gax)}</span>`],
  ['hits','HIT'], ['blocks','BLK'], ['fo_pct','FO%',0,p=>p.foa >= 20 ? pct(p.fo_pct) : '–', p => p.foa >= 20 ? p.fo_pct : null],
  ['best_pt_streak','Pt streak',0],
];
const STITLES = {pts_gp:'Points per game', pm:'Plus/minus', sog:'Shots on goal', sh_pct:'Shooting % (goals ÷ shots on goal)',
  ppp:'Power-play points', shp:'Shorthanded points', gwg:'Game-winning goals', primary_pts:'Primary points: goals + first assists',
  ev_pts:'Even-strength points', toi_gp:'Average ice time per game (league-published)', pts60:'Points per 60 minutes of ice time',
  ixg:'Individual expected goals from her shot locations', gax:'Goals above expected: goals minus ixG on tracked shots',
  fo_pct:'Faceoff win % (min. 20 faceoffs)', best_pt_streak:'Longest point streak (games)', hits:'Hits', blocks:'Blocked shots'};

function sortRows(rows, cols) {
  const col = cols.find(c => c[0] === state.sort) || cols[6];
  const key = col[4] || (p => p[col[0]]);
  return rows.sort((a, b) => { const x = key(a), y = key(b);
    if (x == null) return 1; if (y == null) return -1;
    return (typeof x === 'string' ? x.localeCompare(y) : x - y) * state.dir; });
}

function sLeaders() {
  const s = season(); const rows = sortRows(squalified(s).slice(), SCOLS);
  return `<div class="card"><h2>${esc(s.name)} skater leaderboard</h2>
    <p class="note">${rows.length} ${scopeDesc()}. League shooting % ${pct(s.league.sh_pct)}.${rangeNote(s)}${s.isRange ? ' TOI/GP and P/60 exist only as season totals, so they show – here.' : ''}
    GP through FO% are official league numbers except P1, EVP, P/60, ixG and GAx, which are calculated here. Hover a column for its meaning.
    <button class="btn" id="csv">Copy as CSV</button></p>
    <div class="scroll"><table><thead><tr>
    ${SCOLS.map(c => `<th class="${c[2]||''} ${state.sort===c[0]?'sorted':''}" data-k="${c[0]}" title="${STITLES[c[0]]||''}">${c[1]}${state.sort===c[0]?(state.dir>0?' ▲':' ▼'):''}</th>`).join('')}
    </tr></thead><tbody>
    ${rows.map(p => `<tr class="click" data-p="${p.player_id}">${SCOLS.map(c => `<td class="${c[2]||''}">${c[3] ? c[3](p) : (p[c[0]] ?? '–')}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div></div>`;
}

function sRank(s, p, key, higher = true) {
  const pool = squalified(s).filter(x => key(x) != null);
  if (!pool.includes(p) || key(p) == null) return '';
  return `#${pool.filter(x => higher ? key(x) > key(p) : key(x) < key(p)).length + 1} of ${pool.length} ${scopeDesc().split(' with')[0]}`;
}

function gameRows(p) { const C = DATA.skater_game_cols; return p._rows || p.games.map(r => Object.fromEntries(C.map((c, i) => [c, r[i]]))); }

function sProfile() {
  const s = season(); const p = s.skaters.find(x => x.player_id === state.skater) || squalified(s)[0];
  if (!p) return '<div class="card">No player matches the filters.</div>';
  state.skater = p.player_id;
  const streak = s.isRange ? `longest in range · ${p.cur_pt_streak} at range end` : p.cur_pt_streak == null ? `longest in a season` : s.complete
    ? `longest · ended season on ${p.cur_pt_streak}` : `longest · current ${p.cur_pt_streak}${p.streak_active ? '' : ' (not active)'}`;
  const tiles = [
    ['Points', p.pts, sRank(s, p, x => x.pts)], ['Goals', p.g, sRank(s, p, x => x.g)],
    ['Assists', p.a, sRank(s, p, x => x.a)], ['Points / game', f2(p.pts_gp), sRank(s, p, x => x.pts_gp)],
    ['Power-play points', p.ppp, sRank(s, p, x => x.ppp)],
    ['Shooting %', pct(p.sh_pct), `${p.g} G on ${p.sog} SOG · league ${pct(s.league.sh_pct)}`],
    ['Goals above expected', sgn(p.gax), p.ixg != null ? `${p.loc_goals} G vs ${f2(p.ixg)} ixG` : ''],
    ['Ice time / game', mmss(p.toi_gp), s.isRange ? 'season view only' : p.pts60 != null ? `${f2(p.pts60)} points per 60` : ''],
    ['Point streak', p.best_pt_streak, streak],
    p.foa >= 20 ? ['Faceoffs', pct(p.fo_pct), `${p.fow}/${p.foa} won`] : ['Hits / blocks', `${p.hits} / ${p.blocks}`, sRank(s, p, x => x.hits + x.blocks) + ' combined'],
  ];
  const per = p.pts_by_period;
  return `<div class="profile-head">${p.image ? `<img src="${esc(p.image)}" alt="">` : ''}
      <div><h1>${esc(p.name)}</h1><div class="sub">${esc(p.team)} · ${p.pos === 'D' ? 'Defender' : 'Forward'} · ${esc(s.name)} · shoots ${esc(p.shoots||'?')} · ${esc(p.hometown||'')}${p.rookie?' · rookie':''}</div>
      <div class="sub">${p.gp} GP · ${p.g} G · ${p.a} A · ${p.pts} PTS · ${sgn1(p.pm)} · ${p.pim} PIM</div></div></div>
    <div class="tiles">${tiles.map(t => `<div class="tile"><div class="k">${t[0]}</div><div class="v">${t[1]}</div><div class="r">${t[2]||'&nbsp;'}</div></div>`).join('')}</div>
    <p class="sub">Ranks are among ${scopeDesc()} (change Position / Rookies / Min. GP above). Location-based stats cover ${p.loc_shots} of ${p.sog} shots on goal${p.loc_coverage != null ? ` (${pct(p.loc_coverage)})` : ''}.</p>
    <div class="grid2" style="margin-top:16px">
      <div class="card"><h2>Shots on goal, by location</h2><p class="note">Every tracked shot on goal by ${esc(p.last_name||p.name)}, attacking the net on the right${p.avg_shot_dist != null ? `. Average distance ${rnd(p.avg_shot_dist, 1).toFixed(1)} ft` : ''}. Empty-net shots excluded.</p>
        <div class="legend"><span><span class="sw" style="background:var(--s1)"></span>Shot on goal</span><span><span class="sw" style="background:var(--s2)"></span>Goal</span></div>
        <div id="rink"></div></div>
      <div class="card"><h2>${s.isRange ? 'Points through the range' : 'Points through the season'}</h2><p class="note">Cumulative points by game.</p><div id="roll"></div></div>
    </div>
    <div class="grid2">
      <div class="card"><h2>How the points came</h2><p class="note">From the official play-by-play (reconciled with official totals).</p><table><tbody>
        <tr><td class="l">Goals</td><td>${p.g}</td><td class="l">First assists</td><td>${p.a1}</td></tr>
        <tr><td class="l">Second assists</td><td>${p.a2}</td><td class="l">Primary points</td><td>${p.primary_pts}</td></tr>
        <tr><td class="l">Even strength</td><td>${p.ev_pts}</td><td class="l">Power play</td><td>${p.ppp}</td></tr>
        <tr><td class="l">Shorthanded</td><td>${p.shp}</td><td class="l">Game-winning goals</td><td>${p.gwg}</td></tr>
        <tr><td class="l">Points in 1st / 2nd / 3rd / OT</td><td colspan="3" class="l">${per.join(' / ')}</td></tr>
        <tr><td class="l">OT goals · EN goals · first goals</td><td colspan="3" class="l">${s.isRange ? 'season view only' : `${p.otg} · ${p.eng} · ${p.first_goals}`}</td></tr>
        <tr><td class="l">Multi-point games · hat tricks</td><td colspan="3" class="l">${p.multi_pt_games} · ${p.hat_tricks}</td></tr>
        <tr><td class="l">Longest goal streak</td><td colspan="3" class="l">${p.best_g_streak} game${p.best_g_streak === 1 ? '' : 's'}</td></tr>
      </tbody></table></div>
      <div class="card"><h2>Shooting</h2><p class="note">ixG = expected goals from shot location, angle, rebound and type.</p><table><tbody>
        <tr><td class="l">Shots on goal (per game)</td><td>${p.sog} (${f2(p.sog_gp)})</td></tr>
        <tr><td class="l">Expected goals (ixG)</td><td>${f2(p.ixg)}</td></tr>
        <tr><td class="l">Goals on those shots</td><td>${p.loc_goals ?? '–'}</td></tr>
        <tr><td class="l">Goals above expected</td><td class="${cls(p.gax)}">${sgn(p.gax)}</td></tr>
        <tr><td class="l">Average xG per shot</td><td>${p.ixg_per_shot != null ? rnd(p.ixg_per_shot, 3).toFixed(3) : '–'}</td></tr>
        <tr><td class="l">High-danger shots (share)</td><td>${p.hd_shots} (${pct(p.hd_share)})</td></tr>
        <tr><td class="l">High-danger goals</td><td>${p.hd_goals}</td></tr>
        <tr><td class="l">Rebound goals</td><td>${p.rebound_goals}</td></tr>
      </tbody></table></div>
      <div class="card"><h2>By shot type</h2>${!p.shot_types ? '<p class="note">Shown in the whole-season view.</p>' : `<p class="note">As recorded by league scorers.</p><table><thead><tr><th class="l"></th><th>Shots</th><th>Goals</th><th>SH%</th></tr></thead><tbody>
        ${Object.entries(p.shot_types).map(([k, v]) => `<tr><td class="l">${esc(k)}</td><td>${v.shots}</td><td>${v.goals}</td><td>${pct(v.goals / v.shots)}</td></tr>`).join('')}</tbody></table>`}</div>
      <div class="card"><h2>Physical &amp; faceoffs</h2><p class="note">Official league totals.</p><table><tbody>
        <tr><td class="l">Hits</td><td>${p.hits}</td><td class="l">Blocked shots</td><td>${p.blocks}</td></tr>
        <tr><td class="l">Penalty minutes</td><td>${p.pim}</td><td class="l">Minors / majors</td><td>${p.minors == null ? '–' : `${p.minors} / ${p.majors}`}</td></tr>
        <tr><td class="l">Faceoffs won</td><td>${p.fow}/${p.foa}</td><td class="l">FO%</td><td>${pct(p.fo_pct)}</td></tr>
        <tr><td class="l">Shootout</td><td colspan="3" class="l">${s.isRange ? 'season view only' : p.so_att ? `${p.so_g} goals on ${p.so_att} attempts` : 'no attempts'}</td></tr>
      </tbody></table></div>
    </div>
    ${p.games.length ? `<div class="card"><h2>Game log</h2><p class="note">A1 = first assists.</p><div class="scroll"><table><thead><tr><th class="l">Date</th><th class="l">Opp</th><th>G</th><th>A</th><th>A1</th><th>PTS</th><th>+/-</th><th>SOG</th><th>HIT</th><th>BLK</th><th>FO</th><th>PIM</th><th>${s.isRange ? 'Range pts' : 'Season pts'}</th></tr></thead><tbody>
      ${gameRows(p).reverse().map(x => `<tr><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td>${x.g}</td><td>${x.a}</td><td>${x.a1}</td><td><b>${x.g + x.a}</b></td><td>${sgn1(x.pm)}</td><td>${x.sog}</td><td>${x.hits}</td><td>${x.blk}</td><td>${x.foa ? `${x.fow}/${x.foa}` : ''}</td><td>${x.pim}</td><td>${x.cum_pts}</td></tr>`).join('')}
      </tbody></table></div></div>` : `<div class="card"><p class="note">Career view: game logs are on each season's page (${p.seasons_played} season${p.seasons_played === 1 ? '' : 's'}).</p></div>`}`;
}

function drawCum(p) {
  const el = $('#roll'); const games = gameRows(p);
  if (games.length < 2) { el.innerHTML = '<p class="sub">Season game-by-game chart is available on single-season pages.</p>'; return; }
  const W = 520, H = 260, m = {l: 36, r: 12, t: 10, b: 28};
  const hi = Math.max(4, games[games.length - 1].cum_pts);
  const X = i => m.l + (W - m.l - m.r) * i / (games.length - 1), Y = v => m.t + (H - m.t - m.b) * (1 - v / hi);
  const step = hi <= 10 ? 2 : hi <= 25 ? 5 : 10;
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Cumulative points">`;
  for (let t = 0; t <= hi; t += step) svg += `<line x1="${m.l}" x2="${W-m.r}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--grid)"/><text x="${m.l-6}" y="${Y(t)+4}" text-anchor="end">${t}</text>`;
  svg += `<line x1="${m.l}" x2="${W-m.r}" y1="${H-m.b}" y2="${H-m.b}" stroke="var(--axis)"/>`;
  svg += `<path d="${games.map((g, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(g.cum_pts).toFixed(1)).join(' ')}" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linejoin="round"/>`;
  svg += `<text x="${m.l}" y="${H-8}">${esc(games[0].date)}</text><text x="${W-m.r}" y="${H-8}" text-anchor="end">${esc(games[games.length-1].date)}</text>`;
  svg += `<line id="xh" y1="${m.t}" y2="${H-m.b}" stroke="var(--axis)" visibility="hidden"/><circle id="xd" r="4" fill="var(--s1)" stroke="var(--surface)" stroke-width="2" visibility="hidden"/>`;
  svg += `<rect id="hit" x="${m.l}" y="0" width="${W-m.l-m.r}" height="${H}" fill="transparent"/></svg>`;
  el.innerHTML = svg;
  const svgEl = el.querySelector('svg'), xh = el.querySelector('#xh'), xd = el.querySelector('#xd');
  el.querySelector('#hit').addEventListener('mousemove', e => {
    const r = svgEl.getBoundingClientRect(); const px = (e.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(games.length - 1, Math.round((px - m.l) / (W - m.l - m.r) * (games.length - 1))));
    const g = games[i]; xh.setAttribute('x1', X(i)); xh.setAttribute('x2', X(i)); xh.setAttribute('visibility', 'visible');
    xd.setAttribute('cx', X(i)); xd.setAttribute('cy', Y(g.cum_pts)); xd.setAttribute('visibility', 'visible');
    showTip(e, `<b>${esc(g.date)}</b> ${g.home?'vs':'@'} ${esc(g.opp)}<br>Game: ${g.g} G, ${g.a} A<br>Running total: <b>${g.cum_pts} points</b> in ${i + 1} GP`);
  });
  el.querySelector('#hit').addEventListener('mouseleave', () => { hideTip(); xh.setAttribute('visibility','hidden'); xd.setAttribute('visibility','hidden'); });
}

function leaderLine(pool, label, key, fmt, higher, sname) {
  pool = pool.filter(p => key(p) != null).sort((a, b) => (key(b) - key(a)) * (higher ? 1 : -1));
  if (pool.length < 2) return null;
  const top = fmt(key(pool[0])); const tied = pool.filter(p => fmt(key(p)) === top);
  if (tied.length > 1) return `${tied.map(p => `${p.name} (${p.team})`).join(', ').replace(/, ([^,]*)$/, ' and $1')} share the lead among ${scopeDesc()} in ${label} with ${top}. [${esc(sname)}]`;
  return `${pool[0].name} (${pool[0].team}) leads ${scopeDesc()} in ${label} with ${top}, ahead of ${pool[1].name} (${fmt(key(pool[1]))}). [${esc(sname)}]`;
}

function sInsights() {
  const s = season(); const q = squalified(s); const n = v => String(v);
  const L = (...a) => leaderLine(q, ...a, s.name);
  const out = [
    L('points', p => p.pts, n, true), L('goals', p => p.g, n, true), L('assists', p => p.a, n, true),
    L('points per game', p => p.pts_gp, f2, true), L('primary points (goals + first assists)', p => p.primary_pts, n, true),
    L('power-play points', p => p.ppp, n, true), L('even-strength points', p => p.ev_pts, n, true),
    L('game-winning goals', p => p.gwg, n, true), L('plus/minus', p => p.pm, sgn1, true),
    leaderLine(q.filter(p => p.sog >= 30), 'shooting percentage (min. 30 shots)', p => p.sh_pct, pct, true, s.name),
    L('goals above expected', p => p.gax, sgn, true), L('individual expected goals (ixG)', p => p.ixg, f2, true),
    L('shots on goal', p => p.sog, n, true), L('hits', p => p.hits, n, true), L('blocked shots', p => p.blocks, n, true),
    leaderLine(q.filter(p => p.foa >= 100), 'faceoff win % (min. 100 faceoffs)', p => p.fo_pct, pct, true, s.name),
    leaderLine(q.filter(p => p.toi_gp), 'average ice time', p => p.toi_gp, mmss, true, s.name),
    L('longest point streak', p => p.best_pt_streak, v => `${v} games`, true),
  ].filter(Boolean);
  const active = s.isRange ? [] : s.skaters.filter(p => p.streak_active && p.cur_pt_streak >= 3).sort((a, b) => b.cur_pt_streak - a.cur_pt_streak);
  for (const p of active.slice(0, 5)) out.push(s.complete
    ? `${p.name} (${p.team}) finished the ${esc(s.name)} on a ${p.cur_pt_streak}-game point streak.`
    : `${p.name} (${p.team}) has an active ${p.cur_pt_streak}-game point streak. [${esc(s.name)}]`);
  const all = s.skaters.flatMap(p => gameRows(p).map(x => ({...x, name: p.name, team: p.team})));
  const hats = all.filter(x => x.g >= 3);
  const big = all.filter(x => x.g + x.a >= 3).sort((a, b) => (b.g + b.a) - (a.g + a.a) || b.g - a.g).slice(0, 10);
  const gt = (rows, head, f) => `<table><thead><tr>${head.map(h => `<th class="l">${h}</th>`).join('')}</tr></thead><tbody>${rows.map(f).join('') || '<tr><td class="l">None yet</td></tr>'}</tbody></table>`;
  return `<div class="card"><h2>Post ideas: ${esc(s.name)} skaters</h2><p class="note">Auto-written from the data. Leader lines follow the filters above (${scopeDesc()}); set Position to Defenders or tick Rookies for more angles.</p>
    ${out.map(t => `<div class="insight"><span>${t}</span><button class="btn cp">Copy</button></div>`).join('')}</div>
    <div class="grid2">
      <div class="card"><h2>Hat tricks (${hats.length})</h2>${gt(hats, ['Player','Date','Opp','G','A'], x => `<tr><td class="l">${esc(x.name)} (${esc(x.team)})</td><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td class="l">${x.g}</td><td class="l">${x.a}</td></tr>`)}</div>
      <div class="card"><h2>Biggest single games (3+ points)</h2>${gt(big, ['Player','Date','Opp','G-A-P'], x => `<tr><td class="l">${esc(x.name)} (${esc(x.team)})</td><td class="l">${esc(x.date)}</td><td class="l">${x.home?'vs':'@'} ${esc(x.opp)}</td><td class="l">${x.g}-${x.a}-${x.g + x.a}</td></tr>`)}</div>
    </div>`;
}

function render() {
  const s = season();
  document.body.classList.toggle('skaters', state.mode === 'skaters');
  document.querySelectorAll('#mode button').forEach(b => b.classList.toggle('on', b.dataset.m === state.mode));
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === state.tab));
  if (state.mode === 'skaters') return renderSkaters(s);
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === state.tab));
  const gsel = $('#goalie'); const list = s.goalies.slice().sort((a, b) => a.name.localeCompare(b.name));
  gsel.innerHTML = list.map(g => `<option value="${g.player_id}" ${g.player_id===state.goalie?'selected':''}>${esc(g.name)} (${esc(g.team)})</option>`).join('');
  if (!list.find(g => g.player_id === state.goalie) && list.length) state.goalie = (qualified(s)[0] || list[0]).player_id, gsel.value = state.goalie;
  const main = $('#main');
  main.innerHTML = state.tab === 'leaders' ? leaders() : state.tab === 'profile' ? profile() : state.tab === 'insights' ? insights() : method();
  if (state.tab === 'profile') { const g = s.goalies.find(x => x.player_id === state.goalie); if (g) { drawRink(g.shot_map); drawRoll(g, s); } }
  bindCommon(['gaa','name','team','ga','l','rbs','xga']);
}

function renderSkaters(s) {
  const sel = $('#goalie'); const list = s.skaters.slice().sort((a, b) => a.name.localeCompare(b.name));
  if (!list.find(p => p.player_id === state.skater) && list.length) state.skater = (squalified(s)[0] || list[0]).player_id;
  sel.innerHTML = list.map(p => `<option value="${p.player_id}" ${p.player_id===state.skater?'selected':''}>${esc(p.name)} (${esc(p.team)})</option>`).join('');
  const main = $('#main');
  main.innerHTML = state.tab === 'leaders' ? sLeaders() : state.tab === 'profile' ? sProfile() : state.tab === 'insights' ? sInsights() : method();
  if (state.tab === 'profile') { const p = s.skaters.find(x => x.player_id === state.skater); if (p) { drawRink(p.shot_map, 'Shot on goal', 'Goal'); drawCum(p); } }
  bindCommon(['name','team','pos','pim']);
}

function bindCommon(ascCols) {
  const main = $('#main');
  main.querySelectorAll('th[data-k]').forEach(th => th.onclick = () => {
    state.dir = state.sort === th.dataset.k ? -state.dir : (ascCols.includes(th.dataset.k) ? 1 : -1);
    state.sort = th.dataset.k; render(); });
  main.querySelectorAll('tr[data-p]').forEach(tr => tr.onclick = () => {
    state[state.mode === 'skaters' ? 'skater' : 'goalie'] = +tr.dataset.p; state.tab = 'profile'; render(); });
  main.querySelectorAll('.cp').forEach(b => b.onclick = () => { navigator.clipboard.writeText(b.previousElementSibling.textContent); b.textContent = 'Copied'; });
  const csv = $('#csv'); if (csv) csv.onclick = () => {
    const rows = [...main.querySelectorAll('table tr')].map(tr => [...tr.children].map(c => '"' + c.textContent.replace(/[▲▼]/g,'').trim().replace(/"/g,'""') + '"').join(','));
    navigator.clipboard.writeText(rows.join('\n')); csv.textContent = 'Copied'; };
}

function init() {
  const sel = $('#season');
  sel.innerHTML = DATA.seasons.filter(s => s.goalies.length).map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join('');
  const firstReg = DATA.seasons.find(s => s.kind === 'regular' && s.final_games > 0);
  state.season = (firstReg || DATA.seasons[0]).id; sel.value = state.season;
  $('#mingp').value = defaultMin(season());
  sel.onchange = () => { state.season = sel.value; state.range = null; $('#preset').value = ''; $('#dates').hidden = true;
    $('#mingp').value = defaultMin(season()); render(); };
  const setRange = r => {
    state.range = r; $('#dates').hidden = !r;
    if (r) { const [lo, hi] = extent(baseSeason()); for (const id of ['#from', '#to']) { $(id).min = lo || ''; $(id).max = hi || ''; }
      $('#from').value = r.from; $('#to').value = r.to; }
    $('#mingp').value = defaultMin(season()); render();
  };
  $('#preset').onchange = () => {
    const v = $('#preset').value, [lo, hi] = extent(baseSeason());
    if (!v || !hi) return setRange(null);
    if (v === 'custom') return setRange(state.range || {from: lo, to: hi});
    const f = addDays(hi, 1 - +v);  // the last N days, ending on the season's latest game
    setRange({from: f < lo ? lo : f, to: hi});
  };
  $('#from').onchange = $('#to').onchange = () => {
    let f = $('#from').value, t = $('#to').value; if (!f || !t) return;
    if (f > t) [f, t] = [t, f];
    $('#preset').value = 'custom'; setRange({from: f, to: t});
  };
  $('#mingp').oninput = render;
  $('#pos').onchange = render; $('#rookies').onchange = render;
  $('#goalie').onchange = e => { state[state.mode === 'skaters' ? 'skater' : 'goalie'] = +e.target.value; state.tab = 'profile'; render(); };
  document.querySelectorAll('#mode button').forEach(b => b.onclick = () => {
    if (state.mode === b.dataset.m) return;
    state.mode = b.dataset.m; $('#mingp').value = defaultMin(season()); render(); });
  document.querySelectorAll('nav button').forEach(b => b.onclick = () => { state.tab = b.dataset.tab; render(); });
  $('#sub').textContent = `Data updated ${DATA.last_update || '?'} · official PWHL stats feed`;
  const ok = /RESULT: all official totals reconcile/.test(DATA.validation);
  const vb = $('#vbadge'); vb.textContent = ok ? '✓ Validated against official totals' : '⚠ Validation issues: see Data & methods';
  vb.style.color = ok ? 'var(--good)' : 'var(--bad)';
  render();
}
init();
</script>
</body>
</html>
"""
