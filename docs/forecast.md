# Does the text improve the forecast?

**Question.** For a particular Steam game, do changes in the language of reviews help predict the percentage of next week's sampled reviews that will recommend it?

The target is the share of thumbs-up votes among sampled English reviews posted in the **next Monday–Sunday UTC week after the latest complete week**. If you run the project on a Thursday, this is the week already underway. Only prior complete weeks enter the calculation. The target excludes player counts and individual behavior. The Steam storefront may show a different review score because its time window, filters and population differ.

## How to explain it in an interview

- Start with a simple guess based on the game's recent thumbs-up rate. If 240 of the last 320 sampled reviews recommend it, that guess is 75%.
- Check whether complaints are becoming more common, including among people who still recommend the game.
- Learn how these changes related to past forecasting errors for this game. If the text suggests 69% and earns a 60% weight, the combined forecast is 71.4%. These figures are illustrative.
- When the next week closes, compare each prediction with the observed share. Let text influence future predictions only while it helps often enough and by a meaningful amount.

## Three forecasts, one scoring period

1. **Ratings baseline.** Pool the last four consecutive weekly samples and divide total recommendations by total reviews. The counts are sample sizes, which can be capped. They do not measure all Steam activity. With fewer weeks, use the available consecutive samples.
2. **Text challenger.** Fit a small model to the signed difference between the following week's actual rate and the baseline. Add its correction to the baseline. Predicting this residual asks whether text can fix errors made by the simple guess.
3. **Adaptive forecast.** Start with the baseline. If the challenger passes both recent checks below, give it part of the prediction. Each historical row retains the blend that was available before its outcome.

### Text signals and recursive updates

For each weekly sample, record the average model probability of negative sentiment, the share of recommended reviews tagged negative and the total count of negative topic mentions per sampled review. A review can contribute to multiple topics. Each signal is the latest value minus its mean across the preceding three weeks. Divide by 0.1 and clip each result to the range −2 to +2. Ignore the second signal if any context week has fewer than five recommendations.

The challenger uses **discounted ridge regression**. A linear model with three coefficients keeps the number of parameters small. There is no intercept, so a zero signal leaves the baseline unchanged. The language model that scores text stays fixed during this loop.

For each target week, let `x` be the three signals from earlier weeks and `y` the observed recommendation rate minus the baseline for that week. Initialize a 3×3 matrix `G` and a three-element vector `b` at zero. Predict before updating either of them.

```text
coefficients = solve(G + 6 I, b)
correction   = clip(dot(x, coefficients), -0.10, 0.10)
text         = clip(baseline + correction, 0, 1)

After the target week closes
G = 0.95 G + outer(x, x)
b = 0.95 b + x y
```

Each new outcome updates two small arrays. Older evidence loses 5% of its weight per resolved example. The ridge penalty shrinks noisy estimates and the correction cannot exceed ten percentage points. Replaying identical inputs regenerates the same state without counting any observation twice. Adding a new completed week gives the learner another example. History revisions or changes to the selected window can change the result.

### When text earns a role

- Require at least ten usable reviews in a week. An omitted week or a smaller sample starts a new run. If the last completed week is too sparse, abstain from forecasting.
- Four weeks establish context. The next three outcomes initialize the regression. Week eight is the first scored comparison. The following week's text never enters its own forecast.
- Wait for at least six scored comparisons in the current run. This requires 13 consecutive qualifying weeks before promoting text for week 14.
- Over the last six to eight comparisons, require a reduction in mean absolute error (MAE) of at least 0.25 percentage points and a strict win in more than half of those weeks. Ties do not count as wins.
- If both checks pass, the text weight is the smaller of 75% and `baseline MAE / (baseline MAE + text MAE)`. Otherwise it is zero. A failed check immediately returns the blend to ratings only. Continue scoring the challenger so it can recover later.

The thresholds are initial engineering choices. Six to eight comparisons are weak evidence, and an adaptive forecast can still lose to the baseline. The checks provide a conservative default rather than a statistical significance test.

## Reading the results

All three reported MAEs average absolute errors over the same scored weeks, equally weighted, including eligible earlier runs before gaps. A value of 0.04 means the forecast missed by four percentage points on average. The promotion rule uses a shorter rolling window, so its decision can differ from a ranking based on all weeks. An absent MAE means no eligible predictions have resolved.

This is a chronological backtest on surviving historical reviews. The sampler excludes reviews edited after the week closed where detectable, but deletions and later edits can still affect which reviews survive. The sampling method also affects the target. See [Steam sampling](steam.md). These scores estimate forecasting performance on that sample, without establishing a cause for changing recommendations.

For stronger research evidence, freeze the settings and log future forecasts before results arrive. Evaluate across several games and compare against richer rating-only models that use trends. The simple pooled baseline here cannot establish that text beats every possible rating-only model.

## Reproduce the checks

From the project root with the environment activated, run

```shell
python -m unittest discover -s tests -p test_forecast.py -v
```

The tests replay each historical prediction from only its preceding rows, simulate a reversal of the text signal, check ties and sparse periods, and verify the reported MAEs. Synthetic examples are tests of the algorithm, never evidence about a game's performance.
