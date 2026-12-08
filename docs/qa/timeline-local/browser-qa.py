import base64
import json
from pathlib import Path
import struct
import sys
import time
import urllib.request
from urllib.parse import quote
# Run with the documented Python314 + websocket-client QA environment.
import websocket  # pyright: ignore[reportMissingImports]

url, output = sys.argv[1:3]
before = '--before' in sys.argv
out = Path(output)
out.mkdir(parents=True, exist_ok=True)
base = 'http://127.0.0.1:9335'
request = urllib.request.Request(base + '/json/new?about:blank', method='PUT')
tab = json.loads(urllib.request.urlopen(request, timeout=10).read())
ws = websocket.create_connection(tab['webSocketDebuggerUrl'], suppress_origin=True, timeout=30)
sequence = 0
checks = []
views = []

def call(method, params=None):
    global sequence
    sequence += 1
    ws.send(json.dumps({'id': sequence, 'method': method, 'params': params or {}}))
    while True:
        message = json.loads(ws.recv())
        if message.get('id') == sequence:
            if 'error' in message:
                raise RuntimeError(message['error'])
            return message.get('result', {})

def js(expression):
    result = call('Runtime.evaluate', {'expression': expression, 'awaitPromise': True, 'returnByValue': True})
    if result.get('exceptionDetails'):
        raise RuntimeError(result['exceptionDetails'])
    return result.get('result', {}).get('value')

def check(name, passed, details=None):
    checks.append({'name': name, 'passed': bool(passed), 'details': details})
    if not passed:
        raise AssertionError(name + ': ' + json.dumps(details, ensure_ascii=True))

def wait_ready():
    end = time.monotonic() + 30
    while time.monotonic() < end:
        if js('!!window.__qaDirectory && document.querySelectorAll(".event-row").length > 0 && !document.getElementById("filter-fields").disabled'):
            return
        time.sleep(0.1)
    raise TimeoutError('Directory did not become ready')

def set_value(selector, value, event='change'):
    return js(f'''(() => {{const e=document.querySelector({json.dumps(selector)});e.value={json.dumps(value)};e.dispatchEvent(new Event({json.dumps(event)},{{bubbles:true}}));return e.value;}})()''')

def reset():
    js("document.getElementById('clear-filters').click();window.scrollTo(0,0)")

def click_region(value):
    rect = js(f'''(() => {{const e=[...document.querySelectorAll('input[name="region-choice"]')].find(e=>e.value==={json.dumps(value)});const label=e.closest('label');label.scrollIntoView({{block:'nearest'}});const r=label.getBoundingClientRect();return {{x:r.x+r.width/2,y:r.y+r.height/2}};}})()''')
    for event in ('mousePressed', 'mouseReleased'):
        call('Input.dispatchMouseEvent', {'type': event, 'x': rect['x'], 'y': rect['y'], 'button': 'left', 'clickCount': 1})

hook = '''window.__qaErrors=[];window.__qaMode='normal';window.__qaFetches=0;
addEventListener('error',e=>window.__qaErrors.push(e.message));
addEventListener('unhandledrejection',e=>window.__qaErrors.push(String(e.reason)));
const originalFetch=window.fetch.bind(window);
window.fetch=async(...args)=>{
 if (!String(args[0]).includes('data/events.json')) return originalFetch(...args);
 window.__qaFetches++;
 if(window.__qaDelay) await new Promise(r=>setTimeout(r,400));
 const mode=window.__qaMode;
 if(mode==='failure') throw new Error('QA simulated offline');
 if(mode==='slow') await new Promise(r=>setTimeout(r,600));
 const response=await originalFetch(...args);
 const data=await response.clone().json();window.__qaPayload=structuredClone(data);
 if(mode==='stale'){
  data.last_success_at='2020-01-01T00:00:00Z';data.last_full_success_at='2020-01-01T00:00:00Z';
  data.events.forEach(e=>e.last_verified_at='2020-01-01T00:00:00Z');
  data.sources.forEach(s=>s.last_success_at='2020-01-01T00:00:00Z');
 }
 if(mode==='source-error'){data.sources[0].status='error';data.events.filter(e=>e.source_id===data.sources[0].id).forEach(e=>e.source_status='error');}
 return mode==='normal'||mode==='slow'?response:new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
};'''


def arrow(key, number):
    for event in ['keyDown','keyUp']:
        call('Input.dispatchKeyEvent', {'type':event,'key':key,'code':key,'windowsVirtualKeyCode':number})

def contrast_pairs():
    import re
    def rgba(value):
        values = [float(x) for x in re.findall(r'[\d.]+',value)]
        if len(values)==3: values.append(1.0)
        if len(values)!=4: raise ValueError(value)
        return values
    def blend(front, back):
        return [front[i]*front[3]+back[i]*(1-front[3]) for i in range(3)]+[1.0]
    def luminance(color):
        linear=[c/255/12.92 if c/255<=0.04045 else ((c/255+0.055)/1.055)**2.4 for c in color[:3]]
        return sum(a*b for a,b in zip(linear,[0.2126,0.7152,0.0722]))
    records=js('''(() => {
      const selectors=['body','.brand a','.brand span','.masthead-note','#page-title','.intro-note','#freshness','#filter-title','.field label','.label-note','.topic-option span','.region-option input:checked + span','.region-option input:not(:checked) + span','#q','#country','#sort','#clear-filters','#result-count','.event-row h3 a','.event-row h4 a','#month-index button','.timeline-heading','.event-state','.event-topic','.date-month','.date-day','.date-through','.event-range','.event-location','.event-venue','.event-actions > a','.event-details summary','.event-warning','#load-error-message','.disclaimer','footer'];
      return selectors.flatMap(selector=>[...document.querySelectorAll(selector)].filter(e=>e.checkVisibility()).slice(0,3).map(e=>{
        const style=getComputedStyle(e),backgrounds=[];
        for(let n=e;n;n=n.parentElement) backgrounds.push(getComputedStyle(n).backgroundColor);
        return {selector,text:e.innerText.slice(0,70),color:style.color,backgrounds,fontSize:style.fontSize,fontWeight:style.fontWeight};
      }));
    })()''')
    for record in records:
        background=[255,255,255,1.0]
        for color in reversed(record['backgrounds']): background=blend(rgba(color),background)
        foreground=blend(rgba(record['color']),background)
        a,b=sorted([luminance(foreground),luminance(background)])
        record['ratio']=round((b+0.05)/(a+0.05),3)
        record['passed']=record['ratio']>=4.5
    return records

def snapshot():
    return js('''(() => {
      const data=window.__qaPayload, core=window.__qaCore, get=id=>document.getElementById(id);
      const filters=Object.fromEntries(['q','region','country','city','month','from','to','status','sort'].map(k=>[k,get(k).value]));
      filters.topics=[...document.querySelectorAll('input[name=topic]:checked')].map(e=>e.value);
      const result=core.filterEvents(data.events,filters,new Date());
      const find=row=>data.events.find(e=>e.id===row.getAttribute('data-id')) || data.events.find(e=>new URL(e.official_url).href===row.querySelector('h3 a,h4 a').href && e.title===row.querySelector('h3 a,h4 a').textContent);
      const rows=[...document.querySelectorAll('.event-row')],shown=rows.map(find);
      const key=e=>core.isDate(e.start_date)&&core.isDate(e.end_date)&&e.start_date<=e.end_date?e.start_date.slice(0,7):'unknown';
      const expectedKeys=[...new Set(result.events.map(key))].sort((a,b)=>a==='unknown'?1:b==='unknown'?-1:filters.sort==='date-desc'?b.localeCompare(a):a.localeCompare(b));
      const groups=[...document.querySelectorAll('section.timeline-group[data-month]')].map(e=>({month:e.dataset.month,id:e.id,ids:[...e.querySelectorAll('.event-row')].map(row=>find(row)?.id)}));
      return {region:filters.region,checked:[...document.querySelectorAll('input[name=region-choice]:checked')].map(e=>e.value),ids:shown.map(e=>e?.id),expectedIds:result.events.map(e=>e.id),countries:[...new Set(shown.map(e=>e?.country_code))],groups,expectedGroups:expectedKeys.map(month=>({month,ids:result.events.filter(e=>key(e)===month).map(e=>e.id)})),overflow:document.documentElement.scrollWidth>innerWidth};
    })()''')

def correct_results(state):
    return sorted(state['ids'])==sorted(state['expectedIds']) and len(set(state['ids']))==len(state['ids'])

def correct_groups(state):
    return [{'month':g['month'],'ids':g['ids']} for g in state['groups']]==state['expectedGroups']

def click(selector):
    point=js(f'''(() => {{let e=document.querySelector({json.dumps(selector)});if(e?.matches('input[type=radio]'))e=e.labels[0];if(!e)throw new Error('missing '+{json.dumps(selector)});e.scrollIntoView({{block:'center'}});const r=e.getBoundingClientRect();return {{x:r.x+r.width/2,y:r.y+r.height/2,visible:e.checkVisibility()}};}})()''')
    if not point['visible']: raise AssertionError('Control not visible: '+selector)
    for kind in ['mousePressed','mouseReleased']:
        call('Input.dispatchMouseEvent',{'type':kind,'x':point['x'],'y':point['y'],'button':'left','clickCount':1})

def open_advanced():
    if not js("document.getElementById('advanced-summary').parentElement.open"):
        click('#advanced-summary')

try:
    call('Page.enable');call('Runtime.enable')
    hook=hook.replace("return mode==='normal'||mode==='slow'?response:new Response", "if(mode==='unknown'){data.events.push({...data.events[0],id:'qa-unknown',title:'QA日期待確認',start_date:null,end_date:null,country:'臺灣',country_code:'TW'});data.events.push({...data.events[0],id:'qa-invalid-end',title:'QA無效日期',start_date:'2027-06-01',end_date:'2027-02-30',country:'臺灣',country_code:'TW'});window.__qaPayload=structuredClone(data);}return mode==='normal'||mode==='slow'?response:new Response")
    call('Page.addScriptToEvaluateOnNewDocument',{'source':hook})
    call('Emulation.setDeviceMetricsOverride',{'width':1280,'height':900,'deviceScaleFactor':1,'mobile':False})
    call('Page.navigate',{'url':url})
    end=time.monotonic()+30
    while time.monotonic()<end:
        if js('!!window.__qaPayload && !!document.querySelector(".event-row")'):break
        time.sleep(.1)
    js("(async()=>{const entry=document.querySelector('script[type=module]').src;window.__qaCore=await import(new URL('core.mjs'+new URL(entry).search,entry));window.__qaDirectory=(await import(entry)).directory;await window.__qaDirectory.ready;return true})()")
    wait_ready()
    state=snapshot()
    check('default-taiwan-current-date-not-ended',state['region']=='taiwan' and state['checked']==['taiwan'] and correct_results(state),state)
    if not before:
        check('release-token',js("document.querySelector('script[type=module]').src.includes('timeline-1')"))
        check('timeline-default-groups',correct_groups(state),state)
        check('production-no-preview-ui',js("!document.querySelector('input[name=layout]')&&!document.body.innerText.includes('本機設計預覽')&&!document.getElementById('filter-disclosure')"))
    for width,height in [(1280,900),(1366,768),(1024,768),(924,526),(390,844),(320,780)]:
        call('Emulation.setDeviceMetricsOverride',{'width':width,'height':height,'deviceScaleFactor':1,'mobile':width<760})
        reset();click_region('taiwan');js('window.scrollTo(0,0)');time.sleep(.1)
        prefix=f'{width}x{height}'
        dims=js("({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,scale:visualViewport.scale,zoom:getComputedStyle(document.documentElement).zoom,font:getComputedStyle(document.body).fontSize,overflow:document.documentElement.scrollWidth>innerWidth})")
        check(prefix+'-100-percent-readable-no-overflow',dims['width']==width and dims['height']==height and dims['dpr']==1 and dims['scale']==1 and dims['zoom']=='1' and dims['font']=='16px' and not dims['overflow'],dims)
        touch=js("[...document.querySelectorAll('input[name=region-choice]')].map(e=>{const l=e.labels[0],r=l.getBoundingClientRect();return {visible:l.checkVisibility(),disabled:e.matches(':disabled'),width:r.width,height:r.height}})")
        check(prefix+'-prominent-native-touch-regions',len(touch)==2 and all(e['visible'] and not e['disabled'] and e['width']>=44 and e['height']>=44 for e in touch),touch)
        for region in ['taiwan','overseas']:
            click_region(region);state=snapshot()
            check(prefix+'-click-'+region,state['region']==region and state['checked']==[region] and correct_results(state) and not state['overflow'],state)
            if not before:check(prefix+'-groups-'+region,correct_groups(state),state)
        js("document.querySelector('input[name=region-choice][value=overseas]').focus()")
        arrow('ArrowRight',39)
        check(prefix+'-native-arrow-wrap',snapshot()['region']=='taiwan' and snapshot()['checked']==['taiwan'])
        reset();click_region('taiwan');js('window.scrollTo(0,0)')
        measures=js("(()=>{const e=document.querySelector('.event-row'),r=e.getBoundingClientRect();return {firstTop:r.top,firstHeight:r.height,factsBottom:e.querySelector('.event-facts').getBoundingClientRect().bottom,fullyVisibleRows:[...document.querySelectorAll('.event-row')].filter(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}).length,datesVisible:e.querySelector('.event-range').checkVisibility(),placeVisible:e.querySelector('.event-place').checkVisibility()}})()")
        check(prefix+'-core-facts-not-hidden',measures['datesVisible'] and measures['placeVisible'],measures)
        if not before:
            check(prefix+'-results-not-buried',measures['firstTop']<=650 if width<760 else measures['firstTop']<=500,measures)
            if width==390:check(prefix+'-first-primary-facts-on-screen',measures['factsBottom']<=height,measures)
            nav=js("[...document.querySelectorAll('#month-index button')].map(e=>{const r=e.getBoundingClientRect();return {visible:e.checkVisibility(),height:r.height,width:r.width}})")
            check(prefix+'-month-index-visible-touch-targets',bool(nav) and all(e['visible'] and e['height']>=44 and e['width']>=44 for e in nav),nav)
        png=base64.b64decode(call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data'])
        size=list(struct.unpack('>II',png[16:24]));check(prefix+'-png-dimensions',size==[width,height],size)
        out.joinpath(prefix+'.png').write_bytes(png)
        views.append({'width':width,'height':height,'dimensions':dims,'measurements':measures})
    if not before:
        call('Emulation.setDeviceMetricsOverride',{'width':1280,'height':900,'deviceScaleFactor':1,'mobile':False})
        reset();click_region('overseas')
        set_value('#month','2027-10')
        state=snapshot();check('cross-month-overlap-kept-once',correct_results(state) and len(state['ids'])==1 and [g['month'] for g in state['groups']]==['2027-09'],state)
        set_value('#month','2027-09')
        for sort in ['date-asc','date-desc','title','verified']:
            set_value('#sort',sort);state=snapshot();check('group-and-month-local-sort-'+sort,correct_results(state) and correct_groups(state),state)
        reset();click_region('overseas');set_value('#sort','date-desc')
        check('descending-known-months',correct_groups(snapshot()),snapshot())
        reset();click_region('taiwan')
        groups=snapshot()['groups'];target_month=groups[-1]['month'];selector='#month-index button[data-month="'+target_month+'"]'
        js('window.scrollTo(0,0)')
        previous_month=js("document.getElementById('month').value")
        click(selector)
        check('month-index-jumps-and-focuses-without-filtering',js("document.activeElement?.matches('section.timeline-group')") and js("document.getElementById('month').value")==previous_month and correct_results(snapshot()),snapshot())
        js('window.scrollTo(0,0)');js(f'document.querySelector({json.dumps(selector)}).focus()')
        call('Input.dispatchKeyEvent',{'type':'keyDown','key':'Enter','code':'Enter','windowsVirtualKeyCode':13,'text':'\r','unmodifiedText':'\r'})
        call('Input.dispatchKeyEvent',{'type':'keyUp','key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
        check('month-index-native-enter-focuses-group',js("document.activeElement?.matches('section.timeline-group')&&scrollY>0"))
        js('window.scrollTo(0,0)');js(f'document.querySelector({json.dumps(selector)}).focus()')
        call('Input.dispatchKeyEvent',{'type':'keyDown','key':' ','code':'Space','windowsVirtualKeyCode':32,'text':' ','unmodifiedText':' '})
        call('Input.dispatchKeyEvent',{'type':'keyUp','key':' ','code':'Space','windowsVirtualKeyCode':32})
        check('month-index-native-space-focuses-group',js("document.activeElement?.matches('section.timeline-group')&&scrollY>0"))
        for event in ['input','change']:
            set_value('#region','overseas',event);check('canonical-'+event,snapshot()['region']=='overseas' and snapshot()['checked']==['overseas'] and correct_groups(snapshot()))
        for bad in ['', 'all','unknown']:
            set_value('#region','overseas');open_advanced();set_value('#country','DE');set_value('#region',bad)
            check('invalid-region-normalizes-before-facets-'+repr(bad),snapshot()['region']=='taiwan' and js("document.getElementById('country').value===''") and correct_results(snapshot()) and correct_groups(snapshot()))
        reset();click_region('overseas');set_value('#q','__QA_no_match__','input')
        check('empty-clears-groups-index',not snapshot()['ids'] and not snapshot()['groups'] and js("document.querySelectorAll('#month-index button').length===0&&!document.getElementById('empty').hidden"))
        click('#empty-clear');check('empty-clear-keeps-overseas',snapshot()['region']=='overseas' and correct_groups(snapshot()) and correct_results(snapshot()))
        open_advanced();set_value('#from','2027-05-01');set_value('#to','2027-03-01')
        check('date-error-clears-index-preserves-input',js("!document.getElementById('filter-error').hidden&&document.getElementById('to').value==='2027-03-01'&&document.querySelectorAll('#month-index button').length===0") and not snapshot()['groups'])
        reset();click_region('taiwan');open_advanced();set_value('#status','all')
        check('history-and-current-date-status',correct_groups(snapshot()) and 'healthcare-expo-2026' in snapshot()['ids'] and js("[...document.querySelectorAll('.event-row')].some(e=>e.textContent.includes('台灣醫療科技展 2026')&&e.textContent.includes('已結束'))"))
        js("document.getElementById('filters').reset()")
        check('native-reset-stays-taiwan',snapshot()['region']=='taiwan' and js("document.getElementById('status').value==='not-ended'") and correct_groups(snapshot()))
        set_value('#q','高雄','input');check('kaohsiung-search',len(snapshot()['ids'])==1 and '高雄' in js("document.querySelector('.event-row').textContent"))
        click_region('overseas');check('keyword-combines-with-region',not snapshot()['ids'] and not snapshot()['groups'])
        click_region('taiwan');reset()
        for mode in ['slow','stale','source-error','unknown','failure','normal']:
            if mode=='normal':js("window.__qaMode='normal';window.__qaDelay=true;document.getElementById('retry').click();true")
            else:js(f"window.__qaMode={json.dumps(mode)};window.__qaDelay=true;window.__qaLoad=window.__qaDirectory.load();true")
            check(mode+'-pending-disables-controls',js("document.getElementById('filter-fields').disabled&&document.getElementById('sort').disabled&&[...document.querySelectorAll('input[name=region-choice]')].every(e=>e.matches(':disabled'))"))
            check(mode+'-pending-clears-or-disables-month-index',js("[...document.querySelectorAll('#month-index button')].every(e=>e.matches(':disabled'))"))
            if mode=='normal':wait_ready()
            else:js('window.__qaLoad')
            if mode=='stale':check('stale-warning-outside-details',js("document.getElementById('freshness').textContent.includes('過期')&&[...document.querySelectorAll('.event-warning')].some(e=>e.checkVisibility())"))
            elif mode=='source-error':check('source-error-warning-visible',js("document.getElementById('freshness').textContent.includes('查核失敗')&&[...document.querySelectorAll('.event-warning')].some(e=>e.textContent.includes('查核失敗')&&e.checkVisibility())"))
            elif mode=='unknown':
                state=snapshot();check('invalid-end-and-unknown-stay-last',correct_groups(state) and state['groups'][-1]['month']=='unknown' and len(state['groups'][-1]['ids'])==2,state)
                set_value('#sort','date-desc');state=snapshot();check('unknown-last-even-descending',correct_groups(state) and state['groups'][-1]['month']=='unknown',state);reset()
            elif mode=='failure':check('offline-keeps-index-cleared-and-controls-disabled',js("!document.getElementById('load-error').hidden&&document.querySelectorAll('#month-index button').length===0&&[...document.querySelectorAll('input[name=region-choice]')].every(e=>e.matches(':disabled'))"))
            elif mode=='normal':check('real-retry-restores-current-timeline',correct_groups(snapshot()) and correct_results(snapshot()) and js("document.getElementById('load-error').hidden"))
        reset();click_region('taiwan');js("document.querySelectorAll('details').forEach(e=>e.open=false);window.scrollTo(0,0)")
        palette=contrast_pairs();out.joinpath('contrast-check.json').write_text(json.dumps({'passed':all(p['passed'] for p in palette),'pairs':palette},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        check('primary-text-contrast-at-least-4.5',all(p['passed'] for p in palette),[p for p in palette if not p['passed']])
        check('no-runtime-errors',not js('window.__qaErrors'),js('window.__qaErrors'))
    report={'url':url,'before':before,'passed':all(c['passed'] for c in checks),'check_count':len(checks),'checks':checks,'viewports':views}
    out.joinpath('browser-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({'passed':report['passed'],'check_count':len(checks),'viewports':views},ensure_ascii=True,indent=2))
except Exception:
    out.joinpath('browser-check-failed.json').write_text(json.dumps({'url':url,'checks':checks,'viewports':views},ensure_ascii=False,indent=2),encoding='utf8')
    raise
finally:
    ws.close()
    urllib.request.urlopen(base+'/json/close/'+tab['id'],timeout=10).read()
