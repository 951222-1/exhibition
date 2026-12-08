import test from 'node:test';
import assert from 'node:assert/strict';
import * as core from '../assets/core.mjs';

test('timeline starts with the only native external region group and Taiwan canonical form state', async () => {
  const markup=await file('../index.html');
  const group=markup.match(/<fieldset class="region-fields">([\s\S]*?)<\/fieldset>/)?.[1];
  assert.ok(group,'region has its own accessible fieldset');
  assert.match(group,/<legend class="sr-only">展覽地區<\/legend>/);
  for(const [value,label] of [['taiwan','臺灣展覽'],['overseas','國外展覽']]) {
    assert.match(group,new RegExp('<label class="region-option"><input name="region-choice" type="radio" value="'+value+'"[^>]*><span>'+label+'<\\/span><\\/label>'));
  }
  assert.doesNotMatch(group,/value=""|全部/);
  assert.match(group,/value="taiwan" checked/);
  assert.match(markup,/<input id="region" name="region" type="hidden" value="taiwan" form="filters">/);
  assert.doesNotMatch(markup,/<select\b[^>]*id="region"/);
  assert.equal((group.match(/type="radio"/g)||[]).length,2);
  assert.equal((markup.match(/name="region-choice"/g)||[]).length,2);
  assert.doesNotMatch(markup,/<aside\b[^>]*class="filter-panel"|id="filter-disclosure"|layout-switch|snapshot|canonical-data|preview-band/);
  const form=markup.match(/<form\b[^>]*id="filters"[\s\S]*?<\/form>/)[0];
  assert.doesNotMatch(form,/region-choice/,'region controls are truly external, not hidden with advanced filters');
  assert.ok(markup.indexOf('region-fields') < markup.indexOf('id="filters"'));
  assert.ok(markup.indexOf('id="filters"') < markup.indexOf('id="event-list"'));
  for(const input of group.match(/<input\b[^>]*>/g)) {
    assert.match(input,/\bform="filters"/);assert.match(input,/\bdisabled\b/);
    assert.doesNotMatch(input,/\btabindex=|\brole=/,'keep native keyboard behavior');
  }
  assert.doesNotMatch(group,/北部|中部|南部/);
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

test('weekly payload stays fresh for 72 hours and becomes stale only beyond its interval plus grace', () => {
  const data = {refresh_interval_hours:168, freshness_grace_hours:48, sources:[]};
  const checked = '2026-11-23T00:17:00Z'; // 週一臺灣時間 08:17
  const atHours = hours => new Date(new Date(checked).getTime() + hours * 60 * 60 * 1000);
  for (const hours of [72, 168, 216]) {
    assert.equal(core.dataHealth({...data,last_success_at:checked},atHours(hours)).stale,false,`${hours} hours is within policy`);
  }
  assert.equal(core.dataHealth({...data,last_success_at:checked},atHours(216 + 1/3600)).stale,true);
  assert.equal(core.isStale(checked,atHours(72),216),false);
  assert.equal(core.isStale(checked,atHours(72)),true,'legacy callers retain 48 hours');
});

test('incomplete or unsafe freshness policy falls back to legacy 48 hours without mutating payloads', () => {
  const checked = '2026-11-28T03:00:00Z';
  const weekly = {refresh_interval_hours:168, freshness_grace_hours:48};
  const policies = [{}, {refresh_interval_hours:168}, {freshness_grace_hours:48}];
  for (const value of [undefined, null, NaN, Infinity, -Infinity, -1, '168', {}, []]) {
    policies.push({...weekly,refresh_interval_hours:value}, {...weekly,freshness_grace_hours:value});
  }
  policies.push({refresh_interval_hours:Number.MAX_VALUE,freshness_grace_hours:Number.MAX_VALUE});
  for (const policy of policies) {
    const data = Object.freeze({...policy,last_success_at:checked,sources:[]});
    assert.equal(core.dataHealth(data,NOW).stale,true,`unsafe policy ${String(policy.refresh_interval_hours)} / ${String(policy.freshness_grace_hours)}`);
    assert.deepEqual(core.freshnessPolicy(data),{intervalHours:null,graceHours:null,maxAgeHours:48});
  }
  assert.deepEqual(core.freshnessPolicy({...weekly,freshness_grace_hours:0}),{intervalHours:168,graceHours:0,maxAgeHours:168});
  for (const limit of [NaN, Infinity, -Infinity, -1, null, '216']) assert.equal(core.isStale(checked,NOW,limit),true);
  for (const timestamp of [null, '', 'not-a-date', '2026-12-02T00:00:00Z']) {
    assert.equal(core.isStale(timestamp,NOW,216),true);
    assert.equal(core.dataHealth({...weekly,last_success_at:timestamp},NOW).stale,true);
  }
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
  for(const id of ['q','country','city','month','from','to','status','sort']) {
    assert.match(html,new RegExp('id="'+id+'"'));
    assert.match(html,new RegExp('for="'+id+'"'));
  }
  assert.match(html,/<fieldset class="region-fields"><legend(?: class="sr-only")?>展覽地區<\/legend>/);
  for(const topic of core.TOPICS) assert.ok(html.includes('value="'+topic+'"'));
  assert.match(html,/<details[^>]*id="source-status"/);
  assert.match(html,/<noscript>/);
  assert.match(html,/aria-live="polite"/);
  assert.match(html,/id="retry"/);
  assert.match(html,/id="clear-filters"/);
  assert.match(html,/value="not-ended" selected/);
  assert.match(html,/src="\.\/assets\/app\.js(?:\?[^"\s]+)?"/);
  assert.match(html,/href="\.\/assets\/style\.css(?:\?[^"\s]+)?"/);
  assert.doesNotMatch(html,/fonts\.google|cdn\./);
});

test('light technology entry assets and transitive core import share the release cache token',async()=>{
  const html=await file('../index.html');
  const app=await file('../assets/app.js');
  const tests=await file('./frontend.test.mjs');
  assert.match(html,/src="\.\/assets\/app\.js\?v=timeline-1"/);
  assert.match(html,/href="\.\/assets\/style\.css\?v=timeline-1"/);
  assert.match(app,/from '\.\/core\.mjs\?v=timeline-1'/);
  assert.match(tests,/import\('\.\.\/assets\/app\.js\?v=timeline-1'\)/);
});

test('top filter strip keeps q topics and month visible with only advanced criteria collapsed',async()=>{
  const html=await file('../index.html');
  assert.doesNotMatch(html,/id="filter-disclosure"|class="filter-toggle"/);
  const form=html.match(/<form\b[^>]*id="filters"[\s\S]*?<\/form>/)[0];
  assert.match(form,/aria-label="展覽篩選"/);
  const advanced=form.match(/<details\b([^>]*class="advanced-filters"[^>]*)>([\s\S]*?)<\/details>/);
  assert.ok(advanced);assert.doesNotMatch(advanced[1],/\bopen\b/);
  assert.match(advanced[2],/<summary\b[^>]*>更多篩選<\/summary>/);
  assert.doesNotMatch(advanced[2],/id="filter-error"/);
  for(const id of ['country','city','from','to','status']) assert.match(advanced[2],new RegExp('id="'+id+'"'));
  for(const id of ['q','month']) {assert.match(form,new RegExp('id="'+id+'"'));assert.doesNotMatch(advanced[2],new RegExp('id="'+id+'"'));}
  assert.match(form,/class="topic-fields"/);assert.doesNotMatch(advanced[2],/name="topic"/);
  assert.ok(form.indexOf('id="filter-fields"') < form.indexOf('id="clear-filters"'),'clear reset inherits disabled loading fieldset');
  assert.match(form,/id="clear-filters"[^>]*type="reset"/);
  assert.match(html,/<h1 id="page-title">查找醫療照護展覽<\/h1>/);
  assert.doesNotMatch(html,/把照護的下一步|放進行事曆/);
  assert.match(html,/<aside\b[^>]*id="month-rail"[^>]*hidden/);
  assert.match(html,/<nav\b[^>]*id="month-index"/);
  const sorts=[...html.matchAll(/<option value="(date-asc|date-desc|title|verified)">([^<]+)<\/option>/g)];
  assert.deepEqual(sorts.map(match=>match[1]),['date-asc','date-desc','title','verified']);
  assert.equal(sorts[2][2],'同月展名');assert.equal(sorts[3][2],'同月最近查核');
  assert.match(html,/id="timeline-help"[^>]*>[^<]*起始年月[^<]*跨月[^<]*交集/);
  assert.match(html,/id="sort"[^>]*aria-describedby="timeline-help"/);
  assert.match(html,/id="month"[^>]*aria-describedby="timeline-help"/);
});

test('compact top filters keep accessible labels and the full reading reminder in the footer',async()=>{
  const html=await file('../index.html');
  assert.doesNotMatch(html,/class="filter-heading"/);
  assert.match(html,/<label for="q" class="sr-only">關鍵字<\/label>/);
  assert.match(html,/id="q"[^>]*placeholder="展名、城市、場館或關鍵字"/);
  assert.match(html,/<label for="month" class="sr-only">展覽月份<\/label>/);
  assert.match(html,/id="month"[^>]*><option value="">不限月份<\/option>/);
  const footer=html.match(/<footer\b[\s\S]*?<\/footer>/)[0];
  assert.match(footer,/閱讀提醒/);
  assert.match(footer,/資料來自官方網站。展期、場地或報名方式可能變動，請以主辦單位最新公告為準。/);
  assert.doesNotMatch(html,/<div class="filter-footnote">/);
  const css=await file('../assets/style.css');assert.doesNotMatch(css,/filter-footnote/);
  const app=await ui();const {doc,nodes}=pageStub();
  await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW}).ready;
  assert.equal(nodes.month.children[0].textContent,'不限月份');
});

test('timeline styles use a narrow month index instead of a persistent filter sidebar',async()=>{
  const css=await file('../assets/style.css');
  assert.match(css,/Microsoft JhengHei/);assert.match(css,/Noto Sans TC/);
  assert.match(css,/\.timeline-layout\s*\{[^}]*grid-template-columns:\s*160px\s+minmax\(0,\s*1fr\)/);
  assert.match(css,/\.timeline-layout:has\(> \.month-rail\[hidden\]\)\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  assert.match(css,/\.month-index button\s*\{[^}]*min-height:\s*44px/);
  assert.match(css,/:focus-visible/);assert.match(css,/@media\s*\(max-width:\s*760px\)/);
  assert.match(css,/\[hidden\]/);assert.doesNotMatch(css,/@import|linear-gradient|backdrop-filter|filter-disclosure|filter-toggle/);
  const mobile=css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mobile,/\.timeline-layout\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  assert.match(mobile,/\.month-index\s*\{[^}]*display:\s*flex[^}]*overflow-x:\s*auto/);
});

test('light technology skin uses cool surfaces, blue interaction states and a restrained cyan status accent',async()=>{
  const css=await file('../assets/style.css');
  for(const [name,value] of Object.entries({paper:'#f4f8ff',surface:'#ffffff',ink:'#18324f',primary:'#1664d9','primary-hover':'#104eb2',focus:'#0969da',muted:'#52677f',line:'#cbd9eb','control-line':'#829ab8',wash:'#eaf2ff',accent:'#086b78','accent-wash':'#e3f6f8','date-ink':'#194d91','date-bg':'#e7f0ff','place-ink':'#125b6b','place-bg':'#e4f4f8',warning:'#34458a','warning-line':'#b9c8ed','warning-bg':'#eef2ff',danger:'#4b2e83','danger-bg':'#f0edff'})) {
    assert.ok(css.includes(`--${name}: ${value};`),`${name} has the approved light palette`);
  }
  assert.match(css,/:focus-visible\s*\{[^}]*outline:\s*3px solid var\(--focus\)/);
  for(const selector of ['topic','region']) {
    assert.match(css,new RegExp('\\.'+selector+'-option input:checked \\+ span\\s*\\{[^}]*background:\\s*var\\(--primary\\)'));
    assert.match(css,new RegExp('\\.'+selector+'-option input:focus-visible \\+ span\\s*\\{[^}]*outline:\\s*3px solid var\\(--focus\\)'));
  }
  assert.match(css,/\.primary-button:hover(?:[^{}]*)\{[^}]*background:\s*var\(--primary-hover\)/);
  assert.match(css,/\.timeline-heading\s*\{[^}]*color:\s*var\(--date-ink\)/,'month headings use the approved cool date token');
  assert.doesNotMatch(css,/#(?:8c350b|fff0e3|87420e|dfbd9e|fff3e8|b4233d|fff1f4)\b/i,'retired orange, cream and warm error colors cannot return');
  assert.match(css,/\.event-state\s*\{[^}]*color:\s*var\(--accent\)[^}]*background:\s*var\(--accent-wash\)/);
  assert.doesNotMatch(css,/--green|#(?:f7f5ef|fffef9|253c34|234d3e|5e6a61|d5d9ce|e9eee5|a3ada1|70776d|9b5b18|edeae3|66695f|17382b|f8ede8)\b/i,'no legacy warm/green interaction or neutral state leaks');
  assert.doesNotMatch(css,/@import|linear-gradient|radial-gradient|backdrop-filter|box-shadow|text-shadow/);
});

test('compact timeline retains 16px facts, 44px controls and wrapping rather than scaling or clamping',async()=>{
  const css=await file('../assets/style.css');
  const rule=selector=>css.match(new RegExp('(?:^|\\n)'+selector.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'\\s*\\{([^}]+)\\}'))?.[1] || '';
  assert.match(rule('body'),/font-size:\s*16px/);
  assert.match(rule('.page-width'),/width:\s*min\(1440px,\s*calc\(100% - 48px\)\)/);
  assert.match(rule('.masthead'),/padding-block:\s*8px/);
  assert.match(rule('.intro'),/padding-block:\s*8px/);
  assert.match(rule('.directory-toolbar'),/margin-bottom:\s*6px/);
  assert.match(rule('.notice'),/padding:\s*6px 10px/);
  assert.match(rule('.event-row'),/padding:\s*12px 18px/);
  for(const selector of ['.event-facts','.event-range','.event-location','.event-venue']) assert.match(rule(selector),/font-size:\s*16px/);
  assert.match(rule('.event-range'),/color:\s*var\(--date-ink\)/);
  assert.match(rule('.event-range'),/background:\s*var\(--date-bg\)/);
  assert.match(rule('.event-place'),/color:\s*var\(--place-ink\)/);
  assert.match(rule('.event-place'),/background:\s*var\(--place-bg\)/);
  assert.match(rule('.event-actions'),/flex-wrap:\s*wrap/);
  assert.match(rule('.timeline-group'),/scroll-margin-top:\s*20px/);
  assert.match(css,/\.event-details > summary[^}]*min-height:\s*44px/);
  assert.match(css,/\.advanced-filters > summary[^}]*min-height:\s*44px/);
  assert.match(css,/\.event-content\s*\{[^}]*min-width:\s*0[^}]*overflow-wrap:\s*anywhere/);
  const mobile=css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mobile,/\.advanced-filters\s*\{[^}]*grid-column:\s*1 \/ -1/);
  assert.doesNotMatch(css,/\bzoom\s*:|transform\s*:[^;}]*scale|line-clamp|text-overflow:\s*ellipsis|position:\s*sticky|overflow-x:\s*hidden/i);
  const html=await file('../index.html');assert.match(html,/<meta name="viewport" content="width=device-width, initial-scale=1">/);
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
// Timeline sections wrap articles; keep all existing per-record assertions per article.
const eventRows=node=>walk(node).filter(child=>child.tagName==='ARTICLE');
async function ui(){try{return await import('../assets/app.js?v=timeline-1');}catch(e){if(e.code==='ERR_MODULE_NOT_FOUND')return {};throw e;}}
test('event rendering keeps source text inert, original title and local dates, and warns on stale verification',async()=>{
  const app=await ui();assert.equal(typeof app.renderEvent,'function');
  const row=app.renderEvent(docStub,{...base,id:'unsafe" ><img src=x>',title:'<img src=x onerror=alert(1)>',title_original:'Care Expo ORIGINAL',official_url:'javascript:alert(1)',source_url:'https://example.org/source',last_verified_at:'2026-11-20T00:00:00Z',source_status:'error'},NOW);
  assert.equal(row.attributes['data-id'],'unsafe" ><img src=x>');
  assert.equal(row.tagName,'ARTICLE');
  assert.equal(walk(row).filter(node=>node.className==='event-date').length,0,'timeline has no redundant date tile');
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

test('primary facts show labelled full dates and location outside every disclosure',async()=>{
  const app=await ui();
  const event={...base,venue:'完整場館名稱'.repeat(15),title:'完整展覽名稱'.repeat(20)};
  const row=app.renderEvent(docStub,event,NOW);
  const facts=walk(row).find(n=>n.className==='event-facts');
  assert.ok(facts,'a compact primary-facts region is rendered');
  const range=walk(facts).find(n=>n.className==='event-range');
  const location=walk(facts).find(n=>n.className==='event-location');
  const venue=walk(facts).find(n=>n.className==='event-venue');
  assert.match(range.textContent,/展期.*2026-12-30.*2027-01-03/);
  assert.deepEqual(walk(range).filter(n=>n.tagName==='TIME').map(n=>[n.dateTime,n.textContent]),[
    ['2026-12-30','2026-12-30'],['2027-01-03','2027-01-03']
  ]);
  assert.match(location.textContent,/地點.*臺灣.*臺北/);
  assert.equal(venue.textContent,event.venue);
  assert.equal(walk(row).find(n=>n.tagName==='H3').textContent,`${event.title}（連結待確認）`);
  const collapsed=walk(row).filter(n=>n.tagName==='DETAILS').flatMap(walk);
  for(const node of [facts,range,location,venue]) assert.ok(!collapsed.includes(node));
});

test('secondary information is in a closed native disclosure while links and warnings stay visible',async()=>{
  const app=await ui();
  const row=app.renderEvent(docStub,{...base,official_url:'https://example.org/expo',source_url:'https://example.org/notice',last_verified_at:'2026-11-20T00:00:00Z',source_status:'error'},NOW);
  const details=walk(row).find(n=>n.className==='event-details');
  assert.equal(details?.tagName,'DETAILS','secondary information uses native keyboard disclosure');
  assert.ok(!details.open);
  assert.ok(!walk(walk(row).find(node=>node.className==='event-actions')).includes(details),'secondary disclosure is not squeezed into the official-link column');
  assert.equal(details.attributes.open,undefined);
  assert.equal(details.children[0].tagName,'SUMMARY');
  assert.match(details.children[0].textContent,/更多資訊|簡介與查核資訊/);
  for(const text of [base.title_original,base.summary,base.timezone,`主辦：${base.organizer}`,'最後成功查核：']) assert.ok(details.textContent.includes(text),text);
  for(const className of ['event-original','event-summary','event-timezone','event-verified']) {
    const matches=walk(row).filter(n=>n.className===className);
    assert.equal(matches.length,1);
    assert.ok(walk(details).includes(matches[0]));
  }
  for(const title of ['官方網站','公告來源']) {
    const link=walk(row).find(n=>n.tagName==='A' && n.textContent===title);
    assert.ok(link && !walk(details).includes(link));
    assert.equal(link.rel,'noopener noreferrer');
  }
  const warning=walk(row).find(n=>n.className==='event-warning');
  assert.match(warning.textContent,/資料可能過期.*本來源本次查核失敗/);
  assert.ok(!warning.hidden && !walk(details).includes(warning));
});

test('unknown primary facts remain explicit outside details without fabricated dates or unsafe links',async()=>{
  const app=await ui();
  for(const dates of [
    {start_date:null,end_date:null},
    {start_date:'2026-02-30',end_date:'2026-12-31'},
    {start_date:'2027-01-03',end_date:'2026-12-30'},
    {start_date:'2026-12-30',end_date:null}
  ]) {
    const row=app.renderEvent(docStub,{...base,...dates,country:null,city:'',venue:null,timezone:null,official_url:'javascript:1',source_url:'data:text/html,x'},NOW);
    const details=walk(row).find(n=>n.className==='event-details');
    const facts=walk(row).find(n=>n.className==='event-facts');
    assert.ok(!details.open && !walk(details).includes(facts));
    assert.equal(walk(facts).find(n=>n.className==='event-range').textContent,'展期日期待確認');
    assert.match(walk(facts).find(n=>n.className==='event-location').textContent,/地點.*地點待公布/);
    assert.equal(walk(facts).find(n=>n.className==='event-venue').textContent,'場地待公布');
    assert.equal(walk(row).filter(n=>n.tagName==='TIME').length,0);
    assert.equal(walk(row).filter(n=>n.tagName==='A').length,0);
    assert.match(details.textContent,/時區待確認/);
    const actions=walk(row).find(n=>n.className==='event-actions');
    assert.match(actions.children[0].textContent,/官方網站（連結待確認）/);
    assert.match(actions.children[1].textContent,/公告來源（連結待確認）/);
  }
});

test('event warnings use the safe legacy threshold when a caller supplies an invalid age limit',async()=>{
  const app=await ui();
  const event={...base,last_verified_at:'2026-11-28T03:00:00Z'};
  for(const limit of [NaN,Infinity,-1,null,'216']) {
    const row=app.renderEvent(docStub,event,NOW,limit);
    assert.match(row.textContent,/資料可能過期：超過 48 小時/);
    assert.doesNotMatch(row.textContent,/NaN|Infinity/);
  }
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

test('official catalog exploration reports verified versus pending items and warns on incomplete scans',async()=>{
  const app=await ui();
  const payload={...dataset(),refresh_interval_hours:168,freshness_grace_hours:48,
    discovery:{mode:'official_catalogs',status:'partial',new_events:1,candidates:[{title:'未核定候選'}],
      catalogs:[{id:'catalog',name:'官方 <script> 名錄',url:'https://example.org/calendar',status:'partial',pages_checked:2,
        last_success_at:'2026-11-27T00:00:00Z',last_attempt_at:'2026-12-01T00:00:00Z'}]}};
  const panel=app.renderSources(docStub,payload,NOW);
  const text=panel.times.map(n=>n.textContent).join('');
  assert.match(text,/官方名錄探索.*非全網搜尋/);
  assert.match(text,/本次新增 1 筆.*待確認 1 筆.*未上架/);
  assert.match(text,/官方 <script> 名錄.*未完整完成/);
  assert.equal(panel.times.flatMap(walk).filter(n=>n.tagName==='SCRIPT').length,0);
  const {doc,nodes}=pageStub();
  await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>payload}),now:()=>NOW}).ready;
  assert.match(nodes.freshness.textContent,/名錄探索未完整完成/);
  assert.equal(nodes.freshness.className,'notice notice--warning');
});

function pageStub(){
  const ids=['filters','filter-fields','q','region','country','city','month','from','to','status','sort','filter-error','advanced-summary','event-list','month-rail','month-index','directory-title','loading','load-error','load-error-message','retry','empty','empty-title','empty-message','empty-clear','clear-filters','result-count','freshness','sources-summary','source-list','update-times','source-status'];
  const nodes=Object.fromEntries(ids.map(id=>[id,new NodeStub()]));
  // Match the actual HTML defaults: two directories, Taiwan selected; no all-region radio.
  nodes.region.value='taiwan';nodes.status.value='not-ended';nodes.sort.value='date-asc';
  nodes['advanced-summary'].textContent='更多篩選';
  const topics=core.TOPICS.map(value=>Object.assign(new NodeStub('input'),{value}));
  const regions=['taiwan','overseas'].map(value=>Object.assign(new NodeStub('input'),{value,checked:value==='taiwan'}));
  const doc={...docStub,getElementById:id=>nodes[id],querySelectorAll:selector=>selector==='input[name="topic"]'?topics:selector==='input[name="region-choice"]'?regions:[]};
  return {doc,nodes,topics,regions};
}
test('timeline groups require a valid complete range, assign every event once, and keep unknown last',async()=>{
  const app=await ui();assert.equal(typeof app.groupTimeline,'function');
  const events=[
    {...base,id:'later',start_date:'2027-02-01',end_date:'2027-02-02'},
    {...base,id:'cross',start_date:'2026-12-30',end_date:'2027-01-03'},
    ...[
      {start_date:null,end_date:null},
      {start_date:'2026-02-30',end_date:'2026-12-31'},
      {start_date:'2026-12-30',end_date:'2027-02-30'},
      {start_date:'2026-12-30',end_date:null},
      {start_date:'2027-01-03',end_date:'2026-12-30'}
    ].map((dates,i)=>({...base,...dates,id:`unknown-${i}`}))
  ].map(event=>Object.freeze(event));
  Object.freeze(events);
  for(const sort of ['date-asc','date-desc','title','verified']) {
    const sorted=core.filterEvents(events,{status:'all',sort},NOW).events;
    const groups=app.groupTimeline(sorted,sort);
    assert.deepEqual(groups.map(group=>group.month),sort==='date-desc'?['2027-02','2026-12','unknown']:['2026-12','2027-02','unknown']);
    assert.equal(groups.find(group=>group.month==='2026-12').label,'2026 年 12 月');
    assert.equal(groups.at(-1).label,'日期待確認');
    assert.deepEqual(groups.at(-1).events,sorted.filter(event=>event.id.startsWith('unknown-')));
    assert.equal(new Set(groups.flatMap(group=>group.events)).size,events.length);
    assert.equal(groups.flatMap(group=>group.events).length,events.length);
  }
  assert.deepEqual(app.groupTimeline([]),[]);
});

test('timeline rendering builds safe labelled sections and native jump buttons without filtering',async()=>{
  const app=await ui();assert.equal(typeof app.renderTimeline,'function');
  const malicious='<img src=x onerror=alert(1)>';
  const events=[{...base,title:malicious,official_url:'javascript:1',source_url:'https://example.org/source'},
    {...base,id:'next',start_date:'2027-02-01',end_date:'2027-02-02'},
    {...base,id:'unknown',start_date:null,end_date:null}];
  const view=app.renderTimeline(docStub,events,{now:NOW,maxAgeHours:216});
  assert.equal(view.sections.length,3);assert.equal(view.buttons.length,3);
  assert.equal(view.sections.flatMap(walk).filter(node=>node.tagName==='ARTICLE').length,3);
  assert.ok(view.sections[0].textContent.includes(malicious));
  assert.equal(view.sections.flatMap(walk).filter(node=>node.tagName==='IMG').length,0);
  assert.equal(view.sections.flatMap(walk).filter(node=>node.tagName==='A' && !node.href.startsWith('https:')).length,0);
  for(const [i,month] of ['2026-12','2027-02','unknown'].entries()) {
    const section=view.sections[i],button=view.buttons[i];
    assert.equal(section.tagName,'SECTION');assert.equal(section.className,'timeline-group');
    assert.equal(section.attributes['data-month'],month);assert.equal(section.attributes.tabindex,'-1');
    assert.equal(button.tagName,'BUTTON');assert.equal(button.type,'button');
    assert.equal(button.attributes['data-month'],month);
    assert.equal(button.attributes['aria-controls'],section.id);
    assert.equal(walk(section).find(node=>node.id===section.attributes['aria-labelledby']).className,'timeline-heading');
    assert.match(button.attributes['aria-label'],/跳至.*1 場展覽/);
    assert.equal(button.listeners.keydown,undefined,'native Enter/Space clicks must not be overridden');
    section.scrollIntoView=options=>{section.scrolled=options;};
    await button.fire('click');assert.equal(section.focused,true);assert.equal(section.scrolled.block,'start');
  }
  assert.deepEqual(app.renderTimeline(docStub,[],{now:NOW}),{sections:[],buttons:[]});
});

test('production timeline wiring rebuilds its jump index across sort, filters, reset, load, failure and retry',async()=>{
  const app=await ui();const {doc,nodes,regions}=pageStub();
  const events=[
    {...base,id:'dec-a',title:'A',last_verified_at:'2026-11-29T00:00:00Z'},
    {...base,id:'dec-z',title:'Z',start_date:'2026-12-01',end_date:'2026-12-02'},
    {...base,id:'jan',title:'0 January',start_date:'2027-01-01',end_date:'2027-01-02'},
    {...base,id:'unknown',title:'! Unknown',start_date:'2026-02-30',end_date:null},
    {...base,id:'osaka',title:'大阪跨月',country_code:'JP',country:'日本',city:'大阪',start_date:'2027-09-29',end_date:'2027-10-01'},
    {...base,id:'october',title:'十月',country_code:'JP',country:'日本',city:'大阪',start_date:'2027-10-02',end_date:'2027-10-03'}
  ];
  let resolve;
  const directory=app.createDirectory(doc,{fetcher:()=>new Promise(done=>{resolve=done;}),now:()=>NOW});
  const index=()=>nodes['month-index'].children;
  const months=()=>nodes['event-list'].children.map(node=>node.attributes['data-month']);
  const assertEmpty=()=>{assert.deepEqual(index(),[]);assert.equal(nodes['month-rail'].hidden,true);assert.deepEqual(nodes['event-list'].children,[]);};
  assertEmpty();
  resolve({ok:true,json:async()=>({...dataset(),events})});await directory.ready;
  const check=async(expected)=>{
    assert.deepEqual(months(),expected);
    assert.equal(nodes['month-rail'].hidden,false);
    assert.deepEqual(index().map(button=>button.attributes['data-month']),expected);
    for(const [i,button] of index().entries()) {
      const target=nodes['event-list'].children[i];target.scrollIntoView=()=>{target.scrolled=true;};
      await button.fire('click');assert.equal(target.focused,true);assert.equal(target.scrolled,true);
    }
  };
  const ids=()=>eventRows(nodes['event-list']).map(row=>row.attributes['data-id']);
  for(const sort of ['date-asc','date-desc','title','verified']) {
    nodes.sort.value=sort;await nodes.sort.fire('change');
    await check(sort==='date-desc'?['2027-01','2026-12','unknown']:['2026-12','2027-01','unknown']);
    const sorted=core.filterEvents(events,{region:'taiwan',sort},NOW).events;
    const expected=app.groupTimeline(sorted,sort).flatMap(group=>group.events.map(event=>event.id));
    assert.deepEqual(ids(),expected);
    const december=eventRows(nodes['event-list'].children.find(group=>group.attributes['data-month']==='2026-12')).map(row=>row.attributes['data-id']);
    assert.deepEqual(december,sort==='date-asc' || sort==='verified'?['dec-z','dec-a']:['dec-a','dec-z'],'core ordering is preserved within the month, independently of the grouping helper');
    assert.equal(new Set(ids()).size,4);
  }
  nodes.q.value='no match';await nodes.filters.fire('input',{target:nodes.q});assertEmpty();
  await nodes.filters.fire('reset',{preventDefault(){}});await check(['2026-12','2027-01','unknown']);
  nodes.from.value='2027-01-03';nodes.to.value='2027-01-02';await nodes.filters.fire('change',{target:nodes.to});assertEmpty();
  directory.clearFilters();
  nodes.from.validity={badInput:true};await nodes.filters.fire('input',{target:nodes.from});assertEmpty();
  assert.match(nodes['filter-error'].textContent,/有效日期/);
  nodes.from.validity={badInput:false};directory.clearFilters();
  const overseas=regions.find(input=>input.value==='overseas');overseas.checked=true;
  await overseas.fire('input',{target:overseas});await check(['2027-09','2027-10']);
  nodes.month.value='2027-10';await nodes.filters.fire('change',{target:nodes.month});await check(['2027-09','2027-10']);
  assert.deepEqual(ids(),['osaka','october'],'overlap is core semantics; Osaka stays in its September start group');
  assert.equal(nodes.month.value,'2027-10','jumping never filters or changes selected month');
  const reload=directory.load();assertEmpty();
  directory.refresh();directory.clearFilters();assertEmpty();
  resolve({ok:false});await reload;assertEmpty();assert.equal(nodes['load-error'].hidden,false);
  const retry=nodes.retry.fire('click');assertEmpty();
  resolve({ok:true,json:async()=>({...dataset(),events:[]})});await retry;assertEmpty();
  assert.equal(nodes.empty.hidden,false);assert.equal(nodes['empty-clear'].hidden,true);
  const recovery=directory.load();assertEmpty();
  resolve({ok:true,json:async()=>({...dataset(),events})});await recovery;await check(['2027-09','2027-10']);
  assert.equal(nodes.region.value,'overseas');
});

const dataset=()=>({schema_version:1,generated_at:'2026-12-01T00:00:00Z',last_success_at:'2026-12-01T00:00:00Z',last_full_success_at:'2026-11-27T00:00:00Z',events:fixtures,sources:[{id:'s',name:'Official',url:'https://example.org',status:'error',last_attempt_at:'2026-12-01T00:00:00Z',last_success_at:'2026-11-27T00:00:00Z'}]});
test('source details explain payload cadence and grace without relabelling legacy data as weekly',async()=>{
  const app=await ui();
  const text=policy=>app.renderSources(docStub,{...dataset(),...policy},NOW).times.map(n=>n.textContent).join('');
  assert.match(text({refresh_interval_hours:168,freshness_grace_hours:48}),/更新週期.*每週更新.*寬限 48 小時.*超過 9 天無成功查核/);
  assert.match(text({refresh_interval_hours:72,freshness_grace_hours:12}),/每 3 天更新.*寬限 12 小時.*超過 84 小時無成功查核/);
  for(const policy of [{}, {refresh_interval_hours:168}, {refresh_interval_hours:NaN,freshness_grace_hours:48}]) {
    assert.match(text(policy),/舊版 48 小時/);
    assert.doesNotMatch(text(policy),/每週更新|NaN|undefined/);
  }
});

test('directory applies weekly freshness consistently to banner, events and individual sources',async()=>{
  const app=await ui();
  const checked='2026-11-23T00:17:00Z';
  const payload={...dataset(),refresh_interval_hours:168,freshness_grace_hours:48,last_success_at:checked,
    events:[{...base,last_verified_at:checked}],sources:[{id:'s',status:'ok',last_success_at:checked}]};
  const {doc,nodes}=pageStub();
  let current=new Date(new Date(checked).getTime()+72*60*60*1000);
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>payload}),now:()=>current});
  await directory.ready;
  for(const hours of [72,168,216,216+1/3600]) {
    current=new Date(new Date(checked).getTime()+hours*60*60*1000);
    directory.refresh();
    const stale=hours>216;
    for(const id of ['freshness','event-list','source-list']) {
      assert.equal(nodes[id].textContent.includes('資料可能過期'),stale,`${id} at ${hours} hours`);
      if(stale) {
        assert.match(nodes[id].textContent,/超過 9 天/);
        assert.doesNotMatch(nodes[id].textContent,/超過 48 小時/);
      }
    }
    assert.equal(nodes.freshness.className,stale?'notice notice--warning':'notice');
  }
});

test('record-level freshness uses each success timestamp even when the overall payload was just updated',async()=>{
  const app=await ui();
  const timestamps=['2026-11-28T03:00:00Z','2026-11-20T03:00:00Z',null,'not-a-date','2026-12-02T03:00:00Z'];
  const policies=[{refresh_interval_hours:168,freshness_grace_hours:48},{},{refresh_interval_hours:168}];
  for(const policy of policies) {
    const {doc,nodes}=pageStub();
    const events=timestamps.map((timestamp,i)=>({...base,id:`record-${i}`,title:`查核紀錄 ${i}`,source_id:`source-${i}`,last_verified_at:timestamp}));
    const sources=timestamps.map((timestamp,i)=>({id:`source-${i}`,status:i===0?'error':'ok',last_success_at:timestamp,last_attempt_at:dataset().generated_at}));
    const payload={...dataset(),...policy,events,sources};
    await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>payload}),now:()=>NOW}).ready;
    assert.doesNotMatch(nodes.freshness.textContent,/資料可能過期/,'a fresh aggregate must not mask stale records');
    assert.match(nodes.freshness.textContent,/查核失敗/,'failure is independent of the freshness grace period');
    for(const i of timestamps.keys()) {
      const stale=i>0 || policy.freshness_grace_hours!==48;
      const source=nodes['source-list'].children[i];
      assert.equal(source.textContent.includes('資料可能過期'),stale,`${source.textContent} has its own timestamp`);
      const eventRow=eventRows(nodes['event-list']).find(node=>node.textContent.includes(events[i].title));
      assert.equal(eventRow.textContent.includes('資料可能過期'),stale);
    }
    assert.match(nodes['event-list'].textContent,/本來源本次查核失敗/);
    assert.equal(walk(nodes['event-list']).filter(node=>node.className==='event-warning' && node.textContent.includes('資料可能過期')).length,
      policy.freshness_grace_hours===48?4:5);
  }
});

test('closed advanced filters indicate only extra criteria and clear the hint after reset or facet removal',async()=>{
  const app=await ui();const {doc,nodes,topics,regions}=pageStub();
  const advanced=new NodeStub('details');advanced.open=false;advanced.append(nodes['advanced-summary']);
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
  await directory.ready;
  const hint=applied=>assert.equal(nodes['advanced-summary'].textContent,applied?'更多篩選（已套用）':'更多篩選');
  hint(false);
  nodes.q.value='Care';topics[0].checked=true;nodes.region.value='taiwan';nodes.month.value='2027-01';
  await nodes.filters.fire('change',{target:nodes.region});hint(false);
  for(const [id,value] of [['country','TW'],['city','臺北'],['from','2026-12-01'],['to','2027-01-03'],...['upcoming','ongoing','ended','unknown','all'].map(value=>['status',value])]) {
    directory.clearFilters();
    nodes[id].value=value;await nodes.filters.fire('input',{target:nodes[id]});
    hint(true);assert.equal(advanced.open,false,'updating the hint never opens advanced filters');
    advanced.open=true;await advanced.fire('toggle');advanced.open=false;await advanced.fire('toggle');
    assert.equal(nodes[id].value,value,'closing does not erase a criterion');hint(true);
    await nodes.filters.fire('reset',{preventDefault(){}});hint(false);
  }
  nodes.from.value='2027-01-03';nodes.to.value='2027-01-02';
  await nodes.filters.fire('change',{target:nodes.to});hint(true);
  assert.equal(nodes['filter-error'].hidden,false);assert.match(nodes['filter-error'].textContent,/不得晚於/);
  assert.equal(advanced.open,false);
  await nodes['empty-clear'].fire('click');hint(false);assert.equal(nodes['filter-error'].hidden,true);
  nodes.country.value='TW';nodes.city.value='臺北';await nodes.filters.fire('change',{target:nodes.country});hint(true);
  regions.find(input=>input.value==='overseas').checked=true;await nodes.filters.fire('change',{target:regions.find(input=>input.value==='overseas')});
  assert.equal(nodes.country.value,'');assert.equal(nodes.city.value,'');hint(false);
  nodes.country.value='DE';nodes.city.value='Düsseldorf';await nodes.filters.fire('change',{target:nodes.country});hint(true);
  nodes.country.value='';await nodes.filters.fire('change',{target:nodes.country});hint(true);
  assert.equal(nodes.city.value,'Düsseldorf','a still-valid city remains applied');
  nodes.city.value='';await nodes.filters.fire('change',{target:nodes.city});hint(false);
  nodes.region.value='taiwan';await nodes.filters.fire('change',{target:nodes.region});
  nodes.country.value='TW';nodes.city.value='臺北';await nodes.filters.fire('change',{target:nodes.country});
  nodes.region.value='overseas';await nodes.filters.fire('change',{target:nodes.region});
  nodes.country.value='DE';await nodes.filters.fire('change',{target:nodes.country});
  assert.equal(nodes.city.value,'');hint(true);
  nodes.country.value='';await nodes.filters.fire('change',{target:nodes.country});hint(false);
  nodes.status.value='all';await directory.load();hint(true);
});

test('filter hints and region choices are initialized even without data and pending loads retain the API guard',async()=>{
  const app=await ui();const {doc,nodes,regions}=pageStub();
  nodes.region.value='overseas';nodes.status.value='all';let resolve;let requests=0;
  const directory=app.createDirectory(doc,{fetcher:()=>{requests++;return new Promise(done=>{resolve=done;});},now:()=>NOW});
  assert.equal(nodes['advanced-summary'].textContent,'更多篩選（已套用）');
  assert.deepEqual(regions.map(input=>input.checked),[false,true]);
  await directory.load();await nodes.retry.fire('click');assert.equal(requests,1,'pending loads cannot multiply API requests');
  resolve({ok:false});await directory.ready;
  assert.equal(nodes['load-error'].hidden,false);assert.equal(nodes['filter-fields'].disabled,true);
  await nodes.filters.fire('reset',{preventDefault(){}});
  assert.equal(nodes['advanced-summary'].textContent,'更多篩選');
  assert.deepEqual(regions.map(input=>input.checked),[false,true]);
  const retry=directory.load();assert.equal(requests,2);
  resolve({ok:true,json:async()=>({...dataset(),events:[],sources:[]})});await retry;
  assert.equal(nodes['load-error'].hidden,true);assert.equal(nodes.empty.hidden,false);
  nodes.status.value='unknown';await nodes.filters.fire('change',{target:nodes.status});
  assert.equal(nodes['advanced-summary'].textContent,'更多篩選（已套用）');
  nodes.region.value='taiwan';await nodes.filters.fire('change',{target:nodes.region});
  assert.deepEqual(regions.map(input=>input.checked),[true,false]);
  assert.deepEqual(nodes.country.children.map(input=>input.value),['']);
  directory.clearFilters();assert.equal(nodes['advanced-summary'].textContent,'更多篩選');
});

test('directory canonical defaults and invalid input/change values fall back to Taiwan without mixed results or facets',async()=>{
  const app=await ui();
  for(const initial of ['', 'all', 'invalid', 'taiwan', 'overseas']) {
    const {doc,nodes,regions}=pageStub();
    nodes.region.value=initial;
    let resolve;
    const directory=app.createDirectory(doc,{fetcher:()=>new Promise(done=>{resolve=done;}),now:()=>NOW});
    const selected=initial==='overseas'?'overseas':'taiwan';
    assert.equal(nodes.region.value,selected,'normalize before data is available');
    assert.deepEqual(regions.filter(input=>input.checked).map(input=>input.value),[selected]);
    resolve({ok:true,json:async()=>dataset()});await directory.ready;
    for(const type of ['input','change']) {
      for(const invalid of ['', 'all', 'unknown', 'TW', 'invalid', 'TAIWAN']) {
        nodes.region.value='overseas';await nodes.filters.fire(type,{target:nodes.region});
        nodes.country.value='DE';nodes.city.value='Düsseldorf';
        nodes.region.value=invalid;await nodes.filters.fire(type,{target:nodes.region});
        assert.equal(nodes.region.value,'taiwan');
        assert.deepEqual(regions.filter(input=>input.checked).map(input=>input.value),['taiwan']);
        assert.deepEqual(nodes.country.children.map(option=>option.value),['','TW']);
        assert.deepEqual(nodes.city.children.map(option=>option.value),['','臺北']);
        assert.equal(nodes.country.value,'');assert.equal(nodes.city.value,'');
        assert.equal(eventRows(nodes['event-list']).length,2);
        assert.doesNotMatch(nodes['event-list'].textContent,/Remote/,'invalid values cannot reach the historical all-region API');
      }
    }
    nodes.region.value='';directory.refresh();
    assert.equal(nodes.region.value,'taiwan');assert.equal(eventRows(nodes['event-list']).length,2);
  }
});

test('canonical hidden input accepts non-bubbling programmatic input and change events',async()=>{
  const app=await ui();const {doc,nodes,regions}=pageStub();
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
  await directory.ready;
  for(const type of ['input','change']) {
    for(const value of ['overseas','','taiwan','all']) {
      nodes.region.value=value;
      await nodes.region.fire(type,{target:nodes.region});
      const canonical=value==='overseas'?'overseas':'taiwan';
      assert.equal(nodes.region.value,canonical);
      assert.deepEqual(regions.filter(input=>input.checked).map(input=>input.value),[canonical]);
      assert.equal(eventRows(nodes['event-list']).length,canonical==='overseas'?1:2);
      assert.deepEqual(nodes.country.children.map(option=>option.value),['',canonical==='overseas'?'DE':'TW']);
    }
  }
});

test('external canonical input handles both bubbling and non-bubbling programmatic input/change',async()=>{
  const app=await ui();const {doc,nodes,regions}=pageStub();
  await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW}).ready;
  for(const type of ['input','change']) {
    for(const bubbles of [true,false]) {
      for(const value of ['overseas','taiwan','','all']) {
        nodes.region.value=value;await nodes.region.fire(type,{target:nodes.region,bubbles});
        const canonical=value==='overseas'?'overseas':'taiwan';
        assert.equal(nodes.region.value,canonical);
        assert.deepEqual(regions.filter(input=>input.checked).map(input=>input.value),[canonical]);
        assert.equal(eventRows(nodes['event-list']).length,canonical==='overseas'?1:2);
        assert.deepEqual(nodes.country.children.map(option=>option.value),['',canonical==='overseas'?'DE':'TW']);
        assert.deepEqual(nodes['month-index'].children.map(button=>button.attributes['data-month']),canonical==='overseas'?['2026-12']:['2026-12','unknown']);
      }
    }
  }
});

test('clear APIs and canceled native reset clear other criteria but preserve either current region',async()=>{
  const app=await ui();
  for(const region of ['taiwan','overseas']) {
    for(const action of ['clearFilters','reset','empty-clear']) {
      const {doc,nodes,topics,regions}=pageStub();
      nodes.region.value=region;
      const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
      await directory.ready;
      Object.assign(nodes.q,{value:'no match'});topics[0].checked=true;
      for(const [id,value] of Object.entries({country:region==='taiwan'?'TW':'DE',city:region==='taiwan'?'臺北':'Düsseldorf',month:'2027-01',from:'2027-01-03',to:'2026-12-01',status:'ended',sort:'title'})) nodes[id].value=value;
      directory.refresh();
      assert.equal(nodes['filter-error'].hidden,false);
      let prevented=false;
      if(action==='reset') await nodes.filters.fire('reset',{preventDefault(){prevented=true;}});
      else if(action==='empty-clear') await nodes['empty-clear'].fire('click');
      else directory.clearFilters();
      if(action==='reset') assert.ok(prevented);
      if(action==='empty-clear') assert.equal(nodes.q.focused,true);
      assert.equal(nodes.region.value,region,`${action} retains ${region}`);
      assert.deepEqual(regions.filter(input=>input.checked).map(input=>input.value),[region]);
      for(const id of ['q','country','city','month','from','to']) assert.equal(nodes[id].value,'',id);
      assert.equal(nodes.status.value,'not-ended');assert.equal(nodes.sort.value,'date-asc');
      assert.ok(topics.every(topic=>!topic.checked));
      assert.equal(nodes['filter-error'].hidden,true);
      assert.equal(nodes['advanced-summary'].textContent,'更多篩選');
      assert.equal(eventRows(nodes['event-list']).length,region==='taiwan'?2:1);
      assert.deepEqual(nodes.country.children.map(option=>option.value),['',region==='taiwan'?'TW':'DE']);
    }
  }
});

test('native region choices and canonical programmatic changes stay synchronized through facets and reset',async()=>{
  const app=await ui();const {doc,nodes,topics,regions}=pageStub();
  nodes.region.value='taiwan';
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
  await directory.ready;
  const selected=value=>assert.deepEqual(regions.map(input=>input.checked),regions.map(input=>input.value===value));
  selected('taiwan');
  assert.equal(eventRows(nodes['event-list']).length,2);
  topics[0].checked=true;
  nodes.country.value='TW';nodes.city.value='臺北';
  for(const type of ['input','change']) {
    regions.find(input=>input.value==='overseas').checked=true;
    await nodes.filters.fire(type,{target:regions.find(input=>input.value==='overseas')});
    assert.equal(nodes.region.value,'overseas');selected('overseas');
    assert.equal(nodes.country.value,'');assert.equal(nodes.city.value,'');
    assert.deepEqual(nodes.country.children.map(option=>option.value),['','DE']);
    assert.ok(topics[0].checked,'region choices never masquerade as topics');
  }
  topics[0].checked=false;directory.refresh();
  assert.equal(eventRows(nodes['event-list']).length,1);
  nodes.country.value='DE';nodes.city.value='Düsseldorf';
  nodes.region.value='taiwan';await nodes.filters.fire('change',{target:nodes.region});
  selected('taiwan');assert.equal(nodes.country.value,'');assert.equal(nodes.city.value,'');
  nodes.region.value='overseas';await nodes.filters.fire('input',{target:nodes.region});selected('overseas');
  nodes.region.value='taiwan';directory.refresh();selected('taiwan');
  await directory.load();selected('taiwan');
  await nodes.filters.fire('reset',{preventDefault(){}});
  selected('taiwan');assert.equal(nodes.region.value,'taiwan');
  assert.ok(topics.every(topic=>!topic.checked));
  assert.equal(eventRows(nodes['event-list']).length,2);
  regions.find(input=>input.value==='taiwan').checked=true;await nodes.filters.fire('change',{target:regions.find(input=>input.value==='taiwan')});
  await nodes['empty-clear'].fire('click');selected('taiwan');assert.equal(nodes.q.focused,true);
});

test('external radio events apply immediately with advanced filters closed and canonical events still synchronize',async()=>{
  const app=await ui();const {doc,nodes,regions,topics}=pageStub();
  const disclosure=new NodeStub('details');disclosure.open=false;
  disclosure.append(nodes['advanced-summary']);
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
  await directory.ready;
  const selected=value=>assert.deepEqual(regions.map(input=>input.checked),regions.map(input=>input.value===value));
  const titles=()=>eventRows(nodes['event-list']).map(row=>walk(row).find(node=>node.tagName==='H3').textContent);
  for(const type of ['input','change']) {
    nodes.sort.value='date-desc';await nodes.sort.fire('change');
    nodes.region.value='taiwan';await nodes.filters.fire(type,{target:nodes.region});selected('taiwan');
    nodes.country.value='TW';nodes.city.value='臺北';
    await nodes.filters.fire('change',{target:nodes.country});
    assert.equal(nodes['advanced-summary'].textContent,'更多篩選（已套用）');
    regions.find(input=>input.value==='overseas').checked=true;
    await regions.find(input=>input.value==='overseas').fire(type,{target:regions.find(input=>input.value==='overseas')}); // No form bubbling for external controls.
    assert.equal(nodes.region.value,'overseas');selected('overseas');
    assert.equal(nodes.country.value,'');assert.equal(nodes.city.value,'');
    assert.deepEqual(nodes.country.children.map(option=>option.value),['','DE']);
    assert.deepEqual(nodes.city.children.map(option=>option.value),['','Düsseldorf']);
    assert.equal(nodes['advanced-summary'].textContent,'更多篩選');
    assert.deepEqual(titles(),['Remote（連結待確認）']);
    assert.equal(disclosure.open,false);
    assert.equal(nodes.sort.value,'date-desc');
    regions[0].checked=true;await regions[0].fire(type,{target:regions[0]});
    selected('taiwan');assert.equal(nodes.region.value,'taiwan');
    assert.deepEqual(titles(),['照護 Care（連結待確認）','照護 Care（連結待確認）']);
    topics[2].checked=true;await nodes.filters.fire('change',{target:topics[2]});
    regions.find(input=>input.value==='taiwan').checked=true;await regions.find(input=>input.value==='taiwan').fire(type,{target:regions.find(input=>input.value==='taiwan')});
    assert.ok(topics[2].checked);assert.equal(eventRows(nodes['event-list']).length,0);
    nodes.q.value='retain';nodes.month.value='2027-01';nodes.from.value='2026-12-01';nodes.to.value='2027-01-03';nodes.status.value='all';
    let prevented=false;
    await nodes.filters.fire('reset',{preventDefault(){prevented=true;}});
    assert.ok(prevented,'cancel native reset so the canonical and associated controls reset together');
    selected('taiwan');assert.equal(nodes.region.value,'taiwan');assert.equal(nodes.sort.value,'date-asc');
    for(const id of ['q','month','from','to','country','city']) assert.equal(nodes[id].value,'',id);
    assert.equal(nodes.status.value,'not-ended');assert.ok(topics.every(topic=>!topic.checked));
    assert.equal(eventRows(nodes['event-list']).length,2);
    assert.equal(nodes['advanced-summary'].textContent,'更多篩選');
  }
  regions.find(input=>input.value==='overseas').checked=true;await regions.find(input=>input.value==='overseas').fire('change',{target:regions.find(input=>input.value==='overseas')});
  await nodes['empty-clear'].fire('click');selected('overseas');assert.equal(nodes.q.focused,true);
  nodes.region.value='taiwan';await nodes.filters.fire('input',{target:nodes.region});selected('taiwan');
  nodes.region.value='overseas';await nodes.filters.fire('change',{target:nodes.region});selected('overseas');
});

test('external region radios disable during every load and failure and enable only after a successful retry',async()=>{
  const app=await ui();const {doc,nodes,regions}=pageStub();
  let resolve;let requests=0;
  const directory=app.createDirectory(doc,{fetcher:()=>{requests++;return new Promise(done=>{resolve=done;});},now:()=>NOW});
  const disabled=value=>{
    assert.deepEqual(regions.map(input=>input.disabled),[value,value]);
    assert.equal(nodes['filter-fields'].disabled,value);assert.equal(nodes.sort.disabled,value);
  };
  disabled(true);
  await directory.load();await nodes.retry.fire('click');assert.equal(requests,1);
  resolve({ok:false});await directory.ready;disabled(true);
  assert.equal(nodes['load-error'].hidden,false);
  const retry=nodes.retry.fire('click');disabled(true);assert.equal(requests,2);
  resolve({ok:true,json:async()=>dataset()});await retry;disabled(false);
  regions.find(input=>input.value==='overseas').checked=true;await regions.find(input=>input.value==='overseas').fire('change',{target:regions.find(input=>input.value==='overseas')});
  assert.equal(nodes.region.value,'overseas');assert.equal(eventRows(nodes['event-list']).length,1);
  const reload=directory.load();disabled(true);
  resolve({ok:false});await reload;disabled(true);
  const recovery=nodes.retry.fire('click');disabled(true);
  resolve({ok:true,json:async()=>dataset()});await recovery;disabled(false);
  assert.equal(nodes.region.value,'overseas');
  assert.deepEqual(regions.map(input=>input.checked),[false,true]);
  assert.equal(eventRows(nodes['event-list']).length,1);
});

test('region segments and compact topic chips retain native focus and 44px targets',async()=>{
  const css=await file('../assets/style.css');
  assert.match(css,/\.region-fields\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/);
  assert.match(css,/\.region-option span\s*\{[^}]*min-height:\s*44px/);
  assert.match(css,/\.region-option input:checked \+ span\s*\{[^}]*background:\s*var\(--primary\)/);
  assert.match(css,/\.region-option input:focus-visible \+ span\s*\{[^}]*outline:/);
  assert.match(css,/\.topic-fields\s*\{[^}]*display:\s*flex[^}]*flex-wrap:\s*wrap/);
  assert.match(css,/\.topic-option span\s*\{[^}]*min-height:\s*44px/);
  const mobile=css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mobile,/\.region-fields\s*\{[^}]*max-width:\s*none/);
});

test('rounded cool timeline controls and cards remain compact without tiny targets',async()=>{
  const css=await file('../assets/style.css');
  const rule=selector=>css.match(new RegExp('(?:^|\\n)'+selector.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'\\s*\\{([^}]+)\\}'))?.[1] || '';
  for(const [name,value] of Object.entries({'radius-control':'12px','radius-row':'12px','radius-small':'10px','radius-pill':'999px'})) assert.ok(css.includes(`--${name}: ${value};`),name);
  for(const selector of ['button, input, select','input, select','.topic-option span','.primary-button']) assert.match(rule(selector),/border-radius:\s*var\(--radius-control\)/,selector);
  for(const selector of ['.region-fields','.region-option span']) assert.match(rule(selector),/border-radius:\s*var\(--radius-pill\)/,selector);
  assert.match(rule('.region-fields'),/max-width:\s*320px/);
  assert.match(rule('.event-row'),/border-radius:\s*var\(--radius-row\)/);
  assert.match(rule('.event-row'),/border:\s*1px solid var\(--line\)/);
  assert.match(rule('.event-row'),/background:\s*var\(--surface\)/);
  assert.match(rule('.event-row'),/padding:\s*12px 18px/);
  for(const selector of ['.event-state','.event-range','.event-place','.notice','.event-warning']) assert.match(rule(selector),/border-radius:\s*var\(--radius-small\)/,selector);
  assert.doesNotMatch(css,/border-radius:\s*[123]px\b/);
  assert.match(rule('.timeline-entries'),/gap:\s*8px/);
  assert.match(rule('.text-button:hover:not(:disabled)'),/background:\s*var\(--wash\)/);
  assert.match(rule('summary'),/border-radius:\s*var\(--radius-control\)/);
});

test('region switch precedes the top filters and stays a 16px full-width mobile row',async()=>{
  const html=await file('../index.html');
  const bar=html.match(/<div class="region-bar">([\s\S]*?)<\/div>/)[1];
  assert.match(bar,/<fieldset class="region-fields">/);
  assert.match(bar,/<legend class="sr-only">展覽地區<\/legend>/);
  assert.ok(html.indexOf('region-bar') < html.indexOf('id="filters"'));
  const css=await file('../assets/style.css');
  assert.match(css,/\.directory-toolbar\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(css,/\.region-fields\s*\{[^}]*margin:\s*0/);
  assert.match(css,/\.region-option span\s*\{[^}]*font-size:\s*16px/);
  assert.match(css,/\.region-option input:disabled \+ span\s*\{[^}]*opacity:/);
  const mobile=css.slice(css.indexOf('@media (max-width: 760px)'));
  assert.match(mobile,/\.region-fields\s*\{[^}]*width:\s*100%[^}]*max-width:\s*none/);
  assert.doesNotMatch(css,/\.region-(?:fields|option)[^{]*\{[^}]*(?:display:\s*none|visibility:\s*hidden)/);
});

test('top filters have no breakpoint-driven sidebar and advanced toggles never reset criteria',async()=>{
  const app=await ui();const {doc,nodes,topics}=pageStub();
  doc.defaultView={matchMedia(){throw new Error('timeline has no sidebar media subscription');}};
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});
  await directory.ready;
  const advanced=new NodeStub('details');advanced.append(nodes['advanced-summary']);
  const values={q:'Care',region:'taiwan',country:'TW',city:'臺北',month:'2027-01',from:'2027-01-03',to:'2027-01-02',status:'all',sort:'title'};
  for(const [id,value] of Object.entries(values)) nodes[id].value=value;
  topics[0].checked=true;topics[2].checked=true;
  await nodes.filters.fire('input',{target:nodes.to});
  assert.match(nodes['filter-error'].textContent,/不得晚於/);
  const count=nodes['result-count'].textContent;
  for(const open of [false,true,false]) {
    advanced.open=open;await advanced.fire('toggle');
    for(const [id,value] of Object.entries(values)) assert.equal(nodes[id].value,value,id);
    assert.ok(topics[0].checked && topics[2].checked);
    assert.equal(nodes['result-count'].textContent,count);assert.equal(nodes['filter-error'].hidden,false);
  }
  await nodes.filters.fire('reset',{preventDefault(){}});
  assert.equal(nodes.q.value,'');assert.equal(nodes.from.value,'');assert.equal(nodes.status.value,'not-ended');
  assert.ok(topics.every(topic=>!topic.checked));
  const source=await file('../assets/app.js');assert.doesNotMatch(source,/filter-disclosure|matchMedia|syncDisclosure/);
});

test('timeline does not require a browser view or optional advanced-summary node',async()=>{
  const app=await ui();
  for(const variant of ['no-view','no-match-media','no-advanced-summary']) {
    const {doc,nodes}=pageStub();
    if(variant==='no-advanced-summary') delete nodes['advanced-summary'];
    if(variant==='no-match-media') doc.defaultView={};
    await app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW}).ready;
    assert.equal(eventRows(nodes['event-list']).length,2);
    assert.equal(nodes['load-error'].hidden,true);
  }
});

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
  assert.match(nodes['result-count'].textContent,/2 \/ 4/);
  assert.equal(eventRows(nodes['event-list']).length,2);
  assert.match(nodes.freshness.textContent,/查核失敗/);
  assert.equal(nodes.country.children.length,2);
  assert.equal(nodes.month.children.length,4);
  assert.match(nodes['event-list'].textContent,/查核失敗/);
});

test('filter controls update results, preserve invalid dates, show empty results and reset criteria within the current region',async()=>{
  const app=await ui();const {doc,nodes,topics}=pageStub();
  const directory=app.createDirectory(doc,{fetcher:async()=>({ok:true,json:async()=>dataset()}),now:()=>NOW});await directory.ready;
  nodes.q.value='does not exist';await nodes.filters.fire('input',{target:nodes.q});
  assert.equal(eventRows(nodes['event-list']).length,0);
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
  assert.equal(eventRows(nodes['event-list']).length,1);
  nodes.region.value='overseas';await nodes.filters.fire('change',{target:nodes.region});
  nodes.country.value='DE';await nodes.filters.fire('change',{target:nodes.country});
  assert.deepEqual(nodes.city.children.map(n=>n.value),['','Düsseldorf']);
  topics[2].checked=true;nodes.region.value='overseas';nodes.month.value='2027-01';nodes.status.value='all';nodes.sort.value='title';
  await nodes['empty-clear'].fire('click');
  for(const id of ['q','country','city','month','from','to'])assert.equal(nodes[id].value,'');
  assert.equal(nodes.region.value,'overseas');
  assert.equal(nodes.status.value,'not-ended');assert.equal(nodes.sort.value,'date-asc');
  assert.ok(topics.every(topic=>!topic.checked));
  assert.equal(eventRows(nodes['event-list']).length,1);
  nodes.sort.value='date-desc';await nodes.sort.fire('change');
  assert.match(eventRows(nodes['event-list'])[0].textContent,/2026-12-01/);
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
    const src=(await file('../index.html')).match(/<script\b[^>]*\bsrc="([^"]+)"/)[1];
    const entryURL=new URL(src,new URL('../index.html',import.meta.url));
    entryURL.searchParams.set('test-entry','browser');
    const entry=await import(entryURL.href);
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
