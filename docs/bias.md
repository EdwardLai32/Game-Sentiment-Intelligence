# How review composition can affect the result

The checks ask whether different groups in the sampled English reviews recommend the game at different rates. A gap helps identify where to investigate. It cannot establish manipulation, intent, unfairness or a causal effect.

For example, suppose 60 of 100 reviewers with fewer than 10 hours recommend the game, compared with 80 of 100 reviewers with at least 50 hours. The displayed gap is **−20 percentage points**. People who enjoy the game may be more likely to keep playing, and people who encountered a problem may stop early. Both groups contribute useful information.

## Six planned comparisons

Each comparison subtracts group B's recommendation rate from group A's. The choice of groups is fixed before looking at the results.

| Check | A | B | Interpretation |
| --- | --- | --- | --- |
| Playtime at review | Under 10 hours | 50 hours or more | Distinguishes newer reviewers from longer-term reviewers. |
| Steam purchase | Yes | No | Indicates whether the reviewer acquired the game through Steam. Other acquisition channels can be legitimate. |
| Marked as received free | Yes | No | The reviewer can disclose receiving a free copy. An unchecked box gives no guarantee that the reviewer paid. |
| Early access | Yes | No | Compares reviews posted during Early Access with other reviews, potentially covering very different versions. |
| Short text | Yes | No | Three or fewer tokens according to the preprocessing step. A short reaction can still be sincere. |
| Repeated text | Yes | No | Additional occurrences of matching substantial text within the sampled week. Community jokes can produce repeated wording. |

[Steam's review service](https://partner.steamgames.com/doc/webapi/IUserReviewsService) supplies playtime at review in minutes, the recommendation and the three purchase or timing indicators. The analysis uses the playtime reported when the review was written. Zero minutes is valid. Missing values stay in a separate **Unknown** row for that field and do not enter the contrast.

The playtime bins in hours are [0, 2), [2, 10), [10, 50), [50, 200) and [200, ∞). Exactly 10 hours starts the middle group. Those observations count toward known coverage and remain visible in the breakdown. Exactly 50 hours enters group B.

For the two text checks, the code normalizes Unicode, folds case and splits the full review into runs of letters and digits. Short text includes emoji-only reviews if they survive cleaning. The repeated-text check counts additional occurrences of the same sequence of six or more tokens within a single sampled UTC week. The first occurrence stays in the comparison group. The code cannot detect paraphrases or determine which player first used a phrase.

## Counting and reporting

The diagnostic stores only three counts per category per week. It retains no reviewer IDs, text, hashes or precise playtimes. The same review can contribute once to each of the six different checks. Never add totals across checks. Count totals are pooled across weeks before division, so a small week and a large week contribute in proportion to their sampled review counts.

- **Recommendation rate** divides the count of recommendations by all sampled reviews in the category.
- **Mixed rate** divides recommendations containing a flagged complaint by recommendations in that category. A complaint can come from the overall text or a topic-specific clause. The model can miss sarcasm or misread context. A zero denominator produces a missing value.
- **Gap** describes recommendations. The mixed rate provides descriptive context only. Rates and gaps are fractions in the JSON response. Multiply by 100 for percentages and percentage-point gaps.

## Reading the signal

- **Sparse** means at least one side has fewer than 30 reviews. Display counts and available rates, but withhold the gap and interval.
- **Signal** requires a gap of at least five percentage points in magnitude and a two-sided interval that excludes zero.
- **Inconclusive** means the data did not pass both checks. A small estimate or a wide interval can each lead to this outcome.

The 30-review and five-point cutoffs are practical screening choices. For uncertainty, the code combines two Wilson score intervals using [Newcombe's method for independent proportions](https://www.eiti.uottawa.ca/~nat/Courses/csi5388/Newcombe.1998.pdf). The [Bonferroni adjustment](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm) divides 0.05 across the six comparisons in a single report, even if some are sparse. This gives around **99.17% nominal confidence per interval** and a 95% family-level target. The adjustment does not cover repeated runs, searches across many games or extra comparisons selected after inspecting results.

Interpret these intervals cautiously. The design approximates independent reviews. Shared events, repeated text and coordinated responses can make reviews correlated, so the intervals may be too narrow. The sample also depends on which players wrote a review, chose English, provided metadata and were included in the [weekly sample](steam.md). No calculation here estimates opinions among people who never reviewed the game.

## Follow up on a gap

Check group sizes and unknown coverage first. Then look at whether both groups were represented during the same weeks. A patch or promotion can change the mix of reviewers at the same time as ratings change. A comparison within shared weeks can help spot that timing effect. For an Early Access title, the two groups may never meaningfully overlap. Treat the raw result as a reason to inspect the release history. Avoid automatically discounting reviews from any one group.

### Comparing the same weeks

Compute A minus B within each week that has at least three reviews from both groups. Weight each weekly difference by that week's smaller group count. This assigns the same time distribution to A and B while limiting the influence of weeks dominated by one group. Require at least three qualifying weeks and at least 30 summed smaller-group observations. If these checks fail, withhold the within-week estimate. A sign change triggers a caution. The adjusted gap is a descriptive sensitivity check and carries no separate significance claim.

For the fixed Counter-Strike 2 sample, the under-10-hour group recommended the game 15.76 percentage points more often than the 50+ hour group. The difference was 15.94 points after matching all 16 weeks. That leaves other plausible explanations, including which kinds of players review the game and changes in what they expect after many hours.

### Benchmarking the sample itself

The report compares the sample with Valve's totals for the same English review filters and completed UTC weeks. Those totals include reviews we did not sample, including reviews that were subsequently edited. This is a retrospective check. No Steam aggregate or group comparison enters the predictive model.

- **Coverage** divides scored reviews by all matching reviews. Counts can remain visible even if a positive total is unavailable.
- **Overall gap** subtracts the full pool's recommendation share from the sample share. Every week must have consistent reference counts for a full-period gap.
- **Weekly mix** accounts for differences in how much weight each week gets. Multiply each week's Steam recommendation share by the number of sampled reviews that week, sum and divide by the total sample. Subtract the full pool's rate from this reweighted rate.
- **Within-week gap** subtracts that reweighted rate from the sample rate. The two components sum to the overall difference, up to rounding. A gap may arise from the extraction times, selection of reviews, filtering or edits.

Counts are snapshots taken when each week is first retrieved. Reopening a report uses the same aggregates. Weeks with matching reviews but no usable sample still contribute to the full pool. If a required reference is missing, the app withholds the corresponding comparison. The benchmark cannot measure opinions of people who never posted a review.

### Data retention and replay

The diagnostics cache has its own schema version. Upgrading retrieves missing review context in a fresh sample and keeps the original forecast ledger. The latest saved report changes only after a successful analysis. The fixed pilot stores weekly group counts and reference totals in [examples/pilot.json](../examples/pilot.json). Run `python tools/replay.py` to reconstruct the comparison without making any Steam requests.
