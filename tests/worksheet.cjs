"use strict";
const assert = require("node:assert/strict");
const nodes = new Map();
const node = () => ({
  value: "", selectedIndex: 0, checked: false, hidden: false,
  append() {}, focus() {}, scrollIntoView() {}, setAttribute() {}, removeAttribute() {},
  pause() {}, play() { return Promise.resolve() }
});
const document = {
  getElementById(id) { if (!nodes.has(id)) nodes.set(id, node()); return nodes.get(id) },
  createElement: node, addEventListener() {}
};
const window = { addEventListener() {} };
let allowReplace = true;
const confirm = () => allowReplace;
/* PROGRAMME */
(async () => {
  const blank = collect();
  validateDraft(blank);
  assert.deepEqual(blank.decisions, {});
  a.currentTime=75.9;
  el("markTime").onclick();
  el("markTime").onclick();
  assert.equal(a.currentTime,75.9);
  assert.deepEqual(collect().unresolved,["[1:15] Revisit this moment"]);
  assert.deepEqual(collect().decisions,{});
  el("notes").value="";
  el("notes").oninput();
  buttons.w1.onclick();
  el("yes").onclick();
  assert.deepEqual(collect().decisions, {});
  el("reason").value = " Final T needs checking ";
  el("reason").oninput();
  el("next").onclick();
  const draft = collect();
  assert.equal(draft.reasons.w1, "Final T needs checking");
  assert.deepEqual(draft.decisions, {});
  const saved = JSON.stringify(draft);
  const restore = async text => el("resume").onchange({target:{files:[{text:async()=>text}]}});
  el("reason").value = "Not saved";
  el("reason").oninput();
  allowReplace = false;
  await restore(saved);
  assert.equal(collect().reasons.w2, "Not saved");
  allowReplace = true;
  await restore(saved);
  assert.equal(collect().reasons.w2, undefined);
  el("flagged").onclick();
  assert.equal(el("reason").value, "Final T needs checking");
  el("no").onclick();
  assert.equal(collect().decisions.w1, "needs correction");
  const before = JSON.stringify(collect());
  for (const mutate of [
    d => d.sheet="other", d => d.whole_session="yes", d => d.scores[dimensions[0]]=8,
    d => d.reasons.unknown="x", d => d.decisions.w99="acceptable",d => d.decisions.w2=null,
    d => d.reasons.w1=["a"], d => d.listening.independent_human=1,d => d.unresolved=[false],
    d => d.listening.dimensions[Object.keys(rating)[0]].score=-1,
    d => d.listening.dimensions[Object.keys(rating)[0]].evidence={},
    d => d.listening.dimensions=null, d => d.decisions.c1="acceptable",
    d => { d.decisions.w1="heard as scripted";delete d.reasons.w1 }
  ]) {
    const d=JSON.parse(saved);mutate(d);await restore(JSON.stringify(d));
    assert.match(el("error").textContent,/Unable to load/);
    assert.equal(JSON.stringify(collect()),before);
  }
  await restore(saved);
  assert.equal(el("error").textContent,"");
  el("check").onclick();
  assert.match(el("report").textContent,/3 unchecked/);
  process.stdout.write(JSON.stringify(blank));
})().catch(error=>{console.error(error);process.exitCode=1});
