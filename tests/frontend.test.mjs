import test from 'node:test';
import assert from 'node:assert/strict';
import * as core from '../assets/core.mjs';

test('real HTML contains all region options and no attributes on closing tags', async () => {
  const {readFile} = await import('node:fs/promises');
  const markup = await readFile(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(markup, /<option\s+value="taiwan">臺灣<\/option>/);
  assert.doesNotMatch(markup, /<\/[a-z][a-z0-9-]*\s+[^>\s]/i);
});

test('safeURL only permits absolute HTTP and HTTPS URLs', () => {
  assert.equal(typeof core.safeURL, 'function');
  assert.equal(core.safeURL('https://example.org/a'), 'https://example.org/a');
  assert.equal(core.safeURL('http://example.org'), 'http://example.org/');
  for (const url of ['javascript:alert(1)', 'data:text/html,x', '//example.org', '/a', '', null, 'ftp://example.org', 'https://user:password@example.org']) assert.equal(core.safeURL(url), null);
});

test('eventStatus uses event timezone and inclusive local end dates; unknown dates stay unknown', () => {
  const now = new Date('2026-12-01T03:00:00Z');
  const e = {start_date:'2026-11-30', end_date:'2026-11-30', timezone:'Pacific/Honolulu'};
  assert.equal(core.eventStatus(e, now), 'ongoing');
  assert.equal(core.eventStatus({...e, timezone:'Asia/Taipei'}, now), 'ended');
  assert.equal(core.eventStatus({...e, start_date:'2026-12-02',end_date:'2026-12-03'}, now), 'upcoming');
  assert.equal(core.eventStatus({...e, start_date:null}, now), 'unknown');
  assert.equal(core.eventStatus({...e, start_date:'2026-02-30'}, now), 'unknown');
  assert.equal(core.eventStatus({...e, timezone:'Not/AZone'}, now), 'unknown');
  assert.equal(core.eventStatus({...e, start_date:'2026-12-05'}, now), 'unknown');
});

test('filter validation reports invalid and reversed date ranges without erasing input', () => {
  assert.match(core.validateFilters({from:'2026-02-30'}), /有效/);
  assert.match(core.validateFilters({from:'2026-12-10',to:'2026-12-01'}), /不得晚於/);
  assert.equal(core.validateFilters({from:'2026-12-01',to:'2026-12-10'}), '');
  assert.match(core.validateFilters({month:'2026-13'}), /月份/);
});

const NOW = new Date('2026-12-01T03:00:00Z');
const base = {id:'a',source_id:'s',title:'照護 Care',title_original:'Care Expo',start_date:'2026-12-30',end_date:'2027-01-03',timezone:'Asia/Taipei',country:'臺灣',country_code:'TW',city:'臺北',venue:'展館',topics:['輔具'],summary:'福祉',organizer:'主辦',last_verified_at:'2026-12-01T00:00:00Z'};
const fixtures = [base,{...base,id:'b',title:'Remote',country:'德國',country_code:'DE',city:'Düsseldorf',topics:['遠距醫療'],start_date:'2026-12-01',end_date:'2026-12-02'}, {...base,id:'c',start_date:'2026-11-01',end_date:'2026-11-02'}, {...base,id:'d',start_date:null,end_date:null}];
test('filters combine search, OR multi-topics, region, country, city, status and inclusive date overlap', () => {
  const ids = filters => core.filterEvents(fixtures,filters,NOW).events.map(e=>e.id);
  assert.deepEqual(ids({}), ['b','a','d']);
  assert.deepEqual(ids({month:'2027-01'}), ['a']);
  assert.deepEqual(ids({from:'2027-01-03',to:'2027-01-03'}), ['a']);
  assert.deepEqual(ids({from:'2027-01-04'}), []);
  assert.deepEqual(ids({topics:['智慧醫療','遠距醫療']}), ['b']);
  assert.deepEqual(ids({q:'CARE EXPO',region:'taiwan',country:'TW',city:'臺北'}), ['a','d']);
  assert.deepEqual(ids({region:'overseas',status:'ongoing'}), ['b']);
  assert.deepEqual(ids({status:'ended'}), ['c']);
  assert.deepEqual(ids({status:'unknown'}), ['d']);
  assert.deepEqual(ids({status:'all',sort:'date-desc'}), ['a','b','c','d']);
  assert.deepEqual(ids({q:'not-found'}), []);
  assert.match(core.filterEvents(fixtures,{from:'bad'},NOW).error,/有效/);
  assert.deepEqual(ids({from:'bad'}), []);
  assert.deepEqual(fixtures.map(e=>e.id), ['a','b','c','d']);
});

test('facets derive country/city and every overlapping month from actual events', () => {
  const facets = core.getFacets(fixtures);
  assert.deepEqual(facets.months,['2026-11','2026-12','2027-01']);
  assert.deepEqual(facets.countries.map(c=>c.code).sort(),['DE','TW']);
  assert.deepEqual(core.getFacets(fixtures,'DE').cities,['Düsseldorf']);
  assert.deepEqual(core.getFacets([]), {countries:[],cities:[],months:[]});
});

test('freshness never mistakes generated or attempt timestamps for a successful update', () => {
  const fresh = '2026-12-01T00:00:00Z';
  const old = '2026-11-27T00:00:00Z';
  assert.equal(core.isStale(fresh,NOW), false);
  assert.equal(core.isStale('2026-11-29T03:00:00Z',NOW), false);
  assert.equal(core.isStale('2026-11-29T02:59:59Z',NOW), true);
  assert.equal(core.isStale(null,NOW), true);
  const data={last_success_at:old,last_full_success_at:old,generated_at:fresh,sources:[{status:'error',last_attempt_at:fresh,last_success_at:old},{status:'ok',last_success_at:old}]};
  assert.deepEqual(core.dataHealth(data,NOW),{stale:true,failed:1,total:2,successful:1,neverSucceeded:false});
  assert.equal(core.dataHealth({...data,last_success_at:null},NOW).neverSucceeded,true);
  assert.equal(core.dataHealth({...data,last_success_at:fresh},NOW).stale,false);
});

test('loadEvents fetches a relative no-store resource and rejects broken responses with Chinese messages', async () => {
  const data={schema_version:1,generated_at:'2026-12-01T00:00:00Z',timezone:'Asia/Taipei',last_success_at:null,last_full_success_at:null,events:fixtures,sources:[{id:'s',status:'ok'}]};
  const calls=[];
  const fetcher=async (...args)=>{calls.push(args);return {ok:true,json:async()=>data};};
  assert.deepEqual(await core.loadEvents(fetcher),data);
  assert.equal(calls[0][0],'./data/events.json');
  assert.equal(calls[0][1].cache,'no-store');
  assert.ok(calls[0][1].signal);
  await assert.rejects(core.loadEvents(async()=>({ok:false})),/無法讀取/);
  await assert.rejects(core.loadEvents(async()=>{throw new Error('network');}),/無法讀取/);
  for(const bad of [{}, {...data,schema_version:2}, {...data,events:[null]}, {...data,events:[{...base,topics:'輔具'}]}]) {
    await assert.rejects(core.loadEvents(async()=>({ok:true,json:async()=>bad})),/格式/);
  }
});

import {readFile} from 'node:fs/promises';
async function file(path) { try { return await readFile(new URL(path,import.meta.url),'utf8'); } catch { return ''; } }
test('page is an accessible relative-path directory with all labelled controls and fallback states',async()=>{
  const html=await file('../index.html');
  assert.match(html, /lang="zh-Hant"/);
  assert.match(html, /照護展覽誌/);
  for(const id of ['q','region','country','city','month','from','to','status','sort']) {
    assert.match(html,new RegExp('id="'+id+'"'));
    assert.match(html,new RegExp('for="'+id+'"'));
  }
  for(const topic of core.TOPICS) assert.ok(html.includes('value="'+topic+'"'));
  assert.match(html,/<details[^>]*id="source-status"/);
  assert.match(html,/<noscript>/);
  assert.match(html,/aria-live="polite"/);
  assert.match(html,/id="retry"/);
  assert.match(html,/id="clear-filters"/);
  assert.match(html,/value="not-ended" selected/);
  assert.match(html,/src="\.\/assets\/app.js"/);
  assert.match(html,/href="\.\/assets\/style.css"/);
  assert.doesNotMatch(html,/fonts\.google|cdn\./);
});

test('styles use editorial Explore layout, chosen Chinese fonts, touch targets and keyboard focus',async()=>{
  const css=await file('../assets/style.css');
  assert.match(css,/Microsoft JhengHei/);
  assert.match(css,/Noto Sans TC/);
  assert.match(css,/grid-template-columns:\s*280px\s+minmax\(0,\s*1fr\)/);
  assert.match(css,/min-height:\s*44px/);
  assert.match(css,/:focus-visible/);
  assert.match(css,/@media\s*\(max-width:\s*760px\)/);
  assert.match(css,/\[hidden\]/);
  assert.doesNotMatch(css,/@import|linear-gradient|backdrop-filter/);
});

class NodeStub {
  constructor(tag='div'){this.tagName=tag.toUpperCase();this.children=[];this.attributes={};this._text='';this.hidden=false;this.value='';this.disabled=false;this.listeners={};this.checked=false;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;this._text='';}
  set textContent(value){this.children=[];this._text=String(value ?? '');}
  get textContent(){return this._text+this.children.map(n=>typeof n==='string'?n:n.textContent).join('');}
  set innerHTML(_value){throw new Error('Unsafe HTML interpolation');}
  setAttribute(name,value){this.attributes[name]=String(value);}
  removeAttribute(name){delete this.attributes[name];}
  addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
  async fire(name,event={}){for(const fn of this.listeners[name]||[]) await fn(event);}
  focus(){this.focused=true;}
}
const docStub={createElement:tag=>new NodeStub(tag)};
const walk=node=>[node,...node.children.flatMap(n=>typeof n==='string'?[]:walk(n))];
async function ui(){try{return await import('../assets/app.js');}catch(e){if(e.code==='ERR_MODULE_NOT_FOUND')return {};throw e;}}
test('event rendering keeps source text inert, original title and local dates, and warns on stale verification',async()=>{
  const app=await ui();assert.equal(typeof app.renderEvent,'function');
  const row=app.renderEvent(docStub,{...base,title:'<img src=x onerror=alert(1)>',title_original:'Care Expo ORIGINAL',official_url:'javascript:alert(1)',source_url:'https://example.org/source',last_verified_at:'2026-11-20T00:00:00Z',source_status:'error'},NOW);
  assert.equal(row.tagName,'ARTICLE');
  assert.ok(row.textContent.includes('<img src=x onerror=alert(1)>'));
  assert.ok(row.textContent.includes('Care Expo ORIGINAL'));
  assert.ok(row.textContent.includes('2026-12-30'));
  assert.ok(row.textContent.includes('2027-01-03'));
  assert.ok(row.textContent.includes('Asia/Taipei'));
  assert.match(row.textContent,/資料可能過期/);
  assert.match(row.textContent,/查核失敗/);
  assert.equal(walk(row).filter(n=>n.tagName==='IMG').length,0);
  const links=walk(row).filter(n=>n.tagName==='A');
  assert.ok(links.length>0);
  for(const a of links){assert.match(a.href,/^https?:/);assert.equal(a.target,'_blank');assert.equal(a.rel,'noopener noreferrer');}
  assert.match(app.renderEvent(docStub,{...base,start_date:null,end_date:null},NOW).textContent,/日期待確認/);
});

test('source panel reports real counts, partial/full success separately and Chinese failure notices',async()=>{
  const app=await ui();assert.equal(typeof app.renderSources,'function');
  const data={events:fixtures,sources:[{id:'s',name:'Official <script>',url:'https://example.org',status:'error',last_attempt_at:'2026-12-01T00:00:00Z',last_success_at:'2026-11-27T00:00:00Z',event_count:999,error:'HTTP 500 internal exception'},{id:'z',name:'No events',url:'javascript:1',status:'ok',event_count:99}],last_success_at:'2026-11-30T00:00:00Z',last_full_success_at:'2026-11-27T00:00:00Z',generated_at:'2026-12-01T00:00:00Z'};
  const panel=app.renderSources(docStub,data,NOW);
  assert.equal(panel.summary,'1 / 2 來源本次查核成功');
  assert.match(panel.sources[0].textContent,/4 筆/);
  assert.match(panel.sources[1].textContent,/0 筆/);
  assert.match(panel.sources[0].textContent,/查核失敗/);
  assert.doesNotMatch(panel.sources[0].textContent,/HTTP 500|999/);
  assert.match(panel.times.map(n=>n.textContent).join(''),/最近部分成功.*最近全部成功.*檔案產生時間/);
  assert.match(panel.sources[0].textContent,/最近嘗試.*最後成功/);
});

function pageStub(){
  const ids=['filters','filter-fields','q','region','country','city','month','from','to','status','sort','filter-error','event-list','loading','load-error','load-error-message','retry','empty','empty-title','empty-message','empty-clear','clear-filters','result-count','freshness','sources-summary','source-list','update-times','source-status'];
  const nodes=Object.fromEntries(ids.map(id=>[id,new NodeStub()]));
  nodes.status.value='not-ended';nodes.sort.value='date-asc';
  const topics=core.TOPICS.map(value=>Object.assign(new NodeStub('input'),{value}));
  const doc={...docStub,getElementById:id=>nodes[id],querySelectorAll:()=>topics};
  return {doc,nodes,topics};
}
const dataset=()=>({schema_version:1,generated_at:'2026-12-01T00:00:00Z',last_success_at:'2026-12-01T00:00:00Z',last_full_success_at:'2026-11-27T00:00:00Z',events:fixtures,sources:[{id:'s',name:'Official',url:'https://example.org',status:'error',last_attempt_at:'2026-12-01T00:00:00Z',last_success_at:'2026-11-27T00:00:00Z'}]});
test('directory transitions from loading to actual results and offers a working retry after failure',async()=>{
  const app=await ui();assert.equal(typeof app.createDirectory,'function');
  const {doc,nodes}=pageStub();let resolve;let attempts=0;
  const fetcher=()=>{attempts++;return new Promise(r=>resolve=r);};
  const directory=app.createDirectory(doc,{fetcher,now:()=>NOW});
  assert.equal(nodes.loading.hidden,false);
  assert.equal(nodes['filter-fields'].disabled,true);
  resolve({ok:false});await directory.ready;
  assert.equal(nodes['load-error'].hidden,false);
  assert.equal(nodes['event-list'].attributes['aria-busy'],'false');
  const retry=nodes.retry.fire('click');
  assert.equal(attempts,2);
  resolve({ok:true,json:async()=>dataset()});await retry;
  assert.equal(nodes['load-error'].hidden,true);
  assert.equal(nodes.loading.hidden,true);
  assert.equal(nodes['filter-fields'].disabled,false);
  assert.match(nodes['result-count'].textContent,/3 \/ 4/);
  assert.equal(nodes['event-list'].children.length,3);
  assert.match(nodes.freshness.textContent,/查核失敗/);
  assert.equal(nodes.country.children.length,3);
  assert.equal(nodes.month.children.length,4);
  assert.match(nodes['event-list'].textContent,/查核失敗/);
});

test('filter controls update results, preserve invalid dates, show empty results and reset every criterion',async()=>{
  const app=await ui();const {doc,nodes,topics}=pageStub();
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});await directory.ready;
  nodes.q.value='does not exist';await nodes.filters.fire('input',{target:nodes.q});
  assert.equal(nodes['event-list'].children.length,0);
  assert.equal(nodes.empty.hidden,false);
  nodes.q.value='';nodes.from.value='2027-01-03';nodes.to.value='2027-01-02';await nodes.filters.fire('change',{target:nodes.to});
  assert.equal(nodes['filter-error'].hidden,false);
  assert.match(nodes['filter-error'].textContent,/不得晚於/);
  assert.equal(nodes.from.value,'2027-01-03');
  assert.equal(nodes.to.value,'2027-01-02');
  assert.equal(nodes.empty.hidden,true);
  nodes.from.value='';nodes.to.value='';nodes.from.validity={badInput:true};await nodes.filters.fire('input',{target:nodes.from});
  assert.match(nodes['filter-error'].textContent,/有效/);
  nodes.from.validity={badInput:false};nodes.from.value='2027-01-03';nodes.to.value='2027-01-03';await nodes.filters.fire('change',{target:nodes.to});
  assert.equal(nodes['filter-error'].hidden,true);
  assert.equal(nodes['event-list'].children.length,1);
  nodes.country.value='DE';await nodes.filters.fire('change',{target:nodes.country});
  assert.deepEqual(nodes.city.children.map(n=>n.value),['','Düsseldorf']);
  topics[2].checked=true;nodes.region.value='overseas';nodes.month.value='2027-01';nodes.status.value='all';nodes.sort.value='title';
  await nodes['empty-clear'].fire('click');
  for(const id of ['q','region','country','city','month','from','to'])assert.equal(nodes[id].value,'');
  assert.equal(nodes.status.value,'not-ended');assert.equal(nodes.sort.value,'date-asc');
  assert.ok(topics.every(topic=>!topic.checked));
  assert.equal(nodes['event-list'].children.length,3);
  nodes.sort.value='date-desc';await nodes.sort.fire('change');
  assert.match(nodes['event-list'].children[0].textContent,/2026-12-30/);
  let prevented=false;await nodes.filters.fire('submit',{preventDefault(){prevented=true;}});assert.equal(prevented,true);
});

test('empty official dataset is distinguished from no matching results and never implies a successful update',async()=>{
  const app=await ui();const {doc,nodes}=pageStub();
  const data={schema_version:1,generated_at:'2026-12-01T00:00:00Z',last_success_at:null,last_full_success_at:null,events:[],sources:[]};
  await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>data}),now:()=>NOW}).ready;
  assert.equal(nodes.empty.hidden,false);
  assert.match(nodes['empty-title'].textContent,/尚無已確認/);
  assert.equal(nodes['empty-clear'].hidden,true);
  assert.match(nodes.freshness.textContent,/尚無成功/);
  assert.match(nodes['result-count'].textContent,/0 \/ 0/);
  assert.equal(nodes['load-error'].hidden,true);
});

test('browser module entry actually boots against document and fetch without a backend dependency',async()=>{
  const {doc,nodes}=pageStub();
  const previousDocument=globalThis.document;const previousFetch=globalThis.fetch;let requests=0;
  globalThis.document=doc;
  globalThis.fetch=async()=>{requests++;return {ok:true,json:async()=>({...dataset(),events:[]})};};
  try {
    const entry=await import('../assets/app.js?browser-entry-test');
    assert.ok(entry.directory, 'module must initialize the actual document');
    await entry.directory.ready;
    assert.equal(requests,1);
    assert.equal(nodes.loading.hidden,true);
    assert.match(nodes['result-count'].textContent,/0 \/ 0/);
  } finally {
    if(previousDocument === undefined)delete globalThis.document;else globalThis.document=previousDocument;
    globalThis.fetch=previousFetch;
  }
});

test('malformed localized fields are rejected before the UI can leak English runtime errors',async()=>{
  const bad={...dataset(),events:[{...base,country:5}]};
  await assert.rejects(core.loadEvents(async()=>({ok:true,json:async()=>bad})),/格式/);
  const badSource={...dataset(),sources:[{id:'s',status:'ok',name:{unexpected:true}}]};
  await assert.rejects(core.loadEvents(async()=>({ok:true,json:async()=>badSource})),/格式/);
});
