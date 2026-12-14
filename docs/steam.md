# Steam data and sampling

## What the sample represents

The unit of observation is a public Steam review in English. Each week covers Monday at 00:00 UTC through the next Monday, excluding that next Monday. A run on Sunday evening in Toronto may already fall on Monday in UTC. Only completed weeks enter the sample.

The weekly recommendation rate answers **what fraction of the sampled reviewers clicked Recommend?** It does not describe all players. The sample includes both recommendation choices and all purchase types. The Steam off-topic filter stays enabled. Steam's published score can differ because of the language, time window, purchase rules, filtering and sampling.

## How collection works

1. Search by title, Steam App ID or a Steam Store or SteamDB app link. Links supply an ID locally. The app never fetches the pasted URL. Searches and app metadata use Valve's public English US storefront, which also lists some DLC and soundtracks. Region-restricted and delisted games may be missing. Use the numeric ID for ambiguously named games.
2. Request the newest 100 English reviews in each uncached week from Valve's [GetAppReviews](https://partner.steamgames.com/doc/webapi/IUserReviewsService#GetAppReviews) endpoint. If that covers the week, no second request is necessary.
3. For larger weeks, request up to two additional pages with earlier time cutoffs. The cutoffs are 32–68 and 88–124 hours after Monday midnight. A hash of the App ID and week determines both cutoffs, so different weeks sample different times. The third cutoff is the end of Sunday. Check every response against the exact requested date range.
4. Remove duplicate review IDs. Exclude reviews edited at or after the end of their creation week, then discard blank text and reviews outside the English language filter. Keep the review ID, text, recommendation, timestamps, playtime at review and three review context flags for local processing. No author identifier is retained. Treat review text as untrusted user content.
5. Within each band, use a stable hash of the review ID to shuffle the available records. Take turns drawing from each band until reaching the requested weekly cap or exhausting the available reviews. A quiet band yields its unused slots to the others.
6. Return the result in chronological order. Network retries are bounded. A failed or malformed response interrupts the run so an unavailable week cannot masquerade as a week without reviews.

For a live popularity snapshot, the app can query Valve's [GetNumberOfCurrentPlayers](https://partner.steamgames.com/doc/webapi/ISteamUserStats#GetNumberOfCurrentPlayers) endpoint. That number is independent of the historical sample. A failed lookup produces an unavailable value. An actual zero is preserved.

## Auditing the sample

Pass an empty dictionary as `week_stats` to `fetch_reviews` to collect the following counts. Each ISO Monday identifies one uncached week. The dictionary updates only after every requested week succeeds.

| Field | Meaning |
| --- | --- |
| `matching` | Valve's full-week count of matching English reviews before local exclusions and sampling |
| `positive` | Number of those reviews recommending the game, or unknown if the reference is missing or inconsistent |
| `fetched` | Unique review IDs across the fetched pages before local exclusions |
| `edited` | Fetched reviews edited after the cutoff |
| `empty` | Remaining fetched reviews with blank text or a language mismatch |
| `eligible` | Fetched reviews remaining after both exclusions |
| `sampled` | Rows returned for sentiment analysis after applying the cap and deduplicating |

The first request spans the whole week. Its `query_summary.total_positive` and `total_negative` must sum to both `total_reviews` and the matching count. The counts must also accommodate all observed votes. Additional pages cannot overwrite these totals. A positive count of zero is meaningful. A recommendation **rate** is undefined when the matching count is zero. Some sampled text may become empty during later text cleaning, so the final number scored can be smaller than the number sampled.

Compare the sample's recommendation share with the full-week reference for the same dates. A five percentage point gap means the two sets of reviewers gave different proportions of thumbs up. Candidate explanations include the time windows, excluded edits, and differences in how busy weeks are weighted. The reference reflects the votes visible to Valve **at collection time**, including later edits. Keep it out of historical forecasting features. A small gap does not establish that the sample represents silent players or every complaint.

## Playtime and purchase context

The `playtime` value is `author.playtime_at_review` in minutes. Divide by 60 for hours. Zero is a valid observation. Missing and invalid values are unknown, including negative and non-finite values. Lifetime playtime includes activity after the review and cannot fill these gaps. Long playtime can reflect familiarity, persistence or survivorship. Group differences are descriptive.

Steam supplies separate flags for a Steam purchase, a reviewer marking the game as received for free, and a review written during early access. A non-Steam purchase does not establish that the reviewer received a free copy. Missing or malformed flags remain unknown. Report the known count behind each comparison and account for missing values when reading group percentages.

## Limitations to mention in an interview

- **Time sampling.** Steam orders reviews by recency. On busy titles the available reviews may cluster around the three cutoffs. A burst of complaints can be missed. Use the full-week matching count when interpreting how much of a busy week the sample covers.
- **Historical edits.** Steam supplies the current version of each review. Excluding later edits prevents future wording from entering older model inputs. It cannot recover deleted reviews, and discarding later edits can bias a replay by preferentially removing reviewers who changed their minds. Saving snapshots prospectively is stronger evidence than a reconstructed historical replay.
- **Scope.** Reviewers are self-selected. English-language trends may not generalize to all countries. A decline in recommendations cannot establish a decline in player retention or the cause of dissatisfaction.
- **Reliability.** Anonymous calls can be rate-limited. Store search and app details use Valve storefront endpoints without the same documentation guarantees as the reviews API. A missing search result can still be resolvable by ID.

## Offline checks

Run `python -m unittest discover -s tests -p test_steam.py -v` from the project root in the project environment. These checks use synthetic HTTP responses and do not require network access.
