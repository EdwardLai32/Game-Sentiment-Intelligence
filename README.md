# Game Sentiment Intelligence

**Can complaints in Steam reviews warn us that fewer players will recommend a game next week?**

[Explore the interactive study](https://edwardlai32.github.io/sentiment/) · [Methods and notation (PDF)](docs/Game-Sentiment-Guide.pdf) · [Edward Lai’s portfolio](https://edwardlai32.github.io/)

In a pilot of **3,840 English Steam reviews**, RoBERTa flagged negative language in **142 of 1,000 Counter-Strike 2 recommendations**. Text slightly reduced forecast error for two games and increased it for the third. Across 27 historical predictions, the gains were too small for any game’s final forecast to use text. [See the results by game](#initial-results).

The public dashboard replays the three-game pilot and three precomputed examples. Use the local app for new Steam searches, custom review scoring and weekly updates.

Type a Steam game name, App ID or store link. The local dashboard shows the weekly recommendation rate, complaints within positive reviews, a forecast and a comparison against a ratings-only approach. Review text is classified on this computer. The application runs without a Steam account or an API key.

**Version 0.3** adds four interactive views alongside Overview and [Sample bias](docs/bias.md). Compare two games on the same weeks, see when individual complaints changed, replay past forecasts and test new review text on your device.

![Counter-Strike 2 overview with a weekly forecast, sentiment breakdown and complaint topics](docs/dashboard.png)

## Reproduce the pilot

With Python 3.11 in a fresh virtual environment, the saved aggregates need only NumPy. The replay runs offline after installation and requires no GPU or model download.

```shell
git clone https://github.com/EdwardLai32/Game-Sentiment-Intelligence.git
cd Game-Sentiment-Intelligence
python -m pip install numpy==2.2.6
python tools/replay.py
```

## Launch

To score fresh reviews, use a launcher below from the cloned project or an extracted [source ZIP](https://github.com/EdwardLai32/Game-Sentiment-Intelligence/archive/refs/heads/main.zip).

- **Windows with NVIDIA.** Open **Start Windows.cmd** in this directory. The included launcher reuses the local Python environment. A new installation needs Python 3.11 and a current NVIDIA driver. Allow several GB for the CUDA wheel and model. The first run downloads dependencies.
- **Apple Silicon.** Open **Mac.command** from the project directory or run `/bin/bash ./Mac.command`. Native PyTorch uses Metal on supported Macs. See the [Mac and Docker guide](docs/mac.md) for Intel support and how to move history.
- **Docker on a supported Linux or Mac host.** Run `docker compose up --build` for the CPU version. Local data and model weights persist in named volumes.

Open [the local dashboard](http://127.0.0.1:8765) if your browser did not open automatically. Stop the native app with Ctrl+C in its terminal or use **Stop Windows.cmd** for a Windows background instance. Let any active analysis finish before stopping. There is no system startup service.

### Try the workflow

1. Search for **Counter-Strike 2**, enter **730**, or paste a Steam or SteamDB app URL. Select the correct result when multiple editions appear.
2. Keep 16 complete UTC weeks and up to 80 English reviews per week for a quick run. Use 26–52 weeks for a longer comparison. Busy titles use capped samples. Low-volume weeks may prevent a forecast.
3. Select **Analyze**. The first fresh batch downloads roughly 500 MB of weights. The footer shows the available device and the number of new reviews processed. A fully cached run does no inference.
4. Repeat with **Dota 2** (570) to try the comparison. Use **Saved reports** to switch games. **Export JSON** saves the active game's report, which may include short, unmoderated quotes. Review them before sharing.

### Explore the six tabs

| Tab | What to try |
| --- | --- |
| Overview | Compare the Steam recommendation rate with the share of thumbs-up reviews that contain negative language. |
| Compare games | Pick another saved title. Switch between recommendation rate, negative tone among recommendations and negative overall sentiment. Download the matched weekly counts, denominators and rates as CSV. |
| Topic trends | Choose a week and compare two consecutive periods of 1, 2, 4 or 8 weeks each. Click a cell to see the underlying counts. |
| Sample bias | Compare playtime, purchase type, free copies, Early Access, short reviews and repeated text. Check group sizes and the difference from Steam's matching English reviews. |
| Forecast replay | Step through historical predictions or jump to the largest adaptive error. Running mean absolute error (MAE) uses only outcomes up to the selected week. Open **Recorded forecasts** for predictions actually issued by this installation. |
| Review lab | Try the mixed example or type a review. See scores for the whole review and each matching clause. Scratch reviews stay out of the database and forecasts. The lab also works before saving a game. |

Compare games gives each shared UTC week equal weight. A week contributes only when both games have a denominator for the selected measure. Topic trends pools review counts within each period. A hatched cell means missing data and a dark cell means zero detected complaints. A review counts at most once per topic and can mention several topics. Differences are shown in percentage points (pp). These comparisons describe sampled reviews. They cannot establish what caused a change.

![Weekly complaint heatmap with the earlier and later rates and exact counts for a selected topic](docs/trends.png)

## The experiment

A Steam thumbs-up is one bit of feedback. A player can recommend a game and still complain about unreliable servers. The system measures that difference and tests whether changes in the language predict changes in the recommendation rate.

| Step | Implementation |
| --- | --- |
| Sample | Valve public APIs, deterministic selection across three parts of each week, bounded retries, no player identities stored |
| Read | Local RoBERTa scores positive, neutral and negative tone for whole reviews and clauses matching a topic |
| Summarize | Weekly recommendation share, mean negative score, negative flags among recommendations and complaint counts |
| Check sampling | Compare measured group differences, their uncertainty and coverage against Steam's matching population |
| Forecast | Four-week pooled rate plus a discounted ridge regression that learns to correct baseline errors |
| Evaluate | Chronological replay with a predict-before-update rule and mean absolute errors on identical weeks |
| Adapt | Include text only after enough recent wins and a meaningful reduction in error. Revert to ratings if it stops helping |

For a full description, see [review sampling](docs/steam.md), [language model and limitations](docs/sentiment.md), [recursive forecasting math](docs/forecast.md), and [sample bias checks](docs/bias.md).

### What updates itself?

While the dashboard runs, it checks saved games at startup and hourly. At the first check after Monday 00:00 UTC it fetches missing complete weeks using each game's last sample settings. It also catches up when the app reopens. Reopen the saved report or reload the page to see new results. Run **Analyze** at any time to refresh manually.

The forecast model learns from each newly observed recommendation rate. It rebuilds the chosen rolling window from saved weekly aggregates in chronological order. Each observation enters the fit once per replay. Reopening the same samples cannot manufacture additional experience. A failed refresh preserves the previous report. The language model and topic rules stay fixed. Automatic updates do not guarantee lower error.

The first issued prediction and its timing are saved separately from reconstructed forecasts. The predicted week starts immediately after the last complete Monday–Sunday UTC week. It may already be underway. The input excludes that week's reviews. An actual value is recorded when a later analysis with the same cap includes the completed target week and at least ten reviews. Long absences, changing settings and sparse weeks can leave gaps.

## Initial results

The RTX 4090 pilot processed **3,840 sampled English reviews** across three games from August 24 through December 13, 2026 UTC. Each game supplied 16 weekly samples of 80 reviews. The first seven weeks initialized the model, leaving nine scored weeks per game.

| Game | Ratings MAE | Ratings + text MAE | Adaptive MAE | Flagged among positive reviews |
| --- | ---: | ---: | ---: | ---: |
| Counter-Strike 2 | 4.097 pp | 4.008 pp | 4.097 pp | 142 / 1,000 |
| Stardew Valley | 1.563 pp | 1.562 pp | 1.563 pp | 65 / 1,259 |
| Dota 2 | 5.139 pp | 5.309 pp | 5.139 pp | 102 / 984 |

The text model showed mixed results. All three final forecasts retained the baseline. Small differences over nine scored weeks are weak evidence. A model flag is an estimate of negative tone, and can be wrong. These numbers describe a capped review sample. They do not establish churn, causality, or an improvement in production.

### Who was represented?

| Game | Under 10 hours | 50+ hours | Gap | Sample minus matching Steam rate |
| --- | ---: | ---: | ---: | ---: |
| Counter-Strike 2 | 89.1% (122/137) | 73.3% (623/850) | +15.76 pp | −1.76 pp |
| Stardew Valley | 94.0% (187/199) | 99.3% (683/688) | −5.30 pp | −0.04 pp |
| Dota 2 | 73.3% (88/120) | 75.2% (738/981) | −1.90 pp | −1.68 pp |

The first two playtime comparisons passed the screening rule. The third was inconclusive. The target is the share of sampled recommendations. Longer playtime may itself reflect enjoyment, and low playtime may indicate an early problem. The sample-to-Steam column compares votes from the full sample, across all playtime bands, with the same period's matching English reviews. The full comparison includes later edits that the sample excludes.

[Fixed pilot inputs](examples/pilot.json) contain weekly aggregates without quotes or reviewer IDs. Replay the forecasts and all six checks offline from the project environment with `python tools/replay.py`. Live queries will return a different window as time passes.

## Development

The app expects Python 3.11. With the project environment active, run the following.

```shell
python -m gsi.web
python -m gsi 730 --weeks 16 --cap 80 --json
python -m gsi "Stardew Valley"
python -m pytest -q
python tools/replay.py
python tools/package.py
```

To activate, run `.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS. You can also run the environment's Python directly. For manual setup, create a virtual environment with `python -m venv .venv`, activate it, then install the appropriate [PyTorch wheel](https://pytorch.org/get-started/previous-versions/#v291) and dependencies.

```shell
# NVIDIA Windows
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
# Apple Silicon instead
python -m pip install torch==2.9.1
# Both platforms
python -m pip install -r requirements.txt
```

The two [MCP servers](docs/mcp.md) expose local report tools and Steam analysis tools independently. No assistant or paid service is required. The web API also exposes `/openapi.json`, `/api/status`, `/api/search?q=730`, `/api/reports` and `/api/report/730`. Submit JSON to `POST /api/analyze` with appid, weeks and per_week, then poll `/api/jobs/{job_id}`.

For a scratch prediction, send `{"text":"Great story, but the servers are awful."}` to `POST /api/inspect` as JSON. The input limit is 2,400 characters. The same classifier and topic rules apply, including a maximum of 256 tokens per model input and eight topic clauses. An HTTP 409 means another analysis is using the model. Retry when it finishes.

Run the additional dashboard calculation tests with `node --test tests/test_metrics.js` if Node.js is installed. The running app requires only Python and a browser.

| Environment variable | Default | Use |
| --- | --- | --- |
| GSI_DEVICE | auto | Choose cuda, mps or cpu explicitly |
| GSI_AUTO_REFRESH | 1 | Set to 0 for manual updates only |
| GSI_DATA | data | Override the directory containing the SQLite database |
| GSI_MODELS | .models | Override the model cache directory |
| GSI_PORT | 8765 | Set an alternative local HTTP port |
| GSI_NO_BROWSER | 0 | Set to 1 to launch without opening a browser |

The dashboard binds to localhost. Keep it private. It has no user authentication. Docker publishes only on the host loopback interface. The database holds weekly aggregates, a few short complaint excerpts, saved reports and issued predictions. Full reviews and reviewer profiles are excluded from the database. Keep `data/`, `.models/` and `.venv/` out of source control.

## Attribution

Reviews and concurrent player snapshots come from Valve's [Steam review API](https://partner.steamgames.com/doc/webapi/IUserReviewsService) and [current players API](https://partner.steamgames.com/doc/webapi/ISteamUserStats#GetNumberOfCurrentPlayers). A SteamDB link is parsed for its App ID only. Historical player counts are outside this version.

Text classification uses [Cardiff NLP's Twitter-RoBERTa sentiment model](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Model weights are downloaded separately. See [model details](docs/sentiment.md) for the pinned conversion, processing and citation. This independent project is unaffiliated with Valve, SteamDB or the game publishers.
