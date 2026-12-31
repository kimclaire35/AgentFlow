# Manual scoring rubric

Three tasks (`hard-3`, `hard-4`, `hard-5`) ask for a recommendation, so there is
no single right answer. Score them by hand from a **real-model** run. Mock
answers are placeholders and are not worth scoring.

## How to score

1. Open `requests.json` in the run's folder and find entries where `correct` is
   `null`.
2. Hide the `architecture` field while scoring, so it cannot influence you.
3. Compare the `answer` with the `results`, which hold the rows the agent saw.
4. Give 0, 1 or 2 points for each criterion and record them in a table like the
   one below.

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| Factual accuracy | A key figure is wrong | Minor error | Every figure matches the rows |
| Reasoning | Conclusion does not follow | Partly justified | Follows clearly from the facts |
| Evidence | None given | Vague or incomplete | Specific figures for each main claim |
| Completeness | Misses most of the question | Misses one factor | Covers every factor asked about |

| Architecture | Size | Repeat | Task | Accuracy | Reasoning | Evidence | Completeness | Total (of 8) |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

## What each answer should consider

- **hard-3, restocking:** current stock against recent sales, demand growth, and
  supplier lead time. A product that runs out before a new order could arrive is
  urgent.
- **hard-4, suppliers:** both cost and lateness. In this data the most reliable
  supplier is also the most expensive, so a good answer explains the trade-off.
- **hard-5, discounting:** falling demand, months of stock left, and money tied
  up. High stock value alone is not a reason to discontinue a growing product.
