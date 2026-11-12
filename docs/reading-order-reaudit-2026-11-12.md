# Reading-order re-audit, 2026-11-12

The comparison starts at committed baseline `e07c701`. The independent
reading-order references and corpus hashes are in the [original audit](reading-order-audit-2026-11-11.md).
The interventions and their limits are described in the [script](defect-scripts-2026-11-12.md),
[THR](defect-thr-2026-11-12.md), [OCR](defect-ocr-noise-2026-11-12.md) and
[native segmentation](defect-segmentation-2026-11-12.md) records.

| Reference | Ordered region pairs | Word pairs | Line LCS | Word LCS |
|---|---|---|---|---|
| DINO p1 | 36/36 | 0.9999 → 1.0000 | 1.0000 | 0.9787 → 1.0000 |
| TEMPO p9 | 6/6 | 1.0000 | 1.0000 | 0.9811 → 1.0000 |
| TEMPO p7 | 5/6 → 6/6 | 0.9598 → 1.0000 | 1.0000 | 0.8889 → 0.9600 |
| KDI p19 | 74/76 → 76/76 | 0.9583 → 1.0000 | 1.0000 | 1.0000 |
| IPCC p33 | 131/132 → 132/132 | 0.9630 → 0.9711 | 0.7188 → 1.0000 | 0.8538 → 1.0000 |
| CERN poster | 422/467 → 467/467 | 0.9113 → 1.0000 | 0.5369 → 0.9866 | 0.6132 → 0.9880 |
| Samsung p12 | 14/15 → 15/15 | 0.9858 → 0.9890 | 0.8621 → 1.0000 | 0.9592 → 1.0000 |
| IRS p1 | 1/1 | 0.9582 → 1.0000 | 0.7436 → 1.0000 | 0.8265 → 1.0000 |

The other 13 references retained their scores. The final audit has no lower
region, word-pair, line LCS or word LCS score. Remaining scores below 1.0
describe details within regions, including poster line and token grouping.

The corpus contains 815 native-only pages and 3 original OCR-auto samples.
The table lists all native-only documents whose output text sequence or
grouping changed. Unlisted native-only documents were unchanged by that measure.
The non-whitespace character multisets of words, blocks and native analysis
paragraphs matched on all 815 pages. The separate OCR-auto run checked 102
pages, including the affected TEMPO p7 sample.

| Document | Changed native pages | Words | Blocks | Analysis |
|---|---:|---:|---:|---:|
| CERN poster | 1 | 1 | 1 | 1 |
| DINO ICCV | 1 | 1 | 1 | 1 |
| DINOv2 | 1 | 1 | 1 | 1 |
| IPCC synthesis | 11 | 11 | 11 | 11 |
| IRS 1040 | 1 | 1 | 1 | 0 |
| KDI outlook | 41 | 32 | 32 | 41 |
| NASA GEOS | 2 | 1 | 1 | 2 |
| NIST Handbook | 1 | 1 | 1 | 1 |
| Samsung report | 45 | 42 | 42 | 41 |
| TEMPO | 6 | 4 | 4 | 6 |
| Total | 110 | 95 | 95 | 105 |

The integration suite ran once on the first integrated tree. It reported
1,338 passes, 2 skips and 7 failures. The failures included one new test cache
pin, two superseded IPCC and one superseded KDI snapshots, and real regressions
in poster band order, chart/form discrimination and footer admission. The
regressions were corrected before rerunning the affected cases. The final
selection passed 88 layout, OCR, table and published-document cases plus 5
engine/performance equivalence cases. Earlier passing unrelated cases were
reused under the global selective test policy. Ruff `E9,F` and `git diff --check`
passed. The native C source is unchanged.

Synthetic reading-order and table benchmark scores stayed at 1.0. The
Python comparison compiled 209 files and compared 3 synthetic plus 6 real
pages per interpreter and mode. The six CPython versions (3.10 to 3.15)
matched within each engine/core mode, and native and pure layout outputs
matched on each interpreter. The 32-page worker benchmark was omitted from
the repeat because the parallel worker code is unchanged.
After making letter classes independent of the interpreter's Unicode database,
the 3.10/3.15 endpoint comparison and the 17 affected chart, form, table and
poster cases passed. The chart and poster reference scores stayed the same.
Rerunning the 176 native pages with numeric-axis candidates or at least four
numeric line fragments found no change to the integrated corpus result.

Median milliseconds from three warmed calls over selected target pages, OCR off.
Analysis used the native text-only page loader. These numbers are page probes,
not whole-document throughput measurements.

| Selected pages | Extract, before → after | Analysis, before → after |
|---|---:|---:|
| DINO p1 | 29.69 → 30.61 | 13.63 → 16.65 |
| TEMPO p6, p9 | 9.27 → 8.92 | 2.93 → 2.95 |
| KDI p19, p141 | 28.93 → 39.51 | 13.98 → 23.99 |
| IPCC p33 | 48.39 → 50.10 | 20.78 → 27.18 |
| Samsung p12, p56 | 42.24 → 42.63 | 29.39 → 32.11 |
| CERN p1 | 66.74 → 70.46 | 16.60 → 23.08 |
| IRS p1 | 80.87 → 89.71 | 40.29 → 47.52 |

See the [installation report](install-validation-2026-11-12.md) for Windows
and offline Linux results. The repository-wide 143-task tracker has wider
requirements than this continuation plan.
