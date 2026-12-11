"""Shot geometry and a simple, transparent expected-goals (xG) model.

HockeyTech shot coordinates are on a 600 x 300 rink image (x along the length).
We convert to feet assuming a standard 200 ft x 85 ft rink, nets on the goal
lines 11 ft from each end, and work out which net a team is attacking in each
period from where the majority of its shots come from.

The xG model is a logistic regression fitted on every PWHL shot on goal with a
known goalie (shootouts and penalty shots excluded). Features: distance,
angle, rebound (shot within 3 s of a teammate's previous shot), and shot type.
It is intentionally simple and explainable.
"""
from __future__ import annotations

import math
import sqlite3
from collections import defaultdict

X_SCALE = 600 / 200.0  # units per foot along the rink
Y_SCALE = 300 / 85.0   # units per foot across the rink
NET_LEFT_X = 11 * X_SCALE
NET_RIGHT_X = 600 - 11 * X_SCALE
NET_Y = 150

SHOT_TYPES = {1: "Snap", 2: "Wrist", 3: "Slap", 4: "Backhand", 5: "Unspecified", 6: "Tip"}
TYPE_FEATURES = [1, 3, 4, 5, 6]  # wrist (2) is the baseline

# Danger zones (feet from the net / degrees from the centre line).
HIGH_DANGER = dict(max_dist=22.0, max_angle=45.0)
MEDIUM_DANGER = dict(max_dist=40.0, max_angle=60.0)


def danger_zone(dist: float, angle: float) -> str:
    if dist <= HIGH_DANGER["max_dist"] and angle <= HIGH_DANGER["max_angle"]:
        return "high"
    if dist <= MEDIUM_DANGER["max_dist"] and angle <= MEDIUM_DANGER["max_angle"]:
        return "medium"
    return "low"


def load_shots(con: sqlite3.Connection) -> list[dict]:
    """All shots with geometry, rebound flag and the game's pxp coverage status."""
    rows = [dict(r) for r in con.execute("""
        SELECT s.*, se.playoff, se.preseason
        FROM shots s JOIN seasons se USING(season_id)
        ORDER BY s.game_id, s.game_sec, s.event_id""")]

    # attacking direction per (game, period, team)
    side = defaultdict(list)
    for r in rows:
        if r["x"] is not None:
            side[(r["game_id"], r["period"], r["team_id"])].append(r["x"])
    attack_right = {k: (sum(v) / len(v)) > 300 for k, v in side.items()}

    last_shot = {}
    for r in rows:
        r["dist"] = r["angle"] = r["zone"] = None
        if r["x"] is not None and r["y"] is not None:
            right = attack_right.get((r["game_id"], r["period"], r["team_id"]), r["x"] > 300)
            r["attack_right"] = right
            net_x = NET_RIGHT_X if right else NET_LEFT_X
            dx = (net_x - r["x"]) if right else (r["x"] - net_x)  # >0 in front of the net
            dx_ft = dx / X_SCALE
            dy_ft = abs(r["y"] - NET_Y) / Y_SCALE
            r["dist"] = math.hypot(dx_ft, dy_ft)
            r["angle"] = math.degrees(math.atan2(dy_ft, dx_ft))  # 0 = straight on, >90 = behind
            r["zone"] = danger_zone(r["dist"], r["angle"])
        key = (r["game_id"], r["period"], r["team_id"])
        prev = last_shot.get(key)
        r["rebound"] = int(prev is not None and r["game_sec"] is not None
                           and 0 <= r["game_sec"] - prev <= 3)
        if r["game_sec"] is not None:
            last_shot[key] = r["game_sec"]
    return rows


def _features(r: dict) -> list[float]:
    d = r["dist"]
    f = [1.0, d / 10.0, (d / 10.0) ** 2, r["angle"] / 45.0, float(r["rebound"])]
    f += [1.0 if r["shot_type"] == t else 0.0 for t in TYPE_FEATURES]
    return f


FEATURE_NAMES = ["intercept", "distance/10ft", "(distance/10ft)^2", "angle/45deg", "rebound"] + \
    [f"type:{SHOT_TYPES[t]}" for t in TYPE_FEATURES]


def _solve(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        for k in range(c, n + 1):
            M[c][k] /= piv
        for r in range(n):
            if r != c and M[r][c]:
                fac = M[r][c]
                for k in range(c, n + 1):
                    M[r][k] -= fac * M[c][k]
    return [M[i][n] for i in range(n)]


def fit(shots: list[dict], ridge: float = 1.0, iters: int = 25) -> list[float]:
    """Logistic regression by Newton/IRLS with a light ridge penalty."""
    data = [(_features(r), r["is_goal"]) for r in shots]
    k = len(FEATURE_NAMES)
    w = [0.0] * k
    for _ in range(iters):
        H = [[0.0] * k for _ in range(k)]
        g = [0.0] * k
        for x, y in data:
            z = sum(wi * xi for wi, xi in zip(w, x))
            p = 1.0 / (1.0 + math.exp(-max(min(z, 30), -30)))
            s = p * (1 - p)
            for i in range(k):
                g[i] += (y - p) * x[i]
                xi_s = x[i] * s
                Hi = H[i]
                for j in range(i, k):
                    Hi[j] += xi_s * x[j]
        for i in range(k):
            for j in range(i):
                H[i][j] = H[j][i]
            if i:  # don't penalise the intercept
                H[i][i] += ridge
                g[i] -= ridge * w[i]
        step = _solve(H, g)
        w = [wi + si for wi, si in zip(w, step)]
        if max(abs(s) for s in step) < 1e-7:
            break
    return w


def predict(w: list[float], r: dict) -> float:
    z = sum(wi * xi for wi, xi in zip(w, _features(r)))
    return 1.0 / (1.0 + math.exp(-z))


def model_shots(con: sqlite3.Connection) -> tuple[list[dict], list[float], dict]:
    """Return shots annotated with xg, the weights, and model diagnostics."""
    shots = load_shots(con)
    usable = [r for r in shots if r["goalie_id"] and r["dist"] is not None
              and r["angle"] is not None and not r["preseason"]]
    w = fit(usable)
    for r in shots:
        r["xg"] = predict(w, r) if (r["dist"] is not None and r["angle"] is not None) else None

    # diagnostics: calibration by decile and log-loss vs. a constant model
    base = sum(r["is_goal"] for r in usable) / max(len(usable), 1)
    ll = ll0 = 0.0
    for r in usable:
        p = min(max(r["xg"], 1e-9), 1 - 1e-9)
        ll -= r["is_goal"] * math.log(p) + (1 - r["is_goal"]) * math.log(1 - p)
        ll0 -= r["is_goal"] * math.log(base) + (1 - r["is_goal"]) * math.log(1 - base)
    srt = sorted(usable, key=lambda r: r["xg"])
    deciles = []
    for i in range(10):
        chunk = srt[i * len(srt) // 10:(i + 1) * len(srt) // 10]
        if chunk:
            deciles.append({"expected": sum(r["xg"] for r in chunk) / len(chunk),
                            "actual": sum(r["is_goal"] for r in chunk) / len(chunk),
                            "n": len(chunk)})
    by_dist = []
    for lo in range(0, 70, 10):
        chunk = [r for r in usable if lo <= r["dist"] < lo + 10]
        if chunk:
            by_dist.append({"bin": f"{lo}-{lo + 10} ft", "n": len(chunk),
                            "shooting_pct": sum(r["is_goal"] for r in chunk) / len(chunk)})
    diag = {"n_shots": len(usable), "goal_rate": base,
            "log_loss": ll / max(len(usable), 1), "log_loss_baseline": ll0 / max(len(usable), 1),
            "deciles": deciles, "by_distance": by_dist,
            "weights": dict(zip(FEATURE_NAMES, w))}
    return shots, w, diag
