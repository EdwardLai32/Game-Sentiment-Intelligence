"use strict";

// All dashboard rates remain fractions until display. No model state is mutated here.
const GsiMetrics = (() => {
  const week = 7 * 86400000;
  const shift = (day,n) => new Date(Date.parse(day)+week*n).toISOString().slice(0,10);
  const sum = (rows, fn) => rows.reduce((s,r) => s+fn(r), 0);
  const mean = (rows, fn) => rows.length ? sum(rows,fn)/rows.length : null;
  const byDate = (a,b) => a.start.localeCompare(b.start);
  function counts(row,key) {
    if (!row) return null;
    const [n,d] = key==="mixed" ? [row.hidden,row.recommended] :
      [key==="negative" ? row.negative_count : row.recommended,row.n];
    return Number.isInteger(n) && Number.isInteger(d) && n>=0 && d>0 && n<=d
      ? {count:n,base:d,value:n/d} : null;
  }
  function align(a,b,key) {
    const other = new Map(b.weekly.map(w=>[w.start,w]));
    const pairs = [];
    for (const left of a.weekly) {
      const right = other.get(left.start);
      const av = counts(left,key), bv = counts(right,key);
      if (av && bv) pairs.push({start:left.start, av, bv, left, right});
    }
    if (!pairs.length) return null;
    pairs.sort(byDate);
    const first = pairs[0].start, last = pairs.at(-1).start;
    const indexed = new Map(pairs.map(w=>[w.start,w]));
    const timeline = Array.from({length:1+(Date.parse(last)-Date.parse(first))/week},(_,i)=>{
      const start = shift(first,i), pair = indexed.get(start);
      return {start,rate:pair?.av.value,predicted:pair?.bv.value,counts:pair && [pair.av,pair.bv]};
    });
    const names = new Set(pairs.flatMap(r=>[...Object.keys(r.left.aspects),...Object.keys(r.right.aspects)]));
    const complaints = Array.from(names,topic=>{
      const get = row=>(row.aspects[topic] || 0)/row.n;
      return {topic,a:mean(pairs,r=>get(r.left)),b:mean(pairs,r=>get(r.right))};
    }).sort((x,y)=>Math.abs(y.a-y.b)-Math.abs(x.a-x.b));
    return {first,last,pairs,timeline,complaints,
      a:mean(pairs,r=>r.av.value),b:mean(pairs,r=>r.bv.value),
      nA:sum(pairs,r=>r.av.base),nB:sum(pairs,r=>r.bv.base)};
  }
  function calendar(report) {
    const weeks = new Map(report.weekly.map(w=>[w.start,w]));
    const last = report.forecast.target_start || shift(report.weekly.at(-1).start,1);
    const n = report.weeks_requested;
    return Array.from({length:n},(_,i)=>{
      const start=shift(last,i-n);
      return weeks.get(start) || {start,n:0};
    });
  }
  function windowStats(records) {
    const count=sum(records,x=>x?.count || 0);
    const n=sum(records,x=>x?.n || 0);
    return {count,n,rate:n ? count/n : null};
  }
  function trends(report,span,end) {
    const weekly = calendar(report);
    const weeks=weekly.slice(end-2*span+1,end+1);
    const topics=new Set(report.weekly.flatMap(w=>Object.keys(w.aspects)));
    const rows=Array.from(topics,topic=>{
      const values=weeks.map(w=>{
        if (!w.n) return null;
        const count=w.aspects[topic] || 0;
        return {count,n:w.n,rate:count/w.n};
      });
      const before=windowStats(values.slice(0,span)), after=windowStats(values.slice(span));
      const gap=before.n && after.n ? after.rate-before.rate : null;
      return {topic,values,before,after,gap};
    }).sort((a,b)=>b.after.count-a.after.count || b.before.count-a.before.count ||
      a.topic.localeCompare(b.topic));
    const missing=weeks.filter(w=>!w.n).length;
    const peak=rows.reduce((v,row)=>Math.max(v,...row.values.map(x=>x?.rate || 0)),0);
    return {weeks,missing,rows,peak};
  }
  function replay(history,index) {
    if (!history.length) return null;
    const row=history[index], through=history.slice(0,index+1);
    const scores=["baseline","text","adaptive"].map(key=>({
      key,value:row[key],error:Math.abs(row[key]-row.actual),
      running:mean(through,r=>Math.abs(r[key]-r.actual))
    }));
    return {row,scores};
  }
  function biggestMiss(history) {
    const error = i=>Math.abs(history[i].actual-history[i].adaptive);
    return history.reduce((worst,_,i)=>error(i)>error(worst) ? i : worst,0);
  }
  return {align,calendar,trends,replay,biggestMiss};
})();
if (typeof module==="object" && module.exports) module.exports=GsiMetrics;
