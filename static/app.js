"use strict";

// All user-provided and Steam content is text. Never interpret review markup as HTML.
const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (className) el.className = className;
  return el;
}
const num = n => n.toLocaleString("en-US");
const pct = n => Number.isFinite(n) ? (100 * n).toFixed(1) + "%" : "—";
const points = n => Number.isFinite(n) ? (100 * n).toFixed(2) + " pp" : "—";
const weekMs = 7 * 86400000;
const date = (value, full = false) => new Date(value).toLocaleDateString("en-US", {
  month: "short", day: "numeric", year: full ? "numeric" : undefined, timeZone: "UTC"
});
function dates(start, lastStart) {
  const end = Date.parse(lastStart) + weekMs - 86400000;
  return date(start, new Date(start).getUTCFullYear() !== new Date(end).getUTCFullYear()) + " – " + date(end, true);
}
async function api(path, data, timeout=30000) {
  const res = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: data ? {"Content-Type": "application/json"} : {},
    body: data ? JSON.stringify(data) : undefined,
    signal: AbortSignal.timeout(timeout), cache: "no-store"
  });
  const json = await res.json().catch(() => null);
  if (!res.ok || json == null) {
    const reason = json?.detail;
    throw new Error(typeof reason === "string" ? reason : reason?.[0]?.msg || "Request failed (" + res.status + ").");
  }
  return json;
}
function error(msg = "") {
  put("error", msg);
  $("error").hidden = !msg;
}
function statusLine(msg = "") {
  put("status", msg);
  $("status").hidden = !msg;
}
let report, selected, busy = false, options = {weeks:16, per_week:80};
function updateSampling(weeks, per_week) {
  options = {weeks, per_week};
  put("sampling-label", weeks + " weeks × " + per_week);
}
$("configure").onclick = () => {
  $("weeks").value = options.weeks;
  $("per-week").value = options.per_week;
  $("options").showModal();
};
$("sample-form").onsubmit = e => {
  e.preventDefault();
  updateSampling($("weeks").valueAsNumber, $("per-week").valueAsNumber);
  $("options").close();
};
document.querySelectorAll(".dismiss").forEach(button => button.onclick = () => button.closest("dialog").close());
$("saved").onclick = () => {
  $("saved-dialog").showModal();
  library().catch(e => { $("saved-dialog").close(); error(e.message); });
};
$("export").onclick = () => {
  const link = element("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type:"application/json"}));
  link.download = "game-sentiment-" + report.appid + "-" + report.analyzed_at.slice(0,10) + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1500);
};

// A stale response must never overwrite a more recent query or a selected game.
let searchEpoch = 0, pending, found = [], active = -1, foundFor;
const query = $("query");
function closePicker() {
  clearTimeout(pending);
  searchEpoch++;
  $("matches").hidden = true;
  query.setAttribute("aria-expanded","false");
  query.removeAttribute("aria-activedescendant");
  active = -1;
}
function selectGame(game) {
  closePicker();
  selected = game;
  query.value = game?.name ?? "";
  $("clear").hidden = !selected;
}
function highlight(index) {
  active = index;
  Array.from($("matches").children).forEach((el, i) => {
    el.setAttribute("aria-selected", String(i === index));
    if (i === index) {
      query.setAttribute("aria-activedescendant", el.id);
      el.scrollIntoView({block:"nearest"});
    }
  });
}
function suggestions(games, msg) {
  const list = $("matches");
  list.replaceChildren();
  list.hidden = false;
  query.setAttribute("aria-expanded","true");
  if (!games.length) list.append(element("p", msg));
  games.forEach((game, i) => {
    const row = element("div");
    row.id = "match-" + i;
    row.setAttribute("role", "option");
    row.append(element("span", game.name), element("span", "App " + game.appid, "aside"));
    row.onclick = () => {selectGame(game); $("start").focus();};
    list.append(row);
  });
}
async function search(term) {
  const epoch = ++searchEpoch;
  found = [];
  suggestions([], "Searching Steam…");
  try {
    const games = await api("search?q=" + encodeURIComponent(term));
    if (epoch !== searchEpoch) return;
    found = games;
    foundFor = term;
    suggestions(games, "No results. Try the Steam App ID or a different title.");
  } catch (e) {
    if (epoch === searchEpoch) suggestions([], e.message);
  }
}
query.oninput = () => {
  selected = null;
  closePicker();
  error();
  $("clear").hidden = !query.value;
  const term = query.value.trim();
  if (term) pending = setTimeout(() => search(term), 350);
};
query.onkeydown = e => {
  if (e.key === "Escape" || e.key === "Tab") return closePicker();
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if ($("matches").hidden && query.value.trim()) return search(query.value.trim());
    if (found.length) highlight(active < 0 ? 0 : (active + (e.key === "ArrowDown" ? 1 : -1) + found.length) % found.length);
  }
  if (e.key === "Enter" && active >= 0 && found[active]) selectGame(found[active]);
};
document.addEventListener("pointerdown", e => {
  if (!$("picker").contains(e.target)) closePicker();
});
$("clear").onclick = () => {selectGame(null); error(); query.focus();};
document.querySelectorAll("[data-game]").forEach(button => {
  button.onclick = () => {
    selectGame({appid:Number(button.dataset.game), name:button.textContent});
    $("start").focus();
  };
});

function lock(value) {
  busy = value;
  for (const id of ["start","query","clear","configure","saved"]) $(id).disabled = value;
  document.querySelectorAll("[data-game]").forEach(b => { b.disabled = value; });
}
async function library() {
  const games = await api("reports");
  put("report-count", games.length);
  $("report-count").hidden = !games.length;
  $("library").replaceChildren();
  if (!games.length) $("library").append(element("p", "Analyze a game to save a report on this computer."));
  for (const item of games) {
    const button = element("button");
    button.append(element("span", item.name),element("span", date(item.analyzed_at,true),"aside"));
    button.onclick = () => {
      $("saved-dialog").close();
      openReport(item.appid);
    };
    $("library").append(button);
  }
  return games;
}
async function load(appid) {
  const result = await api("report/" + appid);
  render(result);
  selectGame(result);
  updateSampling(result.weeks_requested, result.per_week);
}
async function openReport(appid) {
  if (busy) return;
  lock(true);
  closePicker();
  error();
  try {
    await load(appid);
    window.scrollTo(0,0);
  } catch (e) {
    error(e.message);
  } finally { lock(false); }
}
$("analyze").onsubmit = async e => {
  e.preventDefault();
  const term = query.value.trim();
  if (busy || !term) return;
  closePicker();
  error();
  lock(true);
  try {
    if (!selected) {
      statusLine("Looking up the game on Steam…");
      const games = foundFor === term && found.length ? found : await api("search?q=" + encodeURIComponent(term));
      if (!games.length) throw new Error("No game found. Try another title, store link or Steam App ID.");
      const exact = games.find(g => g.name.toLowerCase() === term.toLowerCase());
      if (!exact && games.length > 1) {
        found = games;
        foundFor = term;
        suggestions(games);
        requestAnimationFrame(() => query.focus());
        return;
      }
      selectGame(exact || games[0]);
    }
    statusLine("Starting analysis of " + selected.name + "…");
    const job = await api("analyze", {appid:selected.appid, ...options});
    while (true) {
      await new Promise(resolve => setTimeout(resolve, 1100));
      const result = await api("jobs/" + encodeURIComponent(job.job_id));
      if (result.status === "error") throw new Error(result.message || "Analysis failed.");
      if (result.status === "done") {
        await load(result.appid);
        await library();
        return;
      }
      statusLine(selected.name + " · " + result.message);
    }
  } catch (e) {
    error(e.message);
  } finally {
    statusLine();
    lock(false);
  }
};

function sentiment(s) {
  $("dist").replaceChildren();
  $("breakdown").replaceChildren();
  put("sample-size", num(s.n) + " English reviews");
  for (const [title, value, tone] of [["Positive",s.positive_count,"green"],["Neutral",s.neutral_count,"slate"],["Negative",s.negative_count,"red"]]) {
    const group = element("div");
    group.style.setProperty("--tone","var(--" + tone + ")");
    group.append(element("dt",title), element("dd",pct(value/s.n)));
    group.title = num(value) + " reviews";
    $("breakdown").append(group);
    if (value > 0) {
      const segment = element("div");
      segment.style.flex = value;
      segment.style.setProperty("--tone","var(--" + tone + ")");
      $("dist").append(segment);
    }
  }
  put("mixed", s.recommended ? pct(s.mixed) : "—");
  put("mixed-detail", s.recommended
    ? num(s.hidden) + " of " + num(s.recommended) + " thumbs-up reviews scored at least 55% negative overall or on a topic."
    : "No thumbs-up reviews in this sample.");
  const topics = Object.entries(s.aspects).filter(([,count]) => count > 0).sort((a,b) => b[1]-a[1]);
  $("topics").replaceChildren();
  if (!topics.length) $("topics").append(element("p","No negative topic matches found in this sample."));
  for (const [label,count] of topics.slice(0,5)) {
    const line = element("div",null,"topic");
    const track = element("div",null,"track");
    const fill = element("div");
    fill.style.width = (100*count/topics[0][1]) + "%";
    track.append(fill);
    line.append(element("span",label),track,element("span",num(count)));
    $("topics").append(line);
  }
}
// These checks use the report's pooled counts. The model never sees subgroup flags.
const indicatorNotes = {
  playtime: "Hours played when the review was posted. The comparison pools the two shortest and two longest playtime groups.",
  steam_purchase: "Steam records where the game was acquired. A copy obtained elsewhere can also be a paid purchase.",
  received_for_free: "“Yes” means the reviewer marked the game as received for free. Unmarked copies may also have been free.",
  written_during_early_access: "“Yes” means the review was written during Early Access. Versions of the game can differ across these groups.",
  brief: "“Yes” means three words or fewer. Short reviews can express genuine opinions.",
  repeated: "“Yes” counts extra copies in the same week of text at least six words long, ignoring punctuation, spacing and case. Players can repeat memes independently."
};
const signedPoints = n => {
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) < 1e-12) return "0.00 pp";
  return (n > 0 ? "+" : "−") + (Math.abs(n) < .00005 ? (Math.abs(n)*100).toPrecision(2)+" pp" : points(Math.abs(n)));
};
function ratioCell(value, count, total) {
  const cell = element("td");
  if (!total || !Number.isFinite(value)) {
    cell.append(element("span","—"),element("span","No observations","sr"));
    return cell;
  }
  const line = element("div",null,"cell-rate");
  line.append(element("strong",pct(value)),element("span",num(count)+" / "+num(total),"aside"));
  const bar = element("div",null,"meter");
  const fill = element("div");
  fill.style.width = (100*Math.min(1, Math.max(0,value))) + "%";
  bar.setAttribute("aria-hidden","true");
  bar.append(fill);
  cell.append(line,bar);
  return cell;
}
function showIndicator(bias,group) {
  const c = group.comparison;
  const sparse = c.status === "sparse";
  const confidence = (100*bias.confidence).toFixed(2) + "%";
  put("indicator-coverage",num(group.known)+" known · "+num(group.unknown)+" missing");
  const others = bias.groups.filter(g => g.key !== group.key && g.comparison.status === "signal");
  $("other-patterns").hidden = !others.length;
  $("other-patterns").replaceChildren();
  if (others.length) {
    $("other-patterns").append("Also worth checking");
    for (const item of others) {
      const switcher = element("button",item.label);
      switcher.type = "button";
      switcher.onclick = () => {
        const indicator = $("indicator");
        indicator.value = item.key;
        indicator.onchange();
        indicator.focus();
      };
      $("other-patterns").append(switcher);
    }
  }
  $("comparison-status").setAttribute("data-state",c.status);
  put("comparison-status",sparse ? "Small sample" : c.status === "signal" ? "Pattern worth checking" : "Inconclusive");
  put("group-finding",sparse
    ? "A comparison needs at least "+num(bias.min_group)+" reviews in each group."
    : group.key==="playtime"
      ? pct(c.rate_a)+" of reviewers with under 10 hours recommended the game, compared with "+pct(c.rate_b)+" of those with 50+ hours."
      : "The thumbs-up rate was "+pct(c.rate_a)+" for “"+c.a+"” and "+pct(c.rate_b)+" for “"+c.b+"”.");
  put("gap-range",sparse
    ? c.a+" ("+num(c.n_a)+") and "+c.b+" ("+num(c.n_b)+")"
    : "Gap "+signedPoints(c.gap)+" · "+confidence+" interval from "+signedPoints(c.low)+" to "+signedPoints(c.high));
  put("group-caption","Recommendations and negative tone by " + group.label);
  const body = $("group-rows");
  body.replaceChildren();
  for (const row of group.rows) {
    if (row.unknown && !row.n) continue;
    const line = element("tr", null, row.unknown ? "unknown" : null);
    const label = element("th",row.label);
    label.scope = "row";
    label.append(element("span",num(row.n)+(row.n===1 ? " review" : " reviews"),"aside"));
    line.append(label,ratioCell(row.rate,row.recommended,row.n),ratioCell(row.mixed,row.hidden,row.recommended));
    body.append(line);
  }
  put("indicator-note",indicatorNotes[group.key] || "");
  $("shared-weeks").hidden = !Number.isFinite(c.same_week_gap);
  if (Number.isFinite(c.same_week_gap)) {
    $("shared-weeks").className = c.reversal ? "aside reversed" : "aside";
    put("shared-weeks","Comparing within "+num(c.same_weeks)+" shared "+(c.same_weeks===1?"week":"weeks")+
      ", the gap is "+signedPoints(c.same_week_gap)+"."+(c.reversal?" The direction reverses. Interpret with care.":""));
  }
}
function showBenchmark(b,s) {
  $("benchmark").hidden = !b;
  if (!b) return;
  put("bench-weeks",num(b.weeks)+" of "+num(b.total_weeks)+" weeks");
  const compared = Number.isFinite(b.gap) && Number.isFinite(b.rate);
  $("bench-gap").hidden = $("bench-split").hidden = !compared;
  put("bench-gap", signedPoints(b.gap));
  put("bench-summary",compared ? "Sample minus Steam recommendation rate"
    : "Steam totals are incomplete. We need every week to compare rates.");
  $("bench-rates").replaceChildren();
  function addRate(label,value) {
    const row = element("div");
    row.append(element("dt",label),element("dd",pct(value)));
    $("bench-rates").append(row);
  }
  addRate("Sample",s.rate);
  if (compared) {
    addRate("Steam reweighted by week",b.weekly_rate);
    addRate("All matching Steam reviews",b.rate);
    put("bench-split","Differences in weekly volume account for "+signedPoints(b.mix_gap)+
        ". The remaining gap within weeks is "+signedPoints(b.sampling_gap)+".");
  }
  const covered = Number.isFinite(b.matching) && Number.isFinite(b.coverage);
  put("bench-share",covered
    ? num(b.sampled)+" of "+num(b.matching)+" matching English reviews sampled ("+pct(b.coverage)+")."
    : num(b.sampled)+" English reviews sampled. Coverage unavailable.");
  put("bench-audit","Fetched "+num(b.fetched)+" reviews. Excluded "+num(b.edited)+
    " edited after their week closed and "+num(b.empty)+" that were empty or outside the language filter."+
    (b.unscored ? " Another "+num(b.unscored)+" had no text left after cleaning." : ""));
}
function sampleBias(bias,summary) {
  const groups = bias?.groups;
  const ready = Boolean(groups?.length);
  $("bias-report").hidden = $("group-picker").hidden = !ready;
  $("bias-legacy").hidden = ready;
  if (!ready) return;
  $("bias-method").open = false;
  const indicator = $("indicator");
  indicator.replaceChildren();
  for (const group of groups) {
    const option = element("option",group.label);
    option.value = group.key;
    indicator.append(option);
  }
  indicator.value = groups[0].key;
  indicator.onchange = () => showIndicator(bias,groups.find(g=>g.key===indicator.value) || groups[0]);
  showIndicator(bias,groups[0]);
  showBenchmark(bias.benchmark,summary);
  put("thresholds","The gap is the first group’s thumbs-up rate minus the second’s, in percentage points (pp). A pattern is flagged only with at least "+
    num(bias.min_group)+" reviews per group, a gap of "+Number((100*(bias.min_gap??.05)).toFixed(2))+
    " points or more in either direction and an interval that excludes zero. The intervals account for "+
    groups.length+" planned comparisons. They describe sampling uncertainty under independent observations and cannot correct selection bias.");
  put("same-week-method","The shared-week check compares groups within each week, weighting each gap by the smaller group’s count. It needs at least three weeks with three or more reviews in both groups, and those smaller counts must total at least "+num(bias.min_group)+".");
}
function comparison(f) {
  const delta = f.baseline_mae - f.text_mae;
  put("accuracy", !f.evaluated ? "There are too few consecutive samples to compare forecasts yet."
    : Math.abs(delta) < .00005 ? "The text and ratings forecasts have the same average error to two decimal places."
    : "Adding text " + (delta > 0 ? "reduced" : "increased") + " average error by " + points(Math.abs(delta)) + " across the weeks tested.");
  put("evaluated", f.evaluated + (f.evaluated === 1 ? " week" : " weeks") + " replayed · Lower is better");
  $("scored").replaceChildren();
  for (const [label, mae] of [["Ratings only",f.baseline_mae],["Ratings + text",f.text_mae],["Adaptive blend",f.adaptive_mae]]) {
    const row = element("tr");
    row.append(element("td",label),element("td",points(mae)));
    $("scored").append(row);
  }
  put("mode", f.mode);
  put("model-note", f.note);
  put("weight", f.prediction == null ? "" : "Weight on the text-enhanced model · " + pct(f.text_weight));
}
function issuedForecasts(ledger) {
  $("issued").open = false;
  $("ledger").replaceChildren();
  if (!ledger?.length) {
    $("ledger").append(element("p","No forecasts recorded yet."));
    return;
  }
  const table = element("table");
  const head = table.createTHead().insertRow();
  for (const title of ["Target week","Forecast","Actual","Error"]) head.append(element("th",title));
  const body = table.createTBody();
  for (const item of [...ledger].sort((a,b)=>b.target_start.localeCompare(a.target_start))) {
    const row = body.insertRow();
    const week = element("td",date(item.target_start,true));
    if (item.issued) week.append(element("small","Saved " + date(item.issued,true)));
    const gap = item.actual == null || item.prediction == null ? null : Math.abs(item.prediction-item.actual);
    row.append(week,element("td",pct(item.prediction)),element("td",pct(item.actual)),element("td",points(gap)));
  }
  $("ledger").append(table);
}
function render(data) {
  const {weekly,forecast:f,summary:s} = data;
  const last = weekly.at(-1);
  report = data;
  document.title = data.name + " · Game Sentiment Intelligence";
  $("welcome").hidden = $("starter").hidden = $("engine").hidden = true;
  $("report").hidden = $("nav").hidden = false;
  put("game",data.name);
  $("store").href = "https://store.steampowered.com/app/" + Number(data.appid) + "/";
  const metadata = ["Steam " + data.appid, num(s.n) + " sampled reviews", pct(s.rate) + " recommended"];
  if (last) metadata.push(dates(weekly[0].start, last.start) + " UTC");
  $("metadata").replaceChildren(...metadata.map(text => element("span", text)));
  $("players-at").hidden = data.players == null;
  put("players", data.players == null ? "" : num(data.players));
  $("warnings").hidden = !data.warnings?.length;
  if (data.warnings?.length) {
    const warnings = [...new Set(data.warnings)];
    if (warnings.length === 1) put("warnings",warnings[0]);
    else {
      const detail = element("details");
      const list = element("ul");
      list.append(...warnings.map(msg=>element("li",msg)));
      detail.append(element("summary", warnings.length + " sampling notes"), list);
      $("warnings").replaceChildren(detail);
    }
  }
  if (f.prediction == null) put("rate","—");
  else $("rate").replaceChildren((100*f.prediction).toFixed(1),element("span","%"));
  put("target", f.target_start ? dates(f.target_start,f.target_start) : "Forecast unavailable");
  let change = f.note;
  if (last && f.prediction != null) {
    const delta = (f.prediction-last.rate)*100;
    change = Math.abs(delta)<.05 ? "Flat vs. last week" : (delta>0?"+":"") + delta.toFixed(1) + " pp vs. last week";
  }
  put("change",change);
  put("last-rate",pct(last?.rate));
  drawChart();
  sentiment(s);
  sampleBias(data.bias,s);
  comparison(f);
  issuedForecasts(data.ledger);
  $("excerpts").open = false;
  $("sample-reviews").hidden = !data.examples?.length;
  $("examples").replaceChildren();
  for (const review of data.examples?.slice(0,3) || []) {
    const card = element("blockquote");
    card.append(element("strong",review.topic || "Negative tone"),element("p", review.text),element("div","Negative score · " + pct(review.confidence),"aside"));
    $("examples").append(card);
  }
  resetViews(data);
  put("device",data.device);
  put("model-name",data.model);
  $("reuse").hidden = !data.run;
  if (data.run) put("reuse",num(data.run.new_reviews)+" new reviews · "+data.run.cached_weeks+" cached weeks");
  put("refreshed","Analyzed " + new Date(data.analyzed_at).toLocaleString("en-US",{dateStyle:"medium",timeStyle:"short",timeZone:"UTC"}) + " UTC");
}

// SVG x positions always advance one calendar week, including weeks with no reviews.
function drawChart() {
  const box = $("series");
  const svg = $("chart");
  if (!report || !box.clientWidth || !report.weekly.length) return;
  const {weekly,forecast} = report;
  const actual = new Map(weekly.map(w=>[w.start,w]));
  const predicted = new Map(forecast.history.map(w=>[w.start,w.adaptive]));
  if (forecast.target_start && forecast.prediction != null) predicted.set(forecast.target_start, forecast.prediction);
  const first = Date.parse(weekly[0].start);
  const latest = predicted.has(forecast.target_start) ? forecast.target_start : weekly.at(-1).start;
  const weeks = (Date.parse(latest)-first)/weekMs+1;
  const series = Array.from({length:weeks},(_,i) => {
    const start = new Date(first+i*weekMs).toISOString().slice(0,10);
    const row = actual.get(start);
    return {start, rate:row?.rate, n:row?.n, predicted:predicted.get(start)};
  });
  plotTimeline(box,svg,$("tooltip"),series,["Actual","Forecast"],true);
}

function plotTimeline(box,svg,tip,series,labels,forecastMode=false) {
  const width = box.clientWidth, height = box.clientHeight, weeks=series.length;
  if (!width || !height || !weeks) return;
  svg.replaceChildren();
  tip.hidden = true;
  const svgNode = (name,attrs,parent = svg) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg",name);
    for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    parent.append(node);
    return node;
  };
  const values = series.flatMap(p => [p.rate, p.predicted]).filter(Number.isFinite);
  if (!values.length) return;
  const min = Math.min(...values), max = Math.max(...values);
  const step = max-min > .52 ? 25 : max-min > .25 ? 10 : 5;
  let bottom = Math.max(0,Math.floor((min*100-1)/step)*step);
  let top = Math.min(100,Math.ceil((max*100+1)/step)*step);
  while (top-bottom < step*3) {
    if (bottom > 0) bottom-=step;
    if (top-bottom < step*3 && top < 100) top+=step;
  }
  const left=42,right=width-12, foot=height-30;
  const x=i=>weeks===1 ? (right+left)/2 : left+i*(right-left)/(weeks-1);
  const y=value=>foot-(value*100-bottom)*(foot-12)/(top-bottom);
  for (let tick=bottom;tick<=top;tick+=step) {
    const at = y(tick/100);
    svgNode("line",{x1:left,y1:at,x2:right,y2:at,stroke:"var(--edge)","stroke-width":1});
    svgNode("text",{x:left-9,y:at+4,"text-anchor":"end"}).textContent = tick+"%";
  }
  const ticks = Math.min(weeks, Math.max(2,Math.floor((right-left)/75)+1),8);
  for (let i=0;i<ticks;i++) {
    const index = ticks===1 ? 0 : Math.round(i*(weeks-1)/(ticks-1));
    svgNode("text",{x:x(index),y:height-5,"text-anchor":i===ticks-1 && ticks>1?"end":"middle"}).textContent = date(series[index].start);
  }
  const grad = svgNode("linearGradient",{id:svg.id+"-area",x1:0,y1:0,x2:0,y2:1},svgNode("defs",{}));
  for (const [offset,opacity] of [[0,.19],[1,.005]]) {
    svgNode("stop",{offset,"stop-color":"var(--green)","stop-opacity":opacity},grad);
  }
  function trace(key,color,dashed) {
    for (let i=0;i<weeks;i++) {
      if (!Number.isFinite(series[i][key])) continue;
      const start = i;
      while (Number.isFinite(series[i+1]?.[key])) i++;
      const points = series.slice(start,i+1).map((row,k)=>[x(start+k),y(row[key])]);
      const line = "M" + points.map(p=>p.join(" ")).join("L");
      if (!dashed && forecastMode) svgNode("path",{d:line+"L"+x(i)+" "+foot+"H"+x(start)+"Z",fill:"url(#"+svg.id+"-area)"});
      svgNode("path",{d:line,stroke:color,"stroke-dasharray":dashed?"5 5":"none","stroke-width":2.3,fill:"none"});
      points.forEach(([cx,cy],k) => {
        const final = forecastMode && dashed && start+k===weeks-1;
        if (weeks < 27 || final || k===0 || start+k===i) {
          if (final) svgNode("circle",{cx,cy,r:9,fill:color,opacity:.2});
          svgNode("circle",{cx,cy,r:final?5:3,fill:dashed?color:"var(--panel)",stroke:color,"stroke-width":1.8});
        }
      });
    }
  }
  trace("rate","var(--green)",false);
  trace("predicted","var(--violet)",true);
  const guide = svgNode("line",{y1:8,y2:foot,stroke:"var(--muted)","stroke-width":1,visibility:"hidden"});
  let focused = weeks-1;
  function inspect(i) {
    focused = Math.min(weeks-1,Math.max(0,i));
    const p = series[focused];
    guide.setAttribute("x1",x(focused));
    guide.setAttribute("x2",x(focused));
    guide.setAttribute("visibility","visible");
    tip.replaceChildren(element("strong",date(p.start,true)+" UTC"));
    if (!forecastMode && !p.counts) tip.append(element("div","No shared sample for this measure"));
    else [p.rate,p.predicted].forEach((value,k)=>{
      const counts = p.counts?.[k];
      const extra = counts ? " ("+num(counts.count)+"/"+num(counts.base)+")" : "";
      tip.append(element("div",labels[k]+" · "+pct(value)+extra));
    });
    if (p.n) tip.append(element("div",num(p.n)+" reviews"));
    tip.hidden = false;
    const point = x(focused);
    tip.style.left = Math.max(0, Math.min(width-tip.offsetWidth,point+tip.offsetWidth+12 <= width ? point+12 : point-tip.offsetWidth-12)) + "px";
  }
  const hide = () => {
    guide.setAttribute("visibility","hidden");
    tip.hidden = true;
  };
  box.onpointerdown = box.onpointermove = e => {
    const pos = e.clientX - box.getBoundingClientRect().left;
    inspect(Math.round((pos-left)/(right-left)*(weeks-1)));
  };
  box.onfocus = () => inspect(focused);
  box.onpointerleave = box.onblur = hide;
  box.onkeydown = e => {
    if (e.key === "Escape") return hide();
    if (!["ArrowRight","ArrowLeft"].includes(e.key)) return;
    e.preventDefault();
    inspect(focused+(e.key==="ArrowRight"?1:-1));
  };
}
new ResizeObserver(drawChart).observe($("series"));
async function boot() {
  lock(true);
  api("status").then(s => {
    put("engine",s.device+" · "+s.model+(s.available ? "" : " · Model unavailable"));
    if (s.available) {
      const backend = s.device.includes("MPS") ? "MPS" : s.device.split(" · ")[0];
      put("backend-name",backend);
      $("backend").title = s.device;
      $("backend").hidden = false;
    }
    put("refresh-mode",s.auto_refresh
      ? "The app checks for a new completed week at startup and while running. "
      : "Automatic refresh is off. Analyze the game again to include newly completed weeks. ");
  }).catch(() => {});
  try {
    const saved = await library();
    if (saved.length) {
      const requested = new URLSearchParams(location.search).get("appid");
      const selected = saved.find(game => String(game.appid) === requested) || saved[0];
      await load(selected.appid);
    }
  } catch (e) {
    error(e.message);
  } finally {
    lock(false);
    if (!report) {
      $("welcome").hidden = $("starter").hidden = false;
      showStandaloneLab();
    }
  }
}
