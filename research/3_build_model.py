"""
Step 3: test the models on years they have not seen, then write the small files that FinAgent ships.

  pip install pandas scikit-learn && python 3_build_model.py

Writes app/data/model.json, app/data/companies.bin, app/data/peers.json and research/results.json.
Design: learn on years up to 2018, widen the ranges on 2019-2020, test on 2021-2024 and on Indian companies.
"""
import json
import struct
import warnings
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.neighbors import NearestNeighbors

warnings.filterwarnings("ignore")
HERE = Path(__file__).parent
APP = HERE.parent / "app" / "data"
FEATURES = ["growth", "margin", "margin_change", "turnover", "liabilities", "cash_return", "accruals", "current_ratio", "asset_growth"]
RISKS = {"sales_fall": ("rev", "Sales fall next year"), "loss": ("ni", "A loss next year"), "cash_out": ("cfo", "Operations use up cash next year"), "profit_fall": ("ebit", "Operating profit falls next year")}
SHIPPED = ["sales_fall", "loss", "cash_out"]             # profit_fall is tested too, and left out because it is hardly better than a guess
K, WIDEN = 300, 1.15


def features(p):
    """One row per company and year, with what was known then and what happened in the next year."""
    p = p.sort_values(["id", "year"]).reset_index(drop=True)
    g = p.groupby("id")
    before, after = g["year"].shift(1) == p["year"] - 1, g["year"].shift(-1) == p["year"] + 1
    last, nxt = (lambda c: g[c].shift(1).where(before)), (lambda c: g[c].shift(-1).where(after))
    q = p.copy()
    q["growth"] = p["rev"] / last("rev") - 1
    q["margin"] = p["ebit"] / p["rev"]
    q["margin_change"] = q["margin"] - last("ebit") / last("rev")
    q["turnover"] = p["rev"] / p["assets"]
    q["liabilities"] = (p["assets"] - p["eq"]) / p["assets"]
    q["cash_return"] = p["cfo"] / p["assets"]
    q["accruals"] = (p["ni"] - p["cfo"]) / p["assets"]
    q["current_ratio"] = p["ca"] / p["cl"]
    q["asset_growth"] = p["assets"] / last("assets") - 1
    q["y_growth"] = nxt("rev") / p["rev"] - 1
    q["y_margin_change"] = nxt("ebit") / nxt("rev") - q["margin"]
    for name, hit, src in (("sales_fall", nxt("rev") < p["rev"], "rev"), ("loss", nxt("ni") < 0, "ni"), ("cash_out", nxt("cfo") < 0, "cfo"), ("profit_fall", nxt("ebit") < p["ebit"], "ebit")):
        q[name] = hit.astype(float).where(nxt(src).notna())
    q["y_uncovered"] = (nxt("ebit") < p["int"]).astype(float).where(nxt("ebit").notna() & (p["int"] > 0))
    return q.replace([np.inf, -np.inf], np.nan)


def usable(q):
    """Leave out finance companies (no current assets), tiny ones and broken rows."""
    return q[q[FEATURES].notna().all(axis=1) & q["growth"].between(-.6, 1.5) & q["margin"].between(-.3, .7) & q["liabilities"].between(0, 1.5) & q["current_ratio"].between(0, 20) & q["turnover"].between(.05, 6)]


def outcome_known(q):
    return q[q["y_growth"].between(-.8, 3) & (q["margin"] + q["y_margin_change"]).between(-1, .9)]


def load_us():
    years = []
    for y in range(2009, 2026):
        cols = {f.stem.rsplit("_", 1)[0]: pd.DataFrame(json.loads(f.read_text()), columns=["id", "v"]).drop_duplicates("id").set_index("id")["v"] for f in (HERE / "data" / "sec").glob(f"*_{y}.json")}
        years.append(pd.DataFrame(cols).astype(float).assign(year=y).rename_axis("id").reset_index())
    p = pd.concat(years)
    p["rev"] = p[["rev1", "rev2", "rev3"]].max(axis=1)
    return p[(p["rev"] > 2e7) & (p["assets"] > 1e7)]


def load_india():
    keys = ["rev", "ebit", "ni", "cfo", "assets", "eq", "ar", "inv", "ca", "cl", "int"]
    d = json.loads((HERE / "data" / "india.json").read_text())
    rows = [{"id": s, "sector": x["sector"], "year": int(y), **{k: x.get(k, {}).get(y) for k in keys}} for s, x in d.items() for y in sorted({y for k in keys for y in x.get(k, {})})]
    p = pd.DataFrame(rows)
    p[keys] = p[keys].astype(float)
    return p, d


def main():
    us_all = usable(features(load_us()))
    india_raw, names = load_india()
    india_all = features(india_raw)
    us, india = outcome_known(us_all), outcome_known(usable(india_all))
    known = us[us["year"] <= 2018][FEATURES]              # the scale, too, is learnt without looking at the test years
    middle, spread = known.median(), known.quantile(.75) - known.quantile(.25)
    lo, hi = known.quantile(.02), known.quantile(.98)
    z = lambda t: ((t[FEATURES].clip(lo, hi, axis=1) - middle) / spread).clip(-4, 4).to_numpy()
    train, widen, test = us[us["year"] <= 2018], us[us["year"].between(2019, 2020)], us[us["year"] >= 2021]
    report = {"rows": len(us), "companies": int(us["id"].nunique()), "train": len(train), "test": len(test), "india": len(india), "india_companies": int(india["id"].nunique()), "risks": {}}

    # ---- chances: logistic regression, only for companies that are fine today
    model = {"features": FEATURES, "middle": middle.round(5).tolist(), "spread": spread.round(5).tolist(), "low": lo.round(5).tolist(), "high": hi.round(5).tolist(), "risks": {}, "k": K, "widen": WIDEN}
    for name, (need, label) in RISKS.items():
        ok = lambda t: t[(t[need] > 0) & t[name].notna()]
        a, b, c = ok(train), ok(test), ok(india)
        m = LogisticRegression(C=.1, max_iter=1000).fit(z(a), a[name])
        r = {"label": label}
        for key, t in (("us", b), ("india", c)):
            p = m.predict_proba(z(t))[:, 1]
            top = p >= np.quantile(p, .75)
            r[key] = {"n": len(t), "events": int(t[name].sum()), "auc": round(roc_auc_score(t[name], p), 3), "said": round(p.mean(), 3), "happened": round(t[name].mean(), 3),
                      "brier": round(brier_score_loss(t[name], p), 4), "brier_guess": round(brier_score_loss(t[name], np.full(len(t), a[name].mean())), 4),
                      "top_quarter_happened": round(t[name][top].mean(), 3), "bottom_quarter_happened": round(t[name][p <= np.quantile(p, .25)].mean(), 3)}
        report["risks"][name] = r
        if name in SHIPPED:
            f = ok(us)                                    # the shipped model learns from all years
            m = LogisticRegression(C=.1, max_iter=1000).fit(z(f), f[name])
            model["risks"][name] = {"label": label, "needs": need, "weights": m.coef_[0].round(4).tolist(), "start": round(float(m.intercept_[0]), 4), "usual": round(float(f[name].mean()), 4),
                                    "auc_us": r["us"]["auc"], "auc_india": r["india"]["auc"], "india_usual": r["india"]["happened"]}

    # ---- ranges: what happened next to the 300 most similar companies
    near = NearestNeighbors(n_neighbors=K).fit(z(train))
    look = lambda t: near.kneighbors(z(t))[1]
    G, M = train["y_growth"].to_numpy(), train["y_margin_change"].to_numpy()
    early, late = india[india["year"] <= 2024], india[india["year"] == 2025]
    shift = float(np.median(early["y_growth"] - np.median(G[look(early)], axis=1)))
    err = lambda y, p: round(float(np.mean(np.abs(np.clip(y, -.5, 1) - p))), 4)

    def band(v, f=WIDEN):
        m = np.median(v, axis=1)
        return m - (m - np.quantile(v, .1, axis=1)) * f, m, m + (np.quantile(v, .9, axis=1) - m) * f
    report["growth"] = {}
    for key, t, s in (("us", test, 0), ("india_2026", late, shift)):
        i, y = look(t), t["y_growth"].to_numpy()
        a, m, b = band(G[i] + s)
        sim = (1 + G[i] + s) * (t["margin"].to_numpy()[:, None] + M[i])
        pa, pm, pb = band(sim)
        real = (1 + y) * (t["margin"] + t["y_margin_change"]).to_numpy()
        report["growth"][key] = {"n": len(t), "error_model": err(y, m), "error_repeat_last_year": err(y, t["growth"].to_numpy()), "inside_80_range": round(float(((y >= a) & (y <= b)).mean()), 3),
                                 "profit_inside_80_range": round(float(((real >= pa) & (real <= pb)).mean()), 3)}
        u = t["y_uncovered"].notna().to_numpy()
        if u.sum() > 100:
            p = (sim[u] * t["rev"].to_numpy()[u, None] < t["int"].to_numpy()[u, None]).mean(axis=1)
            good = (t["ebit"] > t["int"]).to_numpy()[u]
            yy = t["y_uncovered"].to_numpy()[u]
            report["growth"][key]["interest_not_covered"] = {"n": int(good.sum()), "events": int(yy[good].sum()), "auc": round(roc_auc_score(yy[good], p[good]), 3), "said": round(float(p[good].mean()), 3), "happened": round(float(yy[good].mean()), 3)}
    # three years ahead: similar companies for the first year, all companies after that
    later = {k: v for k, v in zip(zip(us["id"], us["year"]), us["y_growth"])}
    t3 = us[us["year"].between(2019, 2022)]
    real = np.array([np.prod([1 + later.get((c, y + j), np.nan) for j in range(3)]) for c, y in zip(t3["id"], t3["year"])])
    has = ~np.isnan(real)
    rng = np.random.default_rng(1)
    V, real, rep = G[look(t3[has])], real[has], (1 + t3["growth"][has].to_numpy()) ** 3
    x = np.stack([(1 + rng.choice(v, 1000)) * (1 + rng.choice(G, 1000)) * (1 + rng.choice(G, 1000)) for v in V])
    a, m, b = band(x)
    report["three_years"] = {"n": int(has.sum()), "inside_80_range": round(float(((real >= a) & (real <= b)).mean()), 3), "typical_error": round(float(np.median(np.abs(real - m))), 3), "typical_error_repeat_growth": round(float(np.median(np.abs(real - rep))), 3)}
    model.update(india_shift=round(shift, 4), results=report)
    APP.mkdir(exist_ok=True)
    (APP / "model.json").write_text(json.dumps(model, indent=1))
    (HERE / "results.json").write_text(json.dumps(report, indent=1))
    body = b"".join(struct.pack("<9b2h", *np.round(r * 31).astype(int), int(round(g * 10000)), int(round(d * 10000))) for r, g, d in zip(z(us), us["y_growth"], us["y_margin_change"]))
    (APP / "companies.bin").write_bytes(zlib.compress(body, 9))

    # ---- sector comparison: only percentiles of ratios, no company's own figures
    q = india_all.sort_values("year").copy()
    q = q[(q["year"] >= 2025) & (q["rev"] > 0)].drop_duplicates("id", keep="last")
    q["cash_share"] = (q["cfo"] / q["ni"]).where(q["ni"] > 0)
    q["roe"] = (q["ni"] / q["eq"]).where(q["eq"] > 0)
    q["days_in"], q["days_stock"] = q["ar"] / q["rev"] * 365, q["inv"].where(q["inv"] > 0) / q["rev"] * 365
    cover = ["growth", "margin", "margin_change", "roe", "cash_share", "liabilities", "current_ratio", "days_in", "days_stock", "turnover"]
    at = [5, 10, 25, 50, 75, 90, 95]
    table = lambda t: {"n": len(t), **{c: [round(float(v), 4) for v in np.nanpercentile(t[c], at)] for c in cover if t[c].notna().sum() >= 15}}
    sectors = {"All sectors": table(q), **{s: table(t) for s, t in q.groupby("sector") if len(t) >= 20}}
    (APP / "peers.json").write_text(json.dumps({"at": at, "sectors": sectors, "symbols": {s: x["sector"] for s, x in names.items()}, "names": {x["name"]: s for s, x in names.items()}}, separators=(",", ":"), ensure_ascii=False))
    print(json.dumps(report, indent=1)); print({k: v["n"] for k, v in sectors.items()}); print({f.name: f.stat().st_size for f in APP.iterdir()})


if __name__ == "__main__":
    main()
