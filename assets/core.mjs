
export const TOPICS = ['輔具', '長照', '遠距醫療', '智慧醫療'];
export function safeURL(value) {
  if (typeof value !== 'string') return null;
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

export function isDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}
export function localDate(timezone, now = new Date()) {
  if (!timezone) return null;
  try {
    const parts = new Intl.DateTimeFormat('en-US', {timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(now);
    const p = Object.fromEntries(parts.map(part => [part.type, part.value]));
    return `${p.year}-${p.month}-${p.day}`;
  } catch { return null; }
}
export function eventStatus(event, now = new Date()) {
  if (!isDate(event.start_date) || !isDate(event.end_date) || event.end_date < event.start_date) return 'unknown';
  const today = localDate(event.timezone, now);
  if (!today) return 'unknown';
  if (event.end_date < today) return 'ended';
  return event.start_date > today ? 'upcoming' : 'ongoing';
}

export function validateFilters(filters) {
  if ((filters.from && !isDate(filters.from)) || (filters.to && !isDate(filters.to))) return '請輸入有效日期（年－月－日）。';
  if (filters.from && filters.to && filters.from > filters.to) return '開始日期不得晚於結束日期，請調整日期範圍。';
  if (filters.month && !isDate(`${filters.month}-01`)) return '請選擇有效月份。';
  return '';
}

export function filterEvents(events, filters = {}, now = new Date()) {
  const error = validateFilters(filters);
  if (error) return {events:[], error};
  const q = String(filters.q || '').trim().normalize('NFKC').toLocaleLowerCase();
  let monthEnd;
  if (filters.month) {
    const [year,month] = filters.month.split('-').map(Number);
    monthEnd = `${filters.month}-${new Date(Date.UTC(year, month, 0)).getUTCDate()}`;
  }
  const list = events.filter(event => {
    const status = eventStatus(event, now);
    const requested = filters.status || 'not-ended';
    if (requested === 'not-ended' && status === 'ended') return false;
    if (!['not-ended','all'].includes(requested) && requested !== status) return false;
    if (q && ![event.title,event.title_original,event.country,event.city,event.venue,event.summary,event.organizer,...(event.topics || [])].join(' ').normalize('NFKC').toLocaleLowerCase().includes(q)) return false;
    if (filters.topics?.length && !filters.topics.some(topic => event.topics?.includes(topic))) return false;
    if (filters.region === 'taiwan' && event.country_code !== 'TW') return false;
    if (filters.region === 'overseas' && (!event.country_code || event.country_code === 'TW')) return false;
    if (filters.country && event.country_code !== filters.country) return false;
    if (filters.city && event.city !== filters.city) return false;
    if (filters.from || filters.to || filters.month) {
      if (!isDate(event.start_date) || !isDate(event.end_date) || event.start_date > event.end_date) return false;
      if (filters.from && event.end_date < filters.from) return false;
      if (filters.to && event.start_date > filters.to) return false;
      if (filters.month && (event.end_date < `${filters.month}-01` || event.start_date > monthEnd)) return false;
    }
    return true;
  });
  const compare = (a,b) => String(a || '').localeCompare(String(b || ''), 'zh-Hant');
  list.sort((a,b) => {
    if (filters.sort === 'title') return compare(a.title,b.title);
    if (filters.sort === 'verified') return compare(b.last_verified_at,a.last_verified_at) || compare(a.id,b.id);
    const av = isDate(a.start_date), bv = isDate(b.start_date);
    if (av !== bv) return av ? -1 : 1;
    return (filters.sort === 'date-desc' ? -1 : 1) * compare(a.start_date,b.start_date) || compare(a.title,b.title) || compare(a.id,b.id);
  });
  return {events:list,error:''};
}

export function getFacets(events, country = '') {
  const countries = new Map();
  const cities = new Set();
  const months = new Set();
  for (const event of events) {
    if (event.country_code && event.country) countries.set(event.country_code,event.country);
    if ((!country || event.country_code === country) && event.city) cities.add(event.city);
    if (!isDate(event.start_date) || !isDate(event.end_date) || event.start_date > event.end_date) continue;
    const [sy,sm] = event.start_date.split('-').map(Number);
    const [ey,em] = event.end_date.split('-').map(Number);
    for (let cursor = sy*12+sm-1; cursor <= ey*12+em-1; cursor++) {
      months.add(`${String(Math.floor(cursor/12)).padStart(4,'0')}-${String(cursor%12+1).padStart(2,'0')}`);
    }
  }
  return {countries:[...countries].map(([code,name])=>({code,name})).sort((a,b)=>a.name.localeCompare(b.name,'zh-Hant')),cities:[...cities].sort((a,b)=>a.localeCompare(b,'zh-Hant')),months:[...months].sort()};
}

const validHours = value => Number.isFinite(value) && value >= 0;
export function freshnessPolicy(data) {
  const intervalHours = data.refresh_interval_hours;
  const graceHours = data.freshness_grace_hours;
  return !validHours(intervalHours) || !validHours(graceHours) || !Number.isFinite(intervalHours + graceHours)
    ? {intervalHours:null,graceHours:null,maxAgeHours:48}
    : {intervalHours,graceHours,maxAgeHours:intervalHours + graceHours};
}
export function isStale(timestamp, now = new Date(), maxAgeHours = 48) {
  if (!timestamp) return true;
  if (!validHours(maxAgeHours)) maxAgeHours = 48;
  const milliseconds = new Date(timestamp).getTime();
  return !Number.isFinite(milliseconds) || milliseconds > now.getTime() || (now.getTime() - milliseconds) / (60*60*1000) > maxAgeHours;
}
export function dataHealth(data, now = new Date()) {
  const sources = data.sources || [];
  const failed = sources.filter(source=>source.status !== 'ok').length;
  return {stale:isStale(data.last_success_at,now,freshnessPolicy(data).maxAgeHours),failed,total:sources.length,successful:sources.length-failed,neverSucceeded:!data.last_success_at};
}

export function validateData(data) {
  const textFieldsValid = (record, fields)=>fields.every(field=>record[field] == null || typeof record[field] === 'string');
  if (!data || data.schema_version !== 1 || !Array.isArray(data.events) || !Array.isArray(data.sources) ||
    data.events.some(event=>!event || typeof event.id !== 'string' || typeof event.title !== 'string' || typeof event.source_id !== 'string' || !Array.isArray(event.topics) || event.topics.some(topic=>typeof topic !== 'string') || !textFieldsValid(event,['title_original','start_date','end_date','timezone','country','country_code','city','venue','summary','official_url','source_url','organizer','last_verified_at','first_seen_at','source_status'])) ||
    data.sources.some(source=>!source || typeof source.id !== 'string' || !['ok','error'].includes(source.status) || !textFieldsValid(source,['name','url','last_attempt_at','last_success_at','error']))) {
    throw new Error('展覽資料格式不符，請稍後重新載入。');
  }
  return data;
}
export async function loadEvents(fetcher = globalThis.fetch) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(),15000);
  try {
    let response, data;
    try {
      response = await fetcher('./data/events.json',{cache:'no-store',signal:controller.signal});
      if (!response.ok) throw new Error('HTTP');
      data = await response.json();
    } catch { throw new Error('無法讀取展覽資料，請確認網路連線後重試。'); }
    return validateData(data);
  } finally { clearTimeout(timer); }
}
