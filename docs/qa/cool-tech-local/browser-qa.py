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

def snapshot():
    return js('''(() => {
      const rows=[...document.querySelectorAll('.event-row')];
      const urls=new Map(window.__qaPayload.events.map(e=>[e.official_url,e]));
      const shown=rows.map(row=>urls.get(row.querySelector('h3 a').href));
      const region=document.getElementById('region').value;
      const expected=window.__qaPayload.events.filter(e=>region==='taiwan'?e.country_code==='TW':region==='overseas'?e.country_code!=='TW':true);
      return {region,checked:[...document.querySelectorAll('input[name="region-choice"]')].filter(e=>e.checked).map(e=>e.value),count:rows.length,expected:expected.length,countries:[...new Set(shown.map(e=>e.country_code))],titles:shown.map(e=>e.title),overflow:document.documentElement.scrollWidth>innerWidth};
    })()''')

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
      const selectors=['body','.brand a','.brand span','.masthead-note','#page-title','.intro-note','#freshness','#filter-title','.field label','.label-note','.topic-option span','.region-option input:checked + span','.region-option input:not(:checked) + span','#q','#country','#sort','#clear-filters','#result-count','.event-row h3 a','.event-state','.event-topic','.date-month','.date-day','.date-through','.event-range','.event-location','.event-venue','.event-actions > a','.event-details summary','.event-warning','#load-error-message','.disclaimer','footer'];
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

try:
    call('Page.enable')
    call('Runtime.enable')
    call('Page.addScriptToEvaluateOnNewDocument', {'source':hook})
    call('Emulation.setDeviceMetricsOverride', {'width':1280,'height':720,'deviceScaleFactor':1,'mobile':False})
    call('Page.navigate', {'url':url})
    end=time.monotonic()+30
    while time.monotonic()<end:
        if js('!!document.querySelector("script[type=module]") && !!window.__qaPayload && !!document.querySelector(".event-row")'): break
        time.sleep(.1)
    js("(async()=>{window.__qaDirectory=(await import(document.querySelector('script[type=module]').src)).directory;await window.__qaDirectory.ready;return true;})()")
    wait_ready()
    if not before:
        check('release-version', js("document.querySelector('script[type=module]').src.includes('cool-tech-1')"))
        structure=js('''(() => {const inputs=[...document.querySelectorAll('input[name="region-choice"]')];return {values:inputs.map(e=>e.value),labels:inputs.map(e=>e.closest('label').innerText.trim()),associated:inputs.every(e=>e.form?.id==='filters'),outsideSidebar:inputs.every(e=>!e.closest('aside')),inDirectory:inputs.every(e=>!!e.closest('#directory'))};})()''')
        check('two-native-regions-no-all', structure['values']==['taiwan','overseas'] and structure['labels']==['臺灣展覽','國外展覽'] and structure['associated'] and structure['outsideSidebar'] and structure['inDirectory'], structure)
        state=snapshot()
        check('initially-taiwan-only', state['region']=='taiwan' and state['checked']==['taiwan'] and state['countries']==['TW'] and state['count']==state['expected'],state)
    for width,height in [(1280,720),(1366,768),(1024,600),(924,526),(390,844),(320,780)]:
        call('Emulation.setDeviceMetricsOverride',{'width':width,'height':height,'deviceScaleFactor':1,'mobile':width<760})
        reset()
        click_region('taiwan')
        js('window.scrollTo(0,0)')
        time.sleep(.15)
        name=f'{width}x{height}'
        dimensions=js("({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,scale:visualViewport.scale,zoom:getComputedStyle(document.documentElement).zoom,overflow:document.documentElement.scrollWidth>innerWidth,font:getComputedStyle(document.body).fontSize})")
        check(name+'-100-percent-readable-no-overflow',dimensions['width']==width and dimensions['height']==height and dimensions['dpr']==1 and dimensions['scale']==1 and dimensions['zoom']=='1' and not dimensions['overflow'] and dimensions['font']=='16px',dimensions)
        for value in ['taiwan','overseas']:
            click_region(value)
            state=snapshot()
            check(name+'-click-'+value,state['region']==value and state['checked']==[value] and state['count']==state['expected'] and (state['countries']==['TW'] if value=='taiwan' else 'TW' not in state['countries']) and not state['overflow'],state)
        if not before:
            touch=js("[...document.querySelectorAll('input[name=region-choice]')].map(e=>{const l=e.closest('label'),r=l.getBoundingClientRect();return {visible:l.checkVisibility(),disabled:e.matches(':disabled'),width:r.width,height:r.height}})")
            check(name+'-visible-44px-targets',all(x['visible'] and not x['disabled'] and x['width']>=44 and x['height']>=44 for x in touch),touch)
            if width<760:
                check(name+'-available-with-sidebar-collapsed',js("!document.getElementById('filter-disclosure').open && [...document.querySelectorAll('input[name=region-choice]')].every(e=>e.closest('label').checkVisibility())"))
            js("document.querySelector('input[name=region-choice][value=overseas]').focus()")
            arrow('ArrowRight',39)
            check(name+'-keyboard-wraps-to-taiwan',snapshot()['region']=='taiwan' and snapshot()['checked']==['taiwan'],snapshot())
            arrow('ArrowRight',39)
            check(name+'-keyboard-toggles-to-overseas',snapshot()['region']=='overseas' and snapshot()['checked']==['overseas'],snapshot())
            reset()
            check(name+'-clear-preserves-overseas',snapshot()['region']=='overseas' and snapshot()['countries']!=['TW'],snapshot())
        reset()
        click_region('taiwan')
        js('window.scrollTo(0,0)')
        measurements=js('''(() => {const rows=[...document.querySelectorAll('.event-row')],r=rows[0].getBoundingClientRect(),group=document.querySelector('.region-fields').getBoundingClientRect();return {firstTop:r.top,firstHeight:r.height,fullyVisibleRows:rows.filter(e=>{const b=e.getBoundingClientRect();return b.top>=0&&b.bottom<=innerHeight}).length,sidebarHeight:document.querySelector('aside').getBoundingClientRect().height,groupTop:group.top,groupBottom:group.bottom,firstFactsVisible:rows[0].querySelector('.event-range').checkVisibility()&&rows[0].querySelector('.event-place').checkVisibility()};})()''')
        check(name+'-dates-and-location-visible',measurements['firstFactsVisible'])
        if not before:
            baseline=json.loads(Path('C:/aiii/展覽/docs/qa/light-tech-online/browser-check.json').read_text(encoding='utf8'))
            previous=next(v['measurements'] for v in baseline['viewports'] if v['width']==width and v['height']==height)
            check(name+'-compact-complete-row-count-preserved',measurements['fullyVisibleRows']>=previous['fullyVisibleRows'],{'before':previous['fullyVisibleRows'],'after':measurements['fullyVisibleRows']})
        png=base64.b64decode(call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data'])
        size=list(struct.unpack('>II',png[16:24]))
        check(name+'-png-dimensions',size==[width,height],size)
        (out/(name+'.png')).write_bytes(png)
        views.append({'width':width,'height':height,'dimensions':dimensions,'measurements':measurements})
    if not before:
        call('Emulation.setDeviceMetricsOverride',{'width':1280,'height':720,'deviceScaleFactor':1,'mobile':False})
        for value,event in [('overseas','input'),('taiwan','change')]:
            set_value('#region',value,event)
            check('canonical-'+event,snapshot()['checked']==[value] and snapshot()['region']==value,snapshot())
        set_value('#region','overseas')
        set_value('#country','DE')
        for bad in ['', 'all', 'unknown']:
            set_value('#region',bad)
            state=snapshot()
            check('invalid-canonical-falls-back-'+repr(bad),state['region']=='taiwan' and state['checked']==['taiwan'] and state['countries']==['TW'] and js("document.getElementById('country').value===''") ,state)
        set_value('#region','overseas')
        set_value('#country','DE')
        set_value('#city','杜塞道夫')
        click_region('taiwan')
        check('incompatible-country-city-cleared',js("document.getElementById('country').value===''&&document.getElementById('city').value===''&&document.getElementById('advanced-summary').textContent==='更多篩選'"))
        click_region('overseas')
        set_value('#q','__QA_no_matches__','input')
        check('empty-state-visible',js("!document.getElementById('empty').hidden"))
        js("document.getElementById('empty-clear').click()")
        check('empty-clear-preserves-overseas-and-focus',snapshot()['region']=='overseas' and snapshot()['count']==snapshot()['expected'] and js("document.activeElement.id==='q'"),snapshot())
        set_value('#q','remote','input')
        set_value('#from','2027-01-01')
        set_value('#status','all')
        set_value('#sort','date-desc')
        js("document.querySelector('input[name=topic]').checked=true;document.getElementById('filters').reset()")
        check('native-form-reset-retains-overseas',snapshot()['region']=='overseas' and js("document.getElementById('q').value===''&&document.getElementById('from').value===''&&document.getElementById('status').value==='not-ended'&&document.getElementById('sort').value==='date-asc'&&[...document.querySelectorAll('input[name=topic]')].every(e=>!e.checked)&&document.getElementById('advanced-summary').textContent==='更多篩選'"))
        set_value('#from','2027-01-01')
        click_region('taiwan')
        check('switch-retains-other-filters',js("document.getElementById('from').value==='2027-01-01'&&document.getElementById('advanced-summary').textContent.includes('已套用')"))
        set_value('#to','2026-01-01')
        check('invalid-date-retained',js("!document.getElementById('filter-error').hidden&&document.getElementById('to').value==='2026-01-01'&&document.querySelectorAll('.event-row').length===0"))
        reset()
        set_value('#q','高雄','input')
        check('kaohsiung-preserved',snapshot()['count']>=1 and any('含醫療展區' in t for t in snapshot()['titles']),snapshot())
        click_region('overseas')
        check('keyword-and-region-combine',snapshot()['count']==0)
        click_region('taiwan')
        reset()
        for mode in ['slow','stale','source-error','failure','normal']:
            if mode=='normal': js("window.__qaMode='normal';window.__qaDelay=true;document.getElementById('retry').click();true")
            else: js(f"window.__qaMode={json.dumps(mode)};window.__qaDelay=true;window.__qaLoad=window.__qaDirectory.load();true")
            check(mode+'-loading-disables-controls',js("[...document.querySelectorAll('input[name=region-choice]')].every(e=>e.matches(':disabled'))&&document.getElementById('filter-fields').disabled&&document.getElementById('sort').disabled"))
            if mode=='normal': wait_ready()
            else: js('window.__qaLoad')
            if mode=='stale':
                check('stale-warning-remains-visible',js("document.getElementById('freshness').textContent.includes('過期')&&[...document.querySelectorAll('.event-warning')].some(e=>e.checkVisibility())"))
            elif mode=='source-error':
                check('source-error-warning-remains-visible',js("document.getElementById('freshness').textContent.includes('查核失敗')&&[...document.querySelectorAll('.event-warning')].some(e=>e.textContent.includes('查核失敗')&&e.checkVisibility())"))
            elif mode=='failure':
                check('offline-controls-stay-disabled',js("!document.getElementById('load-error').hidden&&[...document.querySelectorAll('input[name=region-choice]')].every(e=>e.matches(':disabled'))"))
            elif mode=='normal':
                check('retry-restores-two-region-controls',js("document.getElementById('load-error').hidden&&[...document.querySelectorAll('input[name=region-choice]')].every(e=>!e.matches(':disabled'))"))
            if mode in ['stale','source-error','failure']:
                alert_pairs=[p for p in contrast_pairs() if p['selector'] in ['#freshness','.event-warning','#load-error-message']]
                check(mode+'-alert-text-contrast',bool(alert_pairs) and all(p['passed'] for p in alert_pairs),alert_pairs)
        palette=contrast_pairs()
        (out/'contrast-check.json').write_text(json.dumps({'pairs':palette,'passed':all(p['passed'] for p in palette)},ensure_ascii=False,indent=2),encoding='utf8')
        check('visible-text-contrast-minimum-4.5',all(p['passed'] for p in palette),[p for p in palette if not p['passed']])
        rounded=js("['#q','#country','#sort','#clear-filters','.event-row','.region-option input:checked + span'].map(s=>({selector:s,radius:getComputedStyle(document.querySelector(s)).borderTopLeftRadius}))")
        check('rounded-controls-and-rows',all(float(p['radius'].removesuffix('px'))>=10 for p in rounded),rounded)
        js("document.querySelector('input[name=region-choice][value=taiwan]').focus()")
        arrow('ArrowRight',39)
        focus=js("(()=>{const e=document.querySelector('input[name=region-choice]:checked+span'),s=getComputedStyle(e);return {style:s.outlineStyle,width:s.outlineWidth,color:s.outlineColor}})()")
        check('keyboard-focus-visible',focus['style']!='none' and float(focus['width'].removesuffix('px'))>=2,focus)
        click_region('taiwan')
        reset()
        check('no-runtime-errors',not js('window.__qaErrors'),js('window.__qaErrors'))
    report={'url':url,'before':before,'passed':all(c['passed'] for c in checks),'check_count':len(checks),'checks':checks,'viewports':views}
    (out/'browser-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'passed':report['passed'],'check_count':len(checks),'viewports':views},ensure_ascii=True,indent=2))
except Exception:
    (out/'browser-check-failed.json').write_text(json.dumps({'url':url,'checks':checks,'viewports':views},ensure_ascii=False,indent=2),encoding='utf8')
    raise
finally:
    ws.close()
    urllib.request.urlopen(base+'/json/close/'+tab['id'],timeout=10).read()
