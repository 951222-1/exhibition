import {safeURL, isDate, eventStatus, isStale, freshnessPolicy, dataHealth, filterEvents, getFacets, loadEvents} from './core.mjs?v=timeline-1';

export function renderSources(doc, data, now = new Date()) {
  const health = dataHealth(data,now);
  const {intervalHours,graceHours,maxAgeHours} = freshnessPolicy(data);
  const times = [];
  for (const [label,value] of [['最近部分成功（至少一來源）',data.last_success_at],['最近全部成功（所有來源）',data.last_full_success_at],['檔案產生時間（非查核成功時間）',data.generated_at]]) {
    times.push(element(doc,'dt','',label),element(doc,'dd','',instant(value)));
  }
  const cadence = intervalHours === null
    ? `未提供有效更新週期，沿用舊版 ${duration(maxAgeHours)}新鮮度門檻。`
    : `${intervalHours === 168 ? '每週更新' : `每 ${duration(intervalHours)}更新`}；寬限 ${graceHours} 小時；超過 ${duration(maxAgeHours)}無成功查核才標示過期。`;
  times.push(element(doc,'dt','','更新週期與新鮮度'),element(doc,'dd','',cadence));
  if (data.discovery?.mode === 'official_catalogs' && Array.isArray(data.discovery.catalogs)) {
    const count = value=>Number.isSafeInteger(value) && value >= 0 ? value : 0;
    const pending = Array.isArray(data.discovery.candidates) ? data.discovery.candidates.length : 0;
    times.push(element(doc,'dt','','官方名錄探索（非全網搜尋）'),element(doc,'dd','',`每週一臺灣時間 08:17 執行；本次新增 ${count(data.discovery.new_events)} 筆，待確認 ${pending} 筆（未上架）。`));
    for (const catalog of data.discovery.catalogs) {
      if (!catalog || typeof catalog.name !== 'string') continue;
      const label=element(doc,'dt');
      label.append(externalLink(doc,catalog.name,catalog.url));
      const state=catalog.status==='ok' ? '本次掃描成功' : '本次未完整完成';
      times.push(label,element(doc,'dd','',`${state} · 成功讀取 ${count(catalog.pages_checked)} 頁；最後完整成功：${instant(catalog.last_success_at)}`));
    }
  }
  const sources = data.sources.map(source => {
    const entry = element(doc,'section','source-entry');
    const heading = element(doc,'h3');
    heading.append(externalLink(doc,source.name || source.id,source.url));
    const count = data.events.filter(event=>event.source_id === source.id).length;
    entry.append(heading,element(doc,'p',source.status === 'ok' ? '' : 'source-error',source.status === 'ok' ? `本次查核成功 · 收錄 ${count} 筆展覽` : `本次查核失敗 · 保留 ${count} 筆展覽，請至官方網站確認。`));
    entry.append(element(doc,'p','',`最近嘗試：${source.last_attempt_at ? instant(source.last_attempt_at) : '尚無執行紀錄'}`),element(doc,'p','',`最後成功：${instant(source.last_success_at)}`));
    if (isStale(source.last_success_at,now,maxAgeHours)) entry.append(element(doc,'p','source-error',staleMessage(maxAgeHours)));
    return entry;
  });
  return {summary:`${health.successful} / ${health.total} 來源本次查核成功`,sources,times};
}

const STATUS_LABELS = {upcoming:'尚未開始',ongoing:'展出中',ended:'已結束',unknown:'日期待確認'};

function element(doc, tag, className = '', text) {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function externalLink(doc, title, value, className = '') {
  const url = safeURL(value);
  if (!url) return element(doc,'span',className,`${title}（連結待確認）`);
  const link = element(doc,'a',className,title);
  link.href = url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.setAttribute('aria-label',`${title}（另開視窗）`);
  return link;
}

function instant(value) {
  if (!value || !Number.isFinite(new Date(value).getTime())) return '尚無成功紀錄';
  return `${new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(value))}（臺灣時間）`;
}

function duration(hours) {
  return hours >= 72 && hours % 24 === 0 ? `${hours / 24} 天` : `${hours} 小時`;
}

function staleMessage(maxAgeHours) {
  const hours = Number.isFinite(maxAgeHours) && maxAgeHours >= 0 ? maxAgeHours : 48;
  return `資料可能過期：超過 ${duration(hours)} 無成功查核，或成功時間缺漏、無效或在未來；請以官方公告為準。`;
}

export function renderEvent(doc, event, now = new Date(), maxAgeHours = 48) {
  const row = element(doc,'article','event-row');
  row.setAttribute('data-id',event.id);
  const datesKnown = isDate(event.start_date) && isDate(event.end_date) && event.start_date <= event.end_date;
  const content = element(doc,'div','event-content');
  const status = eventStatus(event,now);
  const kicker = element(doc,'div','event-kicker');
  kicker.append(element(doc,'span',`event-state event-state--${status}`,STATUS_LABELS[status]));
  for (const topic of event.topics || []) kicker.append(element(doc,'span','event-topic',topic));
  const heading = element(doc,'h3');
  heading.append(externalLink(doc,event.title,event.official_url));
  content.append(kicker,heading);
  const facts = element(doc,'div','event-facts');
  const range = element(doc,'p','event-range');
  range.append(element(doc,'span','fact-label','展期'));
  if (datesKnown) {
    const start = element(doc,'time','',event.start_date); start.dateTime = event.start_date;
    const end = element(doc,'time','',event.end_date); end.dateTime = event.end_date;
    range.append(start,element(doc,'span','',' — '),end);
  } else range.append(element(doc,'span','','日期待確認'));
  const location = element(doc,'div','event-place');
  const locality = element(doc,'p','event-location');
  locality.append(element(doc,'span','fact-label','地點'),element(doc,'span','',[event.country,event.city].filter(Boolean).join(' · ') || '地點待公布'));
  location.append(locality,element(doc,'p','event-venue',event.venue || '場地待公布'));
  facts.append(range,location);
  content.append(facts);
  const actions = element(doc,'div','event-actions');
  actions.append(externalLink(doc,'官方網站',event.official_url),externalLink(doc,'公告來源',event.source_url));
  const details = element(doc,'details','event-details');
  details.append(element(doc,'summary','','更多資訊'));
  if (event.title_original && event.title_original !== event.title) details.append(element(doc,'p','event-original',event.title_original));
  if (event.summary) details.append(element(doc,'p','event-summary',event.summary));
  details.append(element(doc,'p','event-timezone',`展覽當地日期 · ${event.timezone || '時區待確認'}`));
  const meta = element(doc,'div','event-meta');
  if (event.organizer) meta.append(element(doc,'span','',`主辦：${event.organizer}`));
  meta.append(element(doc,'span','event-verified',`最後成功查核：${instant(event.last_verified_at)}`));
  details.append(meta);
  content.append(actions,details);
  const warnings = [];
  if (isStale(event.last_verified_at,now,maxAgeHours)) warnings.push(staleMessage(maxAgeHours));
  if (event.source_status === 'error') warnings.push('本來源本次查核失敗，顯示上次成功資料。');
  if (warnings.length) content.append(element(doc,'p','event-warning',warnings.join(' ')));
  row.append(content);
  return row;
}

// Input is already ordered by core.filterEvents; preserve that order inside each month.
export function groupTimeline(events, sort = 'date-asc') {
  const months = new Map();
  for (const event of events) {
    const known = isDate(event.start_date) && isDate(event.end_date) && event.start_date <= event.end_date;
    const month = known ? event.start_date.slice(0,7) : 'unknown';
    if (!months.has(month)) months.set(month,[]);
    months.get(month).push(event);
  }
  return [...months.keys()].sort((a,b)=>{
    if (a === 'unknown') return 1;
    if (b === 'unknown') return -1;
    return (sort === 'date-desc' ? -1 : 1) * a.localeCompare(b);
  }).map(month=>({month,label:month === 'unknown' ? '日期待確認' : `${month.slice(0,4)} 年 ${Number(month.slice(5))} 月`,events:months.get(month)}));
}

export function renderTimeline(doc, events, {sort = 'date-asc', now = new Date(), maxAgeHours = 48} = {}) {
  const sections = [], buttons = [];
  for (const group of groupTimeline(events,sort)) {
    const section = element(doc,'section','timeline-group');
    section.id = `timeline-${group.month}`;
    section.setAttribute('data-month',group.month);
    section.setAttribute('tabindex','-1');
    const heading = element(doc,'h3','timeline-heading',group.label);
    heading.id = `timeline-heading-${group.month}`;
    section.setAttribute('aria-labelledby',heading.id);
    const header = element(doc,'div','timeline-header');
    header.append(heading,element(doc,'span','month-count',`${group.events.length} 場展覽`));
    const entries = element(doc,'div','timeline-entries');
    entries.append(...group.events.map(event=>renderEvent(doc,event,now,maxAgeHours)));
    section.append(header,entries);
    const button = element(doc,'button');
    button.type = 'button';
    button.setAttribute('data-month',group.month);
    button.setAttribute('aria-controls',section.id);
    button.setAttribute('aria-label',`跳至${group.label}，${group.events.length} 場展覽`);
    button.append(element(doc,'span','',group.label),element(doc,'span','month-total',group.events.length));
    button.addEventListener('click',()=>{
      section.focus({preventScroll:true});
      section.scrollIntoView({block:'start'});
    });
    sections.push(section);
    buttons.push(button);
  }
  return {sections,buttons};
}

export function createDirectory(doc, {fetcher = globalThis.fetch, now = ()=>new Date()} = {}) {
  const get = id=>doc.getElementById(id);
  let data = null;
  let pending = false;
  function setMenu(id, label, items) {
    const select = get(id);
    const selected = select.value;
    const choices = [{value:'',label},...items];
    select.replaceChildren(...choices.map(choice=>{
      const option = element(doc,'option','',choice.label);
      option.value = choice.value;
      return option;
    }));
    select.value = choices.some(choice=>choice.value === selected) ? selected : '';
  }
  const topicInputs = [...doc.querySelectorAll('input[name="topic"]')];
  const regionInputs = [...doc.querySelectorAll('input[name="region-choice"]')];
  function syncRegion() {
    if (!['taiwan','overseas'].includes(get('region').value)) get('region').value = 'taiwan';
    for (const input of regionInputs) input.checked = input.value === get('region').value;
  }
  const filterNames = ['q','region','country','city','month','from','to','status','sort'];
  function menus() {
    syncRegion();
    if (!data) return;
    const region = get('region').value;
    const events = data.events.filter(event=>region === 'taiwan' ? event.country_code === 'TW' : event.country_code && event.country_code !== 'TW');
    const facets = getFacets(events);
    setMenu('country','所有國家',facets.countries.map(country=>({value:country.code,label:country.name})));
    setMenu('city','所有城市',getFacets(events,get('country').value).cities.map(city=>({value:city,label:city})));
    setMenu('month','不限月份',getFacets(data.events).months.map(month=>({value:month,label:month.replace('-',' 年 ')+' 月'})));
  }
  function refresh() {
    syncRegion();
    const advancedSummary = get('advanced-summary');
    if (advancedSummary) {
      const applied = ['country','city','from','to'].some(id=>get(id).value !== '') || get('status').value !== 'not-ended';
      advancedSummary.textContent = applied ? '更多篩選（已套用）' : '更多篩選';
    }
    if (!data) return;
    const current = now();
    const {maxAgeHours} = freshnessPolicy(data);
    const filters = Object.fromEntries(filterNames.map(name=>[name,get(name).value]));
    filters.topics = topicInputs.filter(input=>input.checked).map(input=>input.value);
    const nativeInvalid = ['from','to'].some(id=>get(id).validity?.badInput);
    const result = nativeInvalid ? {events:[],error:'請輸入有效日期（年－月－日）。'} : filterEvents(data.events,filters,current);
    get('filter-error').textContent = result.error;
    get('filter-error').hidden = !result.error;
    for (const id of ['from','to']) get(id).setAttribute('aria-invalid',result.error ? 'true' : 'false');
    const failed = new Set(data.sources.filter(source=>source.status === 'error').map(source=>source.id));
    const view = renderTimeline(doc,result.events.map(event=>({...event,source_status:failed.has(event.source_id) ? 'error' : event.source_status})),{sort:filters.sort,now:current,maxAgeHours});
    get('event-list').replaceChildren(...view.sections);
    get('month-index').replaceChildren(...view.buttons);
    get('month-rail').hidden = !view.sections.length;
    get('directory-title').textContent = filters.region === 'taiwan' ? '臺灣展覽' : '國外展覽';
    get('result-count').textContent = result.error ? '請修正日期條件後查找。' : `已顯示 ${result.events.length} / ${data.events.length} 筆展覽`;
    get('empty').hidden = !!result.error || result.events.length > 0;
    get('empty-title').textContent = data.events.length ? '沒有符合條件的展覽' : '目前尚無已確認的展覽';
    get('empty-message').textContent = data.events.length ? '試著放寬日期、地區或關鍵字，或清除篩選重新查找。' : '官方來源目前沒有可列入的展覽資料；請查看下方來源狀態，或稍後再訪。';
    get('empty-clear').hidden = data.events.length === 0;
    const sources = renderSources(doc,data,current);
    get('sources-summary').textContent = sources.summary;
    get('update-times').replaceChildren(...sources.times);
    get('source-list').replaceChildren(...sources.sources);
    const health = dataHealth(data,current);
    const note = get('freshness');
    const messages = [];
    const discoveryIncomplete = data.discovery?.mode === 'official_catalogs' && data.discovery.status !== 'ok';
    if (discoveryIncomplete) messages.push('官方名錄探索未完整完成；未確認的新展覽不會自動上架。');
    if (health.neverSucceeded) messages.push('尚無成功更新紀錄，請以官方網站確認展覽資訊。');
    else if (health.stale) messages.push(staleMessage(maxAgeHours));
    if (health.failed) messages.push(`${health.failed} / ${health.total} 個來源本次查核失敗；保留上次成功資料。`);
    if (!messages.length) messages.push(`最近至少一來源成功：${instant(data.last_success_at)}。`);
    note.textContent = messages.join(' ');
    note.className = health.stale || health.failed || discoveryIncomplete ? 'notice notice--warning' : 'notice';
    note.hidden = false;
  }
  async function load() {
    if (pending) return;
    pending = true;
    // Invalidate the old view before awaiting; programmatic refresh/reset cannot revive it.
    data = null;
    get('month-index').replaceChildren();
    get('month-rail').hidden = true;
    get('filter-error').textContent = '';
    get('filter-error').hidden = true;
    get('loading').hidden = false;
    get('load-error').hidden = true;
    get('empty').hidden = true;
    get('freshness').hidden = true;
    get('filter-fields').disabled = true;
    get('sort').disabled = true;
    for (const input of regionInputs) input.disabled = true;
    get('retry').disabled = true;
    get('event-list').setAttribute('aria-busy','true');
    get('event-list').replaceChildren();
    get('result-count').textContent = '正在讀取官方來源資料…';
    try {
      data = await loadEvents(fetcher);
      menus();
      get('filter-fields').disabled = false;
      get('sort').disabled = false;
      for (const input of regionInputs) input.disabled = false;
      refresh();
    } catch (error) {
      data = null;
      get('load-error').hidden = false;
      get('load-error-message').textContent = error.message || '無法讀取展覽資料，請稍後重試。';
      get('result-count').textContent = '資料載入失敗，請重新載入。';
      get('sources-summary').textContent = '無法讀取來源狀態';
      get('source-list').replaceChildren();
      get('update-times').replaceChildren();
    } finally {
      pending = false;
      get('loading').hidden = true;
      get('retry').disabled = false;
      get('event-list').setAttribute('aria-busy','false');
    }
  }
  function clearFilters() {
    // Region is the active directory, not a disposable search criterion.
    for (const name of filterNames.filter(name=>name !== 'region')) get(name).value = name === 'status' ? 'not-ended' : name === 'sort' ? 'date-asc' : '';
    for (const input of topicInputs) input.checked = false;
    menus();
    refresh();
  }
  function change(event) {
    if (regionInputs.includes(event.target) && event.target.checked) {
      get('region').value = event.target.value;
      menus();
    }
    if (event.target === get('region') || event.target === get('country')) menus();
    refresh();
  }
  get('filters').addEventListener('submit',event=>event.preventDefault());
  get('filters').addEventListener('input',change);
  get('filters').addEventListener('change',change);
  // Canonical state is external too: form association does not change event ancestry.
  for (const type of ['input','change']) get('region').addEventListener(type,change);
  // External form association does not make radio events bubble through the form.
  for (const input of regionInputs) {
    input.addEventListener('input',change);
    input.addEventListener('change',change);
  }
  get('filters').addEventListener('reset',event=>{event.preventDefault();clearFilters();});
  get('sort').addEventListener('change',refresh);
  get('empty-clear').addEventListener('click',()=>{clearFilters();get('q').focus();});
  get('retry').addEventListener('click',load);
  refresh();
  return {load,refresh,clearFilters,ready:load()};
}

export const directory = typeof document !== 'undefined' ? createDirectory(document) : null;
