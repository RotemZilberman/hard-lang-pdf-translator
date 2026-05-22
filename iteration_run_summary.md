# Iterative PDF Translation Run Summary

Input PDF:
- /Users/rotemzilberman/Downloads/rootkitsandbootkits-300-302.pdf

Run scope:
- Baseline run before fix: iter0
- Post-fix optimization loop: iter1..iter10
- Each iteration generated:
  - translated PDF
  - debug report JSON
  - metrics JSON
  - rendered page PNG images under /Users/rotemzilberman/Downloads/pdf_diag_iters/iterN

Key quality deltas:
- Mirrored Hebrew ratio:
  - iter0 (pre-fix): 0.9862
  - iter1..iter10 (post-fix): 0.0229
- segments_translated: 28/31
- segments_overflowed_layout: 4
- question marks in extracted text: 2

Best iteration by score:
- iter1 (score 84.21)

Primary output artifacts:
- /Users/rotemzilberman/Downloads/rootkitsandbootkits-300-302_hebrew_iter1.pdf
- /Users/rotemzilberman/Downloads/rootkitsandbootkits-300-302_report_iter1.json
- /Users/rotemzilberman/Downloads/rootkitsandbootkits-300-302_iter_summary.json

Notes:
- Iter1..iter10 metrics were stable after code fixes (same quality signature each pass).
- Remaining quality gap is mostly fluency/wording from machine translation, not Hebrew directionality rendering.
