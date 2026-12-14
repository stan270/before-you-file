# Constructed offline fixtures

These cases check specific decisions. They do not measure real-world accuracy.

| # | Group | Case | Expected | Actual | Exit |
|--:|---|---|---|---|--:|
| 1 | Clean | Inferred path matches at HEAD | GO | GO | 0 |
| 2 | Clean | All three explicit claims match | GO | GO | 0 |
| 3 | Clean | Older test, unrelated change | GO | GO | 0 |
| 4 | Clean | Only generic title word shared | GO | GO | 0 |
| 5 | Clean | PR changes unrelated file | GO | GO | 0 |
| 6 | Duplicate | Open issue with path | DUPLICATE | DUPLICATE | 10 |
| 7 | Duplicate | Closed issue with symbol | DUPLICATE | DUPLICATE | 10 |
| 8 | Duplicate | Issue with error text | DUPLICATE | DUPLICATE | 10 |
| 9 | Duplicate | Merged PR via changed file | DUPLICATE | DUPLICATE | 10 |
| 10 | Duplicate | Identical distinctive title | DUPLICATE | DUPLICATE | 10 |
| 11 | Code | Changed claimed file | STALE | STALE | 11 |
| 12 | Code | Renamed claimed file | STALE | STALE | 11 |
| 13 | Code | Missing path | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 14 | Code | Missing symbol | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 15 | Code | Missing exact text | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 16 | Draft | Complete draft at HEAD with no claims | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 17 | Draft | Missing steps | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 18 | Draft | Missing expected | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 19 | Draft | Missing actual | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 20 | Draft | Missing environment | NEEDS_EVIDENCE | NEEDS_EVIDENCE | 12 |
| 21 | Policy | Explicit issue ban | GATED | GATED | 13 |
| 22 | Policy | Explicit agent ban | GATED | GATED | 13 |
| 23 | Policy | Explicit contribution ban | GATED | GATED | 13 |
| 24 | Policy | Conditional issue ban | UNCLEAR | UNCLEAR | 14 |
| 25 | Policy | Template disclosure rule | UNCLEAR | UNCLEAR | 14 |
| 26 | Coverage | Rate limit | UNCLEAR | UNCLEAR | 14 |
| 27 | Coverage | Search timed out | UNCLEAR | UNCLEAR | 14 |
| 28 | Coverage | Truncated results | UNCLEAR | UNCLEAR | 14 |
| 29 | Coverage | PR files unavailable | UNCLEAR | UNCLEAR | 14 |
| 30 | Coverage | Diverged history | UNCLEAR | UNCLEAR | 14 |

30/30 verdicts and exit codes matched. 0 false GO among 25 expected non-GO cases.
