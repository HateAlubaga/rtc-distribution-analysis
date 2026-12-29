#!/usr/bin/env python3
"""RTC token distribution analysis from the RustChain explorer all-wallet export.

Data source (per maintainer, 2026-12-21):
    https://explorer.rustchain.org/api/balances/export?limit=100&offset=N
    (/api/miners is active-miners only and is NOT used.)

Modes:
    python analyze_rtc_distribution.py --fetch     # snapshot all pages -> snapshot.json
    python analyze_rtc_distribution.py             # analyze existing snapshot offline
    python analyze_rtc_distribution.py --test      # run independent Gini sanity tests

Outputs: results.json, lorenz.svg, histogram.svg (stdlib only; no dependencies).
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "https://explorer.rustchain.org/api/balances/export"
PAGE = 100
HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(HERE, "snapshot.json")
UA = {"User-Agent": "rtc-distribution-analysis/1.0 (bounty 1113; contact HateAlubaga)"}


def fetch_page(offset, limit=PAGE, retries=3):
    url = f"{BASE}?limit={limit}&offset={offset}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if attempt == retries - 1:
                raise
            time.sleep(3 * (attempt + 1))


def fetch_snapshot():
    """Page through the entire export, dedupe by wallet, store raw rows + metadata."""
    retrieved_at = datetime.now(timezone.utc).isoformat()
    rows, seen, offset, total, pages, epoch = [], set(), 0, None, 0, None
    while True:
        d = fetch_page(offset)
        pages += 1
        total = d.get("total", total)
        epoch = d.get("epoch", epoch)
        batch = d.get("balances", [])
        for row in batch:
            w = row["wallet"]
            if w in seen:          # dedupe overlapping pages, keep first
                continue
            seen.add(w)
            rows.append(row)
        print(f"page offset={offset} rows={len(batch)} total={total} unique_so_far={len(rows)}")
        if not batch or len(batch) < PAGE or (total is not None and offset + PAGE >= total):
            break
        offset += PAGE
        time.sleep(2)  # modest rate
    snap = {
        "source": BASE,
        "retrieved_at_utc": retrieved_at,
        "page_size": PAGE,
        "pages_fetched": pages,
        "epoch": epoch,
        "api_reported_total": total,
        "unique_wallets_after_dedupe": len(rows),
        "balances": rows,
    }
    with open(SNAPSHOT, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=1)
    print(f"wrote {SNAPSHOT}: {len(rows)} unique wallets (API total={total})")
    return snap


def gini_sorted(x):
    """Gini for ascending-sorted non-negative values: G = 2*sum(i*x_i)/(n*sum(x)) - (n+1)/n.

    i is 1-indexed. Equivalent to the relative-mean-absolute-difference form
    G = sum_i sum_j |x_i - x_j| / (2 n^2 mean). Zero-sum input -> 0.0.
    """
    n = len(x)
    s = sum(x)
    if n == 0 or s == 0:
        return 0.0
    return (2.0 * sum((i + 1) * v for i, v in enumerate(x))) / (n * s) - (n + 1.0) / n


def lorenz_points(x):
    """Lorenz curve points (cumulative population share, cumulative balance share)."""
    n = len(x)
    s = sum(x)
    pts = [(0.0, 0.0)]
    if n == 0 or s == 0:
        return pts + [(1.0, 1.0)]
    c = 0.0
    for i, v in enumerate(x):
        c += v
        pts.append(((i + 1) / n, c / s))
    return pts


def gini_pairwise(x):
    """Independent O(n^2) implementation used only for cross-checking on samples."""
    n = len(x)
    s = sum(x)
    if n == 0 or s == 0:
        return 0.0
    total = sum(abs(a - b) for a in x for b in x)
    return total / (2 * n * s)


def svg_line_chart(path, series, title, xlabel, ylabel, width=720, height=480):
    """Minimal stdlib SVG line chart. series: list of (label, color, [(x,y), ...])."""
    ml, mr, mt, mb = 70, 20, 45, 55
    pw, ph = width - ml - mr, height - mt - mb

    def X(v): return ml + v * pw
    def Y(v): return mt + ph - v * ph

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif" font-size="12">',
           f'<rect width="{width}" height="{height}" fill="white"/>',
           f'<text x="{width/2}" y="22" text-anchor="middle" font-size="15" font-weight="bold">{title}</text>']
    # axes + gridlines 0..1
    for t in range(11):
        v = t / 10
        out.append(f'<line x1="{X(v):.1f}" y1="{Y(0):.1f}" x2="{X(v):.1f}" y2="{Y(1):.1f}" stroke="#e5e5e5"/>')
        out.append(f'<line x1="{X(0):.1f}" y1="{Y(v):.1f}" x2="{X(1):.1f}" y2="{Y(v):.1f}" stroke="#e5e5e5"/>')
        out.append(f'<text x="{X(v):.1f}" y="{Y(0)+18:.1f}" text-anchor="middle">{v:.1f}</text>')
        out.append(f'<text x="{X(0)-8:.1f}" y="{Y(v)+4:.1f}" text-anchor="end">{v:.1f}</text>')
    out.append(f'<line x1="{X(0):.1f}" y1="{Y(0):.1f}" x2="{X(1):.1f}" y2="{Y(0):.1f}" stroke="#333"/>')
    out.append(f'<line x1="{X(0):.1f}" y1="{Y(0):.1f}" x2="{X(0):.1f}" y2="{Y(1):.1f}" stroke="#333"/>')
    out.append(f'<text x="{X(0.5):.1f}" y="{height-12}" text-anchor="middle">{xlabel}</text>')
    out.append(f'<text x="16" y="{Y(0.5):.1f}" text-anchor="middle" transform="rotate(-90 16 {Y(0.5):.1f})">{ylabel}</text>')
    for label, color, pts in series:
        d = " ".join(f"{X(px):.2f},{Y(py):.2f}" for px, py in pts)
        out.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2"/>')
        out.append(f'<rect x="{width-190}" y="{mt+8+18*series.index((label,color,pts))}" width="12" height="12" fill="{color}"/>')
        out.append(f'<text x="{width-172}" y="{mt+18+18*series.index((label,color,pts))}">{label}</text>')
    out.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def svg_histogram(path, labels, counts, title, xlabel, ylabel, width=760, height=440):
    ml, mr, mt, mb = 60, 20, 45, 90
    pw, ph = width - ml - mr, height - mt - mb
    cmax = max(counts) if counts else 1
    n = len(labels)
    bw = pw / max(n, 1)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif" font-size="11">',
           f'<rect width="{width}" height="{height}" fill="white"/>',
           f'<text x="{width/2}" y="22" text-anchor="middle" font-size="15" font-weight="bold">{title}</text>']
    # y gridlines at 0, .25, .5, .75, 1 of max
    for t in range(5):
        v = cmax * t / 4
        y = mt + ph - (v / cmax) * ph
        out.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#e5e5e5"/>')
        out.append(f'<text x="{ml-8}" y="{y+4:.1f}" text-anchor="end">{int(round(v))}</text>')
    for i, (lab, c) in enumerate(zip(labels, counts)):
        h = (c / cmax) * ph if cmax else 0
        x = ml + i * bw
        out.append(f'<rect x="{x+2:.1f}" y="{mt+ph-h:.1f}" width="{bw-4:.1f}" height="{h:.1f}" fill="#2563eb"/>')
        out.append(f'<text x="{x+bw/2:.1f}" y="{mt+ph-h-5:.1f}" text-anchor="middle">{c}</text>')
        out.append(f'<text x="{x+bw/2:.1f}" y="{mt+ph+16:.1f}" text-anchor="end" '
                   f'transform="rotate(-35 {x+bw/2:.1f} {mt+ph+16:.1f})">{lab}</text>')
    out.append(f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#333"/>')
    out.append(f'<text x="{ml+pw/2:.1f}" y="{height-10}" text-anchor="middle">{xlabel}</text>')
    out.append(f'<text x="15" y="{mt+ph/2:.1f}" text-anchor="middle" transform="rotate(-90 15 {mt+ph/2:.1f})">{ylabel}</text>')
    out.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def analyze():
    with open(SNAPSHOT, encoding="utf-8") as f:
        snap = json.load(f)
    rows = snap["balances"]

    parsed = []
    for r in rows:
        b = r.get("balance_rtc")
        if b is None:
            b = 0.0
        parsed.append({"wallet": r["wallet"], "balance_rtc": float(b),
                       "is_founder": bool(r.get("is_founder")), "kind": r.get("kind")})

    neg = [p for p in parsed if p["balance_rtc"] < 0]
    zero = [p for p in parsed if p["balance_rtc"] == 0]
    pos = [p for p in parsed if p["balance_rtc"] > 0]
    for p in parsed:  # negatives clamped to 0 for Gini; documented in README
        p["balance_for_gini"] = max(0.0, p["balance_rtc"])

    all_sorted = sorted(p["balance_for_gini"] for p in parsed)
    nonfounder = [p for p in parsed if not p["is_founder"]]
    nf_sorted = sorted(p["balance_for_gini"] for p in nonfounder)
    founders = [p for p in parsed if p["is_founder"]]

    gini_all = gini_sorted(all_sorted)
    gini_nf = gini_sorted(nf_sorted)
    gini_nf_pos = gini_sorted(sorted(p["balance_for_gini"] for p in nonfounder if p["balance_rtc"] > 0))

    top10 = sorted(nonfounder, key=lambda p: p["balance_rtc"], reverse=True)[:10]
    nf_total = sum(p["balance_rtc"] for p in nonfounder)

    # Histogram buckets (RTC), on non-founder wallets
    edges = [0, 0.01, 0.1, 1, 10, 100, 1000, 10000, 100000, float("inf")]
    labels = ["0", "0-0.01", "0.01-0.1", "0.1-1", "1-10", "10-100", "100-1k", "1k-10k", "10k-100k", ">100k"]
    counts = [0] * len(labels)
    bucket_totals = [0.0] * len(labels)
    for p in nonfounder:
        b = p["balance_rtc"]
        idx = 0 if b == 0 else next(i for i in range(1, len(edges)) if edges[i - 1] < b <= edges[i])
        counts[idx] += 1
        bucket_totals[idx] += b

    # Lorenz: all wallets and non-founder (founders excluded)
    lor_all = lorenz_points(all_sorted)
    lor_nf = lorenz_points(nf_sorted)
    svg_line_chart(os.path.join(HERE, "lorenz.svg"), [
        ("line of equality", "#9ca3af", [(0, 0), (1, 1)]),
        (f"all wallets (n={len(parsed)}, G={gini_all:.4f})", "#2563eb", lor_all),
        (f"excl. founders (n={len(nonfounder)}, G={gini_nf:.4f})", "#dc2626", lor_nf),
    ], "RTC Lorenz curve - explorer all-wallet export", "cumulative share of wallets (poorest first)",
        "cumulative share of RTC")
    svg_histogram(os.path.join(HERE, "histogram.svg"), labels, counts,
                  "RTC balance histogram - non-founder wallets", "balance bucket (RTC)", "wallets")

    def share(k):
        return sum(sorted((p["balance_rtc"] for p in nonfounder), reverse=True)[:k]) / nf_total if nf_total else 0.0

    results = {
        "source": snap["source"],
        "snapshot_retrieved_at_utc": snap["retrieved_at_utc"],
        "analysis_run_at_utc": datetime.now(timezone.utc).isoformat(),
        "api_reported_total": snap["api_reported_total"],
        "rows_fetched_unique": len(rows),
        "pages_fetched": snap["pages_fetched"],
        "page_size": snap["page_size"],
        "epoch": snap.get("epoch"),
        "balance_units": "RTC (balance_rtc field; 1 RTC = 10^6 uRTC per RustChain docs)",
        "wallets_total": len(parsed),
        "wallets_zero_balance": len(zero),
        "wallets_positive_balance": len(pos),
        "wallets_negative_balance_clamped_to_zero": len(neg),
        "founder_flagged_wallets": len(founders),
        "founder_flagged_balance_rtc": round(sum(p["balance_rtc"] for p in founders), 6),
        "sum_all_balances_rtc": round(sum(p["balance_rtc"] for p in parsed), 6),
        "nonfounder_wallets": len(nonfounder),
        "nonfounder_balance_rtc": round(nf_total, 6),
        "gini_all_wallets": round(gini_all, 6),
        "gini_excluding_founders": round(gini_nf, 6),
        "gini_excluding_founders_positive_only": round(gini_nf_pos, 6),
        "concentration_nonfounder": {
            "top1_share": round(share(1), 6),
            "top5_share": round(share(5), 6),
            "top10_share": round(share(10), 6),
        },
        "top10_excluding_founders": [
            {"rank": i + 1, "wallet": p["wallet"], "balance_rtc": round(p["balance_rtc"], 6),
             "share_of_nonfounder_total": round(p["balance_rtc"] / nf_total, 6) if nf_total else 0.0}
            for i, p in enumerate(top10)
        ],
        "histogram_nonfounder": [
            {"bucket_rtc": labels[i], "wallets": counts[i], "balance_rtc": round(bucket_totals[i], 6)}
            for i in range(len(labels))
        ],
        "lorenz_points_excluding_founders": [[round(a, 6), round(b, 6)] for a, b in lor_nf],
        "method": "Gini = 2*sum(i*x_i)/(n*sum(x)) - (n+1)/n, i 1-indexed, ascending; "
                  "zero balances included; negative balances clamped to 0 (none expected); "
                  "founder flag from export is_founder; top10 excludes is_founder=true.",
    }
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(json.dumps({k: v for k, v in results.items() if k not in ("top10_excluding_founders", "histogram_nonfounder", "lorenz_points_excluding_founders")}, indent=2))
    print("top10:", [(p["wallet"][:20], round(p["balance_rtc"], 3)) for p in top10])
    return results


def test():
    # Known small-array values; pairwise implementation is independent of gini_sorted.
    cases = [
        ([1, 1, 1, 1], 0.0),
        ([0, 0, 0, 1], 0.75),
        ([1, 2, 3, 4], 0.25),
        ([0, 5], 0.5),
        ([2, 2, 2, 2, 2, 0], 1 / 6),
    ]
    for vals, expected in cases:
        got = gini_sorted(sorted(float(v) for v in vals))
        assert abs(got - expected) < 1e-12, (vals, got, expected)
    # Cross-check on a deterministic pseudo-random sample of the real snapshot.
    if os.path.exists(SNAPSHOT):
        rows = json.load(open(SNAPSHOT, encoding="utf-8"))["balances"]
        vals = sorted(max(0.0, float(r["balance_rtc"])) for r in rows[::97])
        a, b = gini_sorted(vals), gini_pairwise(vals)
        assert abs(a - b) < 1e-9, (a, b)
        print(f"snapshot cross-check on {len(vals)} sampled wallets: {a:.12f} vs {b:.12f} OK")
    print("all Gini tests passed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="download full snapshot")
    ap.add_argument("--test", action="store_true", help="run Gini tests")
    args = ap.parse_args()
    if args.test:
        test()
    if args.fetch:
        fetch_snapshot()
    if not args.fetch or args.test:
        if os.path.exists(SNAPSHOT):
            analyze()
        else:
            print("no snapshot; run with --fetch first")
            sys.exit(1)