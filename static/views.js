"use strict";

// A report is immutable in these views. The only model request is the optional review test.
const pages = [...$("nav").querySelectorAll("[role=tab]")];
let activePage="overview", compareEpoch=0, match=null, labEpoch=0;
const namesForModels=["Ratings only","Ratings + text","Adaptive blend"];
const dateOfWeek = day => dates(day,day);
const valueOption = (label,value) => new Option(label,String(value));

function setLocation(push=false) {
  const url = new URL(location.href);
  url.searchParams.set("appid",report.appid);
  if (activePage==="compare" && $("opponent").value) url.searchParams.set("against",$("opponent").value);
  else url.searchParams.delete("against");
  url.hash = activePage;
  if (push && url.href!==location.href) history.pushState(null,"",url);
  else history.replaceState(null,"",url);
}
function switchTab(id,push=false) {
  if (!report) return;
  activePage = pages.some(el=>el.getAttribute("aria-controls")===id) ? id : "overview";
  for (const tab of pages) {
    const target = tab.getAttribute("aria-controls"), current = target===activePage;
    tab.setAttribute("aria-selected",String(current));
    tab.tabIndex = current ? 0 : -1;
    $(target).hidden = !current;
  }
  if (activePage==="compare") openCompare();
  else compareEpoch++;
  if (activePage==="overview") drawChart();
  if (activePage==="trends") showTrends();
  setLocation(push);
}
pages.forEach((button,i)=>{
  const activate = ()=>switchTab(button.getAttribute("aria-controls"),true);
  button.onclick = activate;
  button.onkeydown = e=>{
    const target = {ArrowRight:i+1,ArrowLeft:i-1,Home:0,End:pages.length-1}[e.key];
    if (!Number.isInteger(target)) return;
    e.preventDefault();
    const next = pages[(pages.length+target)%pages.length];
    next.focus();
    next.click();
  };
});
document.querySelector(".brand").onclick = e=>{
  e.preventDefault();
  if (report) switchTab("overview",true);
  window.scrollTo(0,0);
};
$("jump-trends").onclick = ()=>{
  switchTab("trends",true);
  $("tab-trends").focus();
  $("nav").scrollIntoView({block:"start"});
};
window.addEventListener("popstate",()=>{
  if (!report || busy) return;
  const appid = Number(new URLSearchParams(location.search).get("appid"));
  if (appid && appid!==report.appid) openReport(appid);
  else {
    $("opponent").replaceChildren();
    switchTab(location.hash.slice(1));
  }
});
function showStandaloneLab() {
  $("standalone").append($("lab-panel"));
  $("standalone").hidden=false;
  if (location.hash==="#reviews") $("lab-panel").scrollIntoView();
}
function resetViews(data) {
  $("reviews").prepend($("lab-panel"));
  $("standalone").hidden=true;
  $("opponent").replaceChildren();
  match=null;
  prepareTrends(data);
  prepareReplay(data);
  switchTab(location.hash.slice(1));
}

// Only matching Mondays with defined rates enter either average.
async function openCompare() {
  const epoch=++compareEpoch;
  const applicable = ()=>epoch===compareEpoch && activePage==="compare";
  const select=$("opponent");
  const requested = select.value || new URLSearchParams(location.search).get("against");
  match=null;
  $("compare-results").hidden=$("compare-topics").hidden=true;
  $("compare-message").hidden=false;
  put("compare-message","Loading saved games…");
  try {
    const others=(await api("reports")).filter(g=>g.appid!==report.appid);
    if (!applicable()) return;
    select.replaceChildren(...others.map(g=>valueOption(g.name,g.appid)));
    select.disabled=$("measure").disabled=!others.length;
    if (!others.length) {
      select.append(valueOption("No other games",""));
      put("compare-message","Analyze a second game to compare the two saved reports.");
      setLocation();
      return;
    }
    if (others.some(g=>String(g.appid)===requested)) select.value=requested;
    setLocation();
    const partner=await api("report/"+select.value);
    if (!applicable()) return;
    match=partner;
    showMatch();
  } catch (err) {
    if (applicable()) put("compare-message",err.message+" Reopen this tab to retry.");
  }
}
$("opponent").onchange=openCompare;
$("measure").onchange=()=>{if(match)showMatch();};
let plot=null;
function drawComparison() {
  if (match && plot && !$("compare-results").hidden) {
    plotTimeline($("comparison-series"),$("comparison-chart"),$("comparison-tip"),plot.timeline,[report.name,match.name]);
  }
}
new ResizeObserver(drawComparison).observe($("comparison-series"));
function showMatch() {
  const metric=$("measure").value;
  plot=GsiMetrics.align(report,match,metric);
  $("compare-results").hidden=!plot;
  $("compare-message").hidden=!!plot;
  $("compare-topics").hidden=true;
  if (!plot) {
    put("compare-message","No shared weeks have enough data for this measure. Try a different measure, game or longer sample.");
    return;
  }
  const summary=$("compare-summary");
  summary.replaceChildren();
  for(const [name,frac,n] of [[report.name,plot.a,plot.nA],[match.name,plot.b,plot.nB]]) {
    const box=element("div");
    box.append(element("div",name,"line-name"),element("strong",pct(frac)),
      element("span",num(n)+(metric==="mixed"?" thumbs-up reviews":" reviews"),"aside"));
    summary.append(box);
  }
  const diff=element("div");
  diff.append(element("div","Average gap","aside"),element("strong",signedPoints(plot.a-plot.b)),
    element("span","First game minus second","aside"));
  summary.append(diff);
  const used=plot.pairs.length;
  put("compare-dates",dates(plot.first,plot.last)+" UTC · "+used+" shared "+(used===1?"week":"weeks"));
  const unavailable=report.weekly.length+match.weekly.length-2*used;
  const notes=["Each shared week counts equally. The totals show how many "+
    (metric==="mixed" ? "thumbs-up reviews" : "reviews")+" contributed."];
  if (metric==="mixed") notes.push("A review counts if the overall text or a topic clause scored at least 55% negative.");
  if (metric==="negative") notes.push("This counts reviews whose highest overall score was negative.");
  notes.push("Gaps are in percentage points (pp).");
  if (unavailable) notes.push("Weeks without a rate for both games are excluded.");
  if (report.per_week!==match.per_week) notes.push("These reports used different weekly caps.");
  if (Math.min(...plot.pairs.flatMap(p=>[p.av.base,p.bv.base]))<10) notes.push("At least one weekly rate is based on fewer than ten reviews.");
  put("compare-notes",notes.join(" "));
  drawComparison();
  $("compare-topics").hidden=!plot.complaints.length;
  const holder=$("topic-match");
  holder.replaceChildren();
  const max=Math.max(...plot.complaints.map(c=>Math.max(c.a,c.b)));
  for (const item of plot.complaints) {
    const row=element("div",null,"match-row");
    row.append(element("strong",item.topic));
    const rates=element("div");
    for(const [name,v] of [[report.name,item.a],[match.name,item.b]]) {
      const track=element("div",null,"rate-track"), fill=element("div");
      fill.style.width=(max?100*v/max:0)+"%";
      track.append(fill);
      const line=element("div",null,"match-rate");
      line.append(element("span",name,"sr"),track,element("span",pct(v)));
      rates.append(line);
    }
    row.append(rates,element("span",signedPoints(item.a-item.b),"aside"));
    holder.append(row);
  }
  const legend=element("div",null,"match-legend");
  legend.append(element("span",report.name),element("span",match.name));
  holder.prepend(legend);
  holder.append(element("p","The top bar represents the first game. Topic rates use all sampled reviews in the shared weeks, with equal weight per week. "+(max?"The scale runs from 0% to "+pct(max)+".":"No topic complaints were detected."),"aside"));
}
$("download-weeks").onclick=()=>{
  if (!plot || !match) return;
  const metric=$("measure").value;
  // All fields are dates, controlled names, IDs or numeric data, never review text.
  const records=[["week_start_utc","measure","game_a_id","a_count","a_base","a_rate","game_b_id","b_count","b_base","b_rate","gap_pp"]];
  for(const p of plot.pairs) records.push([p.start,metric,report.appid,p.av.count,p.av.base,p.av.value,
    match.appid,p.bv.count,p.bv.base,p.bv.value,Number((100*(p.av.value-p.bv.value)).toFixed(8))]);
  const a=element("a");
  a.href=URL.createObjectURL(new Blob([records.map(r=>r.join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}));
  a.download="steam-"+report.appid+"-vs-"+match.appid+"-"+metric+".csv";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};

// Topic rates use consecutive calendar windows. Unobserved weeks have no cells to count.
let selectedCell;
function prepareTrends(data) {
  const span=$("trend-period");
  const widths=[1,2,4,8].filter(n=>2*n<=data.weeks_requested);
  span.replaceChildren(...widths.map(n=>valueOption(n+(n===1?" week":" weeks"),n)));
  span.value=String(widths.includes(4)?4:widths.at(-1));
  selectedCell=null;
  endWeeks(data);
}
function endWeeks(data) {
  const series=GsiMetrics.calendar(data), selector=$("trend-end");
  const previous=selector.value;
  const allowed=series.slice(2*Number($("trend-period").value)-1).reverse();
  selector.replaceChildren(...allowed.map(w=>valueOption(date(w.start,true),w.start)));
  if (selectedCell && allowed.some(w=>w.start===previous)) selector.value=previous;
}
$("trend-period").onchange=()=>{endWeeks(report);selectedCell=null;showTrends();};
$("trend-end").onchange=()=>{selectedCell=null;showTrends();};
function showTrends() {
  const span=Number($("trend-period").value);
  const end=GsiMetrics.calendar(report).findIndex(w=>w.start===$("trend-end").value);
  const {weeks,missing,rows,peak}=GsiMetrics.trends(report,span,end);
  const root=$("heatmap");
  const insight=$("trend-summary");
  const detail=$("trend-inspector");
  const legend=$("heat-key");
  root.replaceChildren();insight.replaceChildren();detail.replaceChildren();legend.replaceChildren();
  put("trend-periods",dates(weeks[0].start,weeks[span-1].start)+"  →  "+dates(weeks[span].start,weeks.at(-1).start)+" UTC");
  const present=rows.filter(r=>r.before.count || r.after.count);
  if (!present.length) {
    put("trend-note",missing===weeks.length ? "No reviews were sampled in these weeks. Try another period."
      : "No complaints matched a tracked topic in the sampled weeks. Try another period.");
    return;
  }
  const valid=present.filter(r=>Number.isFinite(r.gap));
  const top=valid.filter(r=>r.gap>0).sort((a,b)=>b.gap-a.gap)[0];
  const drop=valid.filter(r=>r.gap<0).sort((a,b)=>a.gap-b.gap)[0];
  for(const [label,item] of [["Biggest increase",top],["Biggest decrease",drop]]) {
    if(!item)continue;
    const line=element("div");
    const tied=valid.filter(r=>Math.abs(r.gap-item.gap)<1e-12).map(r=>r.topic);
    line.append(element("span",label,"aside"),element("strong",tied.join(", ")),
      element("span",signedPoints(item.gap),item.gap>0?"up":"down"));
    insight.append(line);
  }
  const table=element("div",null,"trend-table");
  const size=Math.ceil(100*Math.max(.01,peak))/100;
  const heatLabels=element("div",null,"heat-labels");
  for (const pos of [0,span]) {
    const band=element("div",null,"heat-band");
    const days=weeks.slice(pos,pos+span);
    if (span<=4) {
      for (const w of days) band.append(element("span",date(w.start)));
    } else {
      band.append(element("span",date(days[0].start)+" – "+date(days.at(-1).start)));
    }
    heatLabels.append(band);
  }
  const head=element("div",null,"heat-row heat-head");
  head.append(element("span","Topic"),heatLabels,element("span","Earlier"),element("span","Later"),element("span","Change"));
  table.append(head);
  function inspect(topic,i,button) {
    selectedCell={name:topic.topic,day:weeks[i].start};
    for (const el of root.querySelectorAll("[aria-pressed=true]")) el.setAttribute("aria-pressed","false");
    button.setAttribute("aria-pressed","true");
    const v=topic.values[i];
    const text=v?num(v.count)+" of "+num(v.n)+" reviews ("+pct(v.rate)+")":"No sample";
    const extra=[topic.before,topic.after].map(x=>x.n ? num(x.count)+"/"+num(x.n) : "no data");
    detail.replaceChildren(element("strong",topic.topic+" · "+dateOfWeek(weeks[i].start)),
      element("span",text),element("span","Window totals · "+extra.join(" → "),"aside"));
  }
  let initial, remembered;
  for(const row of present) {
    const line=element("div",null,"heat-row");
    const strip=element("div",null,"strip");
    const label=element("span",row.topic);
    const activity=element("div",null,"heat-activity");
    for(const k of [0,1]) {
      const cells=element("div",null,"heat-band");
      for(let i=k*span;i<(k+1)*span;i++) {
        const v=row.values[i], cell=element("button",null,v?"heat-cell":"heat-cell absent");
        const description=row.topic+", week of "+date(weeks[i].start,true)+", "+(v?pct(v.rate):"no data");
        cell.type="button";
        cell.title=description;
        cell.setAttribute("aria-label",description);
        cell.setAttribute("aria-pressed","false");
        if (v) cell.style.setProperty("--heat",String(v.rate?0.17+0.83*v.rate/size:0));
        cell.onclick=()=>inspect(row,i,cell);
        cell.onfocus=cell.onclick;
        cell.onkeydown=e=>{
          if (!["ArrowLeft","ArrowRight"].includes(e.key)) return;
          e.preventDefault();
          const all=activity.querySelectorAll("button");
          all[Math.max(0,Math.min(all.length-1,i+(e.key==="ArrowLeft"?-1:1)))].focus();
        };
        if (selectedCell?.name===row.topic && selectedCell.day===weeks[i].start) remembered=cell;
        if ((!initial && v) || (row===present[0] && v)) initial=cell;
        cells.append(cell);
      }
      activity.append(cells);
    }
    strip.append(activity);
    line.append(label,strip,element("span",pct(row.before.rate)),element("span",pct(row.after.rate)),
      element("span",signedPoints(row.gap),row.gap>0?"up":row.gap<0?"down":""));
    table.append(line);
  }
  root.append(table);
  (remembered||initial)?.click();
  const notes=["Each cell is one week starting Monday. Select a cell for exact counts."];
  if (missing) notes.push(missing+" unsampled "+(missing===1?"week is":"weeks are")+" hatched and excluded.");
  if (weeks.some(w=>w.n && w.n<10)) notes.push("Some weeks have fewer than ten reviews.");
  put("trend-note",notes.join(" "));
  legend.append("0%",element("span"),pct(size));
}

// This slider reads only the saved historical predictions. No fitting or writes occur.
function prepareReplay(data) {
  const history=data.forecast.history;
  const slider=$("replay-range");
  $("replay-empty").hidden=!!history.length;
  $("replay-body").hidden=!history.length;
  put("replay-count","");
  if (!history.length) return;
  slider.max=String(history.length);
  slider.value=slider.max;
  $("replay-limits").replaceChildren(element("span",date(history[0].start,true)),element("span",date(history.at(-1).start,true)));
  showReplay();
}
function showReplay() {
  const history=report.forecast.history, slider=$("replay-range"), i=Number(slider.value)-1;
  const {row,scores}=GsiMetrics.replay(history,i);
  $("previous-step").disabled=i===0;
  $("next-step").disabled=i===history.length-1;
  $("worst-step").disabled=history.length===1;
  slider.disabled=history.length===1;
  put("replay-week",dateOfWeek(row.start));
  slider.setAttribute("aria-valuetext",dateOfWeek(row.start));
  put("replay-count","Scored week "+(i+1)+" of "+history.length);
  put("replay-actual",pct(row.actual));
  const w=report.weekly.find(w=>w.start===row.start);
  put("replay-detail",w?num(w.recommended)+" of "+num(w.n)+" sampled reviews":"Observed share of positive reviews");
  const table=element("table");
  const head=table.createTHead().insertRow();
  for (const name of ["Method","Forecast","Miss","Running MAE"]) head.append(element("th",name));
  const body=table.createTBody();
  scores.forEach((s,k)=>{
    const tr=body.insertRow();
    tr.append(element("th",namesForModels[k]),element("td",pct(s.value)),element("td",points(s.error)),element("td",points(s.running)));
  });
  $("replay-scores").replaceChildren(table);
  const high=row.adaptive>row.actual;
  const err=scores[2].error;
  const result=err<.00005?"matched the observed rate to two decimal places":
    "was "+points(err)+(high?" too high":" too low");
  put("replay-verdict","The adaptive forecast "+result+". Text weight for this prediction was "+pct(row.text_weight ?? 0)+".");
}
$("replay-range").oninput=showReplay;
$("previous-step").onclick=()=>{$("replay-range").stepDown();showReplay();};
$("next-step").onclick=()=>{$("replay-range").stepUp();showReplay();};
$("worst-step").onclick=()=>{
  $("replay-range").value=String(1+GsiMetrics.biggestMiss(report.forecast.history));
  showReplay();
};

// Keep scratch text in the input and the local model request, never in URL or storage.
const prompts={
  mixed:"I love the story and the controls, but the servers keep disconnecting and matchmaking is terrible.",
  positive:"The controls are smooth, the story is fantastic and I loved every minute.",
  negative:"The update broke matchmaking. The game crashes every time I join a server."
};
const labInput=$("lab-text");
function clearLab() {
  labEpoch++;
  $("lab-result").hidden=$("lab-clauses").hidden=true;
  $("lab-clauses").replaceChildren();
  $("lab-message").hidden=false;
  put("lab-message","Score your text to compare the overall tone with specific complaints. An example fills the box without running the model.");
  put("lab-count",num(labInput.value.length)+" / 2,400");
  $("inspect").disabled=!labInput.value.trim();
}
labInput.oninput=clearLab;
$("lab-clear").onclick=()=>{labInput.value="";clearLab();labInput.focus();};
for (const b of document.querySelectorAll("[data-sample]")) {
  b.onclick=()=>{labInput.value=prompts[b.dataset.sample];clearLab();labInput.focus();};
}
$("inspect-form").onsubmit=async e=>{
  e.preventDefault();
  if (!labInput.value.trim()) return;
  clearLab();
  const epoch=labEpoch;
  $("inspect").disabled=true;
  put("lab-message","Scoring on this device… The first request can take longer while the model loads.");
  try {
    const result=await api("inspect",{text:labInput.value},180000);
    if (epoch!==labEpoch) return;
    $("lab-message").hidden=true;
    $("lab-result").hidden=false;
    put("lab-label",result.label[0].toUpperCase()+result.label.slice(1)+" tone");
    put("lab-model",result.model);
    $("lab-scores").replaceChildren();
    for (const key of ["positive","neutral","negative"]) {
      const row=element("div",null,"lab-score "+key);
      const rail=element("div",null,"rate-track"), fill=element("div");
      fill.style.width=(100*result.scores[key])+"%";
      rail.append(fill);
      row.append(element("span",key),rail,element("strong",pct(result.scores[key])));
      $("lab-scores").append(row);
    }
    const explanation=result.topics.length ? "Negative topic matches · "+result.topics.join(", ")
      : result.flagged ? "The overall score crossed the negative threshold. No specific complaint topic matched."
      : "No complaint crossed the negative threshold.";
    put("lab-answer",explanation);
    put("lab-device",result.device+" · "+pct(result.threshold)+" negative threshold");
    const container=$("lab-clauses");
    container.hidden=false;
    container.append(element("h3","Topic matches"));
    if (!result.clauses.length) container.append(element("p","No tracked topic keywords matched. The overall score still uses the review text."));
    for (const c of result.clauses) {
      const row=element("div",null,"clause-row");
      row.append(element("strong",c.topics.join(", ")),element("p",c.text),
        element("span",pct(c.negative)+" negative",c.flagged?"up":"aside"));
      container.append(row);
    }
    if (result.omitted) container.append(element("p",num(result.omitted)+" additional matching clauses omitted."));
  } catch(err) {
    if(epoch===labEpoch) put("lab-message",err.message);
  } finally {
    if (epoch===labEpoch) $("inspect").disabled=false;
  }
};
clearLab();
boot();
