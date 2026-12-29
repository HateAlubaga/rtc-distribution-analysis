# RTC token distribution analysis (RustChain, bounty #1113)

Reproducible analysis of the **full wallet balance export** from the RustChain
explorer, not the active-miner-only `/api/miners` endpoint.

- **Author:** GitHub [@HateAlubaga](https://github.com/HateAlubaga)
- **Payout wallet:** `RTC0c164e3f4eb33d661810cc9f147fda28eb50a0cb`
- **Snapshot retrieved (UTC):** `2026-12-29T00:17:06Z`
- **Chain epoch at retrieval:** 391
- **Scope:** bounty `Scottcjn/rustchain-bounties#1113` (5 RTC)

## Data source and pagination

Per the maintainer's 2026-12-21 comment, the canonical all-wallet source is:

```
GET https://explorer.rustchain.org/api/balances/export?limit=100&offset=0
```

Each row has `wallet`, `balance_rtc`, `is_founder`, `kind`, `last_activity`.
Response metadata includes `total`, `limit`, `offset`, `count`, `epoch`.

- API-reported `total`: **2,087** wallets.
- `limit` must be **<= 100** (`limit=1000` returns HTTP 400
  `{"error":"limit must be <= 100"}`); 21 pages were fetched
  (20 x 100 + 87), 2 s apart, safe GETs only.
- **2,087 unique wallets** after deduplication (no overlapping duplicates found).
- No `/api/miners` data is used anywhere.
- Raw rows are stored in [`snapshot.json`](snapshot.json) with retrieval
  timestamp and pagination metadata; a fresh single-page check confirmed
  `total=2087`, `epoch=391` ([`epoch_context.json`](epoch_context.json)).

## Headline results

| Metric | Value |
|---|---:|
| Wallets in export | 2,087 |
| Zero-balance wallets | 293 |
| Positive-balance wallets | 1,794 |
| Negative balances (clamped to 0) | 0 |
| Founder-flagged wallets (`is_founder=true`) | 4 |
| Founder-flagged balance | 264,452.127400 RTC |
| Sum of all balances | 410,595.685688 RTC |
| Non-founder wallets | 2,083 |
| Non-founder balance total | 146,143.558288 RTC |
| **Gini, all wallets** | **0.971701** |
| **Gini, excluding founder wallets** | **0.926216** |
| Gini, excluding founders, positive balances only | 0.914139 |
| Top 1 non-founder share | 34.21% |
| Top 5 non-founder share | 45.31% |
| Top 10 non-founder share | 52.02% |

Balance units are RTC from the export's `balance_rtc` field (RustChain
1 RTC = 10^6 uRTC). No supply-cap inference is made from this export.

## Top 10 holders excluding founder-flagged wallets

The export's own `is_founder` flag is used; no name-based heuristic.

| Rank | Wallet | Balance (RTC) | Share of non-founder total |
|---:|---|---:|---:|
| 1 | `airdrop_pool` | 50,000.000000 | 34.213% |
| 2 | `bottube_platform` | 4,953.344500 | 3.389% |
| 3 | `RTC1d48d848a5aa5ecf2c5f01aa5fb64837daaf2f35` | 4,467.815034 | 3.057% |
| 4 | `RTC2fe3c33c77666ff76a1cd0999fd4466ee81250ff` | 3,444.000000 | 2.357% |
| 5 | `createkr` | 3,352.000000 | 2.294% |
| 6 | `team_bounty` | 3,000.000000 | 2.053% |
| 7 | `LaphoqueRC` | 2,155.000000 | 1.475% |
| 8 | `BossChaos` | 1,651.000000 | 1.130% |
| 9 | `liu971227-sys` | 1,631.000000 | 1.116% |
| 10 | `RTCd1554f0f35576faf01d386a6be1c947f560dd0b7` | 1,366.770000 | 0.935% |

Founder-flagged wallets (excluded from the table and non-founder metrics):

| Wallet | Balance (RTC) |
|---|---:|
| `founder_dev_fund` | 124,951.060004 |
| `founder_founders` | 75,487.470000 |
| `founder_team_bounty` | 51,955.580000 |
| `founder_community` | 12,058.017396 |

`airdrop_pool` and `team_bounty` are **not** flagged founder by the export and
are therefore kept in the non-founder table, even though their names suggest
project-controlled funds. Excluding them would lower the non-founder Gini
substantially; the report uses only the export's explicit flag.

## Method

Gini on ascending balances `x_1..x_n`, 1-indexed:

```
G = 2 * sum(i * x_i) / (n * sum(x)) - (n + 1) / n
```

This is the standard relative-mean-absolute-difference form
`G = sum_i sum_j |x_i - x_j| / (2 n^2 mean)`. Zero balances are included as
wallets (they affect `n` and depress measured inequality versus a
positive-only view; both views are reported). Negative balances, if present,
are clamped to zero and counted; none occurred. The Lorenz curve is built from
`cumulative balance share` versus `cumulative wallet share`, poorest first.

### Distribution histogram (non-founder wallets)

| Bucket (RTC) | Wallets | RTC in bucket |
|---|---:|---:|
| 0 | 293 | 0.000000 |
| 0-0.01 | 30 | 0.152273 |
| 0.01-0.1 | 187 | 7.092338 |
| 0.1-1 | 273 | 156.730954 |
| 1-10 | 666 | 2,700.043011 |
| 10-100 | 465 | 17,801.917212 |
| 100-1k | 150 | 39,089.942966 |
| 1k-10k | 18 | 36,387.679534 |
| 10k-100k | 1 | 50,000.000000 |
| >100k | 0 | 0.000000 |

Charts: [`lorenz.svg`](lorenz.svg), [`histogram.svg`](histogram.svg).

![Lorenz curve](lorenz.svg)

![Histogram](histogram.svg)

## Validation

- `python analyze_rtc_distribution.py --test` checks the sorted-formula
  implementation against known values (`[1,1,1,1] -> 0`, `[0,0,0,1] -> 0.75`,
  `[1,2,3,4] -> 0.25`, `[0,5] -> 0.5`, `[2,2,2,2,2,0] -> 1/6`) and against an
  independent O(n^2) pairwise-difference implementation on a 22-wallet sample
  of the real snapshot (agreement to 12 decimal places).
- Offline rerun from `snapshot.json` reproduces `results.json` byte-for-byte
  apart from the `analysis_run_at_utc` timestamp.
- The script uses only the Python standard library (no matplotlib needed) and
  writes SVG directly.

## Limitations

- This is a snapshot of whatever the export reports at retrieval time. It is
  not a supply audit, and the export may include hosted handles and internal
  pools (`kind`: hosted_handle 1,290; native 792; bcn 5), not just personal
  wallets. One "wallet" is not necessarily one person.
- Founder classification relies entirely on the export's `is_founder` flag.
  Large likely-project accounts such as `airdrop_pool` and `team_bounty` are
  not flagged and remain in non-founder metrics.
- Zero-balance wallets are included in the main Gini, so the number is not
  directly comparable with positive-holder-only studies.
- No numeric comparison to other small-cap crypto distributions is made:
  circulating methodology and sources vary too widely for a defensible number,
  and the maintainer asked not to invent comparison figures. Qualitatively,
  an all-wallet Gini around 0.93 (0.97 including flagged founders) indicates
  extreme concentration, driven by a small number of very large balances and
  a long tail of zero/near-zero wallets.

## Reproduce

```bash
python analyze_rtc_distribution.py --fetch   # re-download all 21 pages (needs network)
python analyze_rtc_distribution.py           # analyze snapshot.json offline
python analyze_rtc_distribution.py --test    # math checks
```

Files: [`analyze_rtc_distribution.py`](analyze_rtc_distribution.py),
[`snapshot.json`](snapshot.json), [`results.json`](results.json),
[`lorenz.svg`](lorenz.svg), [`histogram.svg`](histogram.svg).