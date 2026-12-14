"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {align, calendar, trends, replay, biggestMiss} = require("../static/metrics.js");

const report = (...weekly)=>({weekly,weeks_requested:4,forecast:{target_start:"2026-01-12"}});
const day = ["2025-12-15","2025-12-22","2025-12-29","2026-01-05"];
function week(i,n,recommended,servers=0,hidden=0,negative_count=0) {
  return {start:day[i],n,recommended,hidden,negative_count,
    aspects:servers ? {Servers:servers} : {}};
}

test("Compare shared UTC weeks equally and preserve gaps even across a year boundary",()=>{
  const a=report(week(3,10,0,1),week(1,10,10),week(0,100,100,20));
  const b=report(week(0,100,25),week(2,80,80),week(3,100,75));
  const result=align(a,b,"up");
  assert.deepEqual(result.pairs.map(w=>w.start),[day[0],day[3]]);
  assert.deepEqual(result.timeline.map(w=>w.rate),[1,undefined,undefined,0]);
  assert.equal(result.a,.5);
  assert.equal(result.b,.5);
  assert.equal(result.nA,110);
  assert.equal(result.nB,200);
  assert.ok(Math.abs(result.complaints[0].a-.15)<1e-10);
  assert.equal(result.complaints[0].b,0);
  assert.equal(align(a,report(week(2,10,5)),"up"),null);
});

test("Negative tone among recommendations needs thumbs-up votes on both sides",()=>{
  const a=report(week(0,20,0),week(1,20,5,0,2,7));
  const b=report(week(0,10,5),week(1,10,4,0,1,3));
  const mixed=align(a,b,"mixed");
  assert.equal(mixed.a,.4);
  assert.equal(mixed.b,.25);
  assert.equal(mixed.pairs.length,1);
  assert.equal(mixed.nA,5);
  assert.equal(align(a,b,"negative").a,.175);
  assert.equal(align(a,report(week(0,10,2)),"mixed"),null);
});

test("Topic change pools counts in adjacent windows with missing and zero weeks",()=>{
  const a=report(week(0,10,5,3),week(1,90,80),week(3,5,2,1));
  assert.deepEqual(calendar(a).map(w=>w.start),day);
  const {rows:[row],missing}=trends(a,2,3);
  assert.equal(missing,1);
  assert.equal(row.values[1].rate,0);
  assert.equal(row.values[2],null);
  assert.equal(row.before.rate,.03);
  assert.equal(row.after.rate,.2);
  assert.ok(Math.abs(row.gap-.17)<1e-10);
  assert.equal(trends(a,1,3).rows[0].gap,null);
  assert.equal(trends(a,1,1).rows[0].gap,-.3);
  assert.equal(trends(report(),2,3).missing,4);
});

test("Replay excludes later outcomes and identifies the largest adaptive miss",()=>{
  const history=[{actual:.25,baseline:.5,text:.25,adaptive:.5},
    {actual:.75,baseline:.75,text:.5,adaptive:.75},
    {actual:1,baseline:0,text:1,adaptive:0}];
  assert.deepEqual(replay(history,1),replay(history.slice(0,2),1));
  assert.equal(replay(history,1).scores[2].running,.125);
  assert.equal(replay(history,1).scores[2].error,0);
  assert.equal(biggestMiss(history),2);
  assert.equal(replay([],0),null);
});

test("Fixed pilot reproduces the CS2 versus Dota 2 example",()=>{
  const pilot=require("../examples/pilot.json");
  const byId = id=>pilot.find(g=>g.appid===id);
  const a=byId(730), b=byId(570);
  const before=JSON.stringify(pilot);
  const comparison=align(a,b,"up");
  assert.equal(comparison.pairs.length,16);
  assert.equal(comparison.nA,1280);
  assert.ok(Math.abs((comparison.a-comparison.b)*100-1.25)<1e-9);
  assert.equal(comparison.complaints[0].topic,"Fair play");
  assert.equal(JSON.stringify(pilot),before);
});
