"""Only localhost disposable CI, real Flask, browser and exact candidate CSS.
Before = original CSS prefix; after = original delivered candidate CSS.
No mock layout, image synthesis, external network requests or real accounts.
"""
import json, os, hashlib
from pathlib import Path
from urllib.parse import urlsplit
import pytest
import psycopg
from psycopg.conninfo import conninfo_to_dict
from playwright.sync_api import sync_playwright, expect
from test_cloud import application, db_setup, login, call, IDS, browser_login
from test_pr4_acceptance import browser_https

BASE='1c3b93e58426dfc47769dbcd81e7a4459e0ae79c'
CANDIDATE='f30c645760a45767150dd81ebaaf902214280fd8'
ENGINE=os.environ['REVIEW_ENGINE']
OUT=Path(os.environ['REVIEW_OUT'])
VIEWPORTS=((390,844),(1440,900),(320,568))
BASELINE='580ba268b41682d4f6577f6449668089c749521b'
PROBE=r"""()=>{
 const btn=document.getElementById('scroll-to-top'),s=getComputedStyle(btn),b=btn.getBoundingClientRect();
 const box=r=>[r.x,r.y,r.width,r.height];
 const visible=s.visibility==='visible'&&Number(s.opacity)>.01&&s.pointerEvents!=='none';
 const intersects=r=>r.width>0&&r.height>0&&b.left<r.right&&b.right>r.left&&b.top<r.bottom&&b.bottom>r.top;
 const collisions=[];
 const app=document.querySelector('#app'),range=document.createRange(),walk=document.createTreeWalker(app,NodeFilter.SHOW_TEXT);
 for(let n=walk.nextNode();n;n=walk.nextNode()){
  if(!n.nodeValue.trim()||n.parentElement.closest('[hidden],[aria-hidden=true],script,style,.sr-only'))continue;
  const st=getComputedStyle(n.parentElement);
  if(st.visibility!=='visible'||Number(st.opacity)===0)continue;
  range.selectNodeContents(n);
  for(const r of range.getClientRects())if(intersects(r))collisions.push({text:n.nodeValue.trim().slice(0,120),rect:box(r)});
 }
 const controls=[];
 for(const el of document.querySelectorAll('#app :is(button,a,input,select,textarea,img,video,[role=button],[contenteditable=true]),.site-header,.mobile-nav-bar,.mobile-nav-handle,.cookie-notice,#toast-root>.toast')){
  if(el.closest('[hidden],[aria-hidden=true]')||el.classList.contains('card-hitarea'))continue;
  const st=getComputedStyle(el),r=el.getBoundingClientRect();
  if(st.visibility==='visible'&&Number(st.opacity)>0&&intersects(r))controls.push({tag:el.tagName,cls:el.className.toString().slice(0,120),rect:box(r)});
 }
 const h=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
 return {y:scrollY,visible,rect:box(b),slot:[btn.offsetLeft,btn.offsetTop,btn.offsetWidth,btn.offsetHeight],shift:btn.style.getPropertyValue('--scroll-top-shift'),tab:btn.tabIndex,aria:btn.getAttribute('aria-hidden'),reachable:!!h&&(btn===h||btn.contains(h)),collisions,controls,doc:[document.documentElement.scrollWidth,document.scrollingElement.scrollHeight],mode:document.documentElement.dataset.mobileNavMode,theme:currentUser?.theme?.active};
}"""
GEOMETRY=r"""()=>{
 const root=document.querySelector('#page-view'),body=getComputedStyle(document.body);
 const rect=el=>{const r=el.getBoundingClientRect();return [r.x+scrollX,r.y+scrollY,r.width,r.height]};
 return {width:document.documentElement.scrollWidth,height:document.scrollingElement.scrollHeight,body:[body.backgroundImage,body.backgroundSize,body.backgroundPosition,body.backgroundAttachment],main:[...root.querySelectorAll('h1,h2,h3,p,.panel,.santa-game-hero,.game-chat-tabs')].filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,text:e.textContent.trim().slice(0,80),rect:rect(e)}))};
}"""
def settle(page,y):
    page.evaluate("""y=>{scrollTo({top:y,behavior:'instant'});return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))))}""",y)
    return page.evaluate(PROBE)

def reset_quota():
    cfg=conninfo_to_dict(os.environ['SHURSH_DATABASE_URL'])
    assert cfg.get('host') in ('localhost','127.0.0.1') and cfg.get('dbname')=='shursh_ci'
    with psycopg.connect(os.environ['SHURSH_DATABASE_URL']) as con:
        con.execute('DELETE FROM public.app_rate_limits')

def activate(owner, client, uid, theme):
    state=call(owner,'GET',f'/api/admin/users/{uid}/themes').json['theme']
    if not {'winter','wonderland'}<=set(state['available']):
        state=call(owner,'PATCH',f'/api/admin/users/{uid}/themes',{'themes':{'winter':True,'wonderland':True},'revision':state['revision']}).json['theme']
    if state['active']!=theme:
        state=call(client,'PATCH','/api/profile/theme',{'theme':theme,'revision':state['revision']}).json['theme']
    assert state['active']==theme

def create_context(browser, width,height, url, email, theme, mode='panel', baseline=False):
    reset_quota()
    ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='reduce',service_workers='block',device_scale_factor=1)
    ctx.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
    ctx.add_init_script("localStorage.setItem('shursh-mobile-navigation-v1', JSON.stringify({mode:"+json.dumps(mode)+",side:'right',ratio:.72}))")
    # Use exact original asset bytes in this disposable source checkout.
    # Route replacement was not proven in CI #679. Restore before returning
    # or raising; the actual feature branch is never modified by the test.
    files=[(Path('/work/public/app.js'),Path('/capture/baseline-app.js')),(Path('/work/public/polish.css'),Path('/capture/baseline-polish.css'))]
    candidate=[p.read_bytes() for p,_ in files]
    original=[p.read_bytes() for _,p in files]
    assert b'function findScrollTopSlot(' in candidate[0] and b'function findScrollTopSlot(' not in original[0]
    assert b'--scroll-top-shift' in candidate[1] and b'--scroll-top-shift' not in original[1]
    try:
        if baseline:
            for (p,_),data in zip(files,original):p.write_bytes(data)
        page=ctx.new_page()
        page.goto(url+'/')
        runtime=page.evaluate("()=>typeof findScrollTopSlot")
        assert runtime==('undefined' if baseline else 'function'),('wrong JS runtime',baseline,runtime)
        styles=page.evaluate("()=>[...document.styleSheets].filter(s=>s.href?.endsWith('/polish.css')).some(s=>[...s.cssRules].some(r=>r.cssText.includes('--scroll-top-shift')))")
        assert styles != baseline,('wrong CSS runtime',baseline,styles)
        cookie=page.locator('.cookie-notice button')
        if cookie.is_visible():cookie.click()
        browser_login(page,email)
        page.wait_for_function("(theme)=>currentUser?.theme?.active===theme",arg=theme,timeout=15000)
        expect(page.locator('.dashboard-welcome')).to_be_visible()
        expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
        expect(page.locator('.list-card').first).to_be_visible(timeout=15000)
    finally:
        if baseline:
            for (p,_),data in zip(files,candidate):p.write_bytes(data)
    return ctx,page

@pytest.mark.browser
def test_visual_review(browser_https,application,monkeypatch):
    reset_quota()
    assert urlsplit(browser_https).hostname=='localhost'
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    monkeypatch.setenv('SHURSH_SUPPORT_MANAGED','1')
    owner=login(application); member=login(application,'other@example.test')
    uid=str(IDS['other@example.test']); oid=str(IDS['owner@example.test'])
    activate(owner,member,uid,'wonderland');activate(owner,owner,oid,'wonderland')
    from cloud import db
    with db.transaction(write=True) as con:
        con.execute("INSERT INTO friendships(user_low,user_high,requested_by,status) VALUES(?,?,?,'accepted') ON CONFLICT(user_low,user_high) DO UPDATE SET status='accepted'",(oid,uid,oid))
    lid=call(member,'POST','/api/lists',{'title':'Мечты к Новому году','occasion':'Новый год'},201).json['id']
    lid2=call(member,'POST','/api/lists',{'title':'День рождения','occasion':'День рождения'},201).json['id']
    call(owner,'POST','/api/lists',{'title':'Подарки для друзей','visibility':'link'},201)
    png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAU0lEQVR4nGP8/uY6Ay0BE01NH7Vg1AKqABbilb441A5nS9hVEqlr6AfRQMTBHPd0rEp9qhUIqknZORNNZOgH0agFoxaMWjBqwWCwgHG06Tj8LQAA5BoN6M6BEwYAAAAASUVORK5CYII='
    call(member,'POST',f'/api/lists/{lid}/wishes',{'title':'Подарок к празднику'},201)
    call(member,'POST',f'/api/lists/{lid}/wishes',{'title':'С пользовательской фотографией','image_data':png},201)
    call(member,'POST',f'/api/lists/{lid2}/wishes',{'title':'Любимая книга'},201)
    eid=call(member,'POST','/api/santas',{'title':'Рождественский Тайный Санта'},201).json['id']
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Подарок с фото','image_data':png},201)
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Сюрприз'},201)
    OUT.mkdir(parents=True,exist_ok=True)
    results=[]; failures=[]
    def save():
        (OUT/'manifest.json').write_text(json.dumps({'base':BASELINE,'candidate':CANDIDATE,'engine':ENGINE,'results':results,'failures':failures},ensure_ascii=False,indent=2),encoding='utf-8')
    def open_game(page):
        reset_quota()
        page.evaluate('p=>nav(p)','/santa/'+str(eid))
        expect(page.locator('.santa-game-hero')).to_be_visible(timeout=15000)
        expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
        expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=15000)
        page.evaluate("()=>document.fonts.ready")
        page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    def capture(page,name):
        f=OUT/(name+'.png');page.screenshot(path=str(f),animations='disabled')
        return {'file':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
    def geometry_delta(before,after):
        # Compare stable layout and semantic headings, not time-dependent
        # poll labels. Exact same fixture, original source on RED, candidate on GREEN.
        if before['body']!=after['body'] or before['width']!=after['width'] or abs(before['height']-after['height'])>1:return {'before':before,'after':after}
        a=[r for r in before['main'] if r['tag'] in ('H1','H2','H3')]
        b=[r for r in after['main'] if r['tag'] in ('H1','H2','H3')]
        if len(a)!=len(b) or any(x['tag']!=y['tag'] or x['text']!=y['text'] or max(abs(v-w) for v,w in zip(x['rect'],y['rect']))>1 for x,y in zip(a,b)):return {'before':a,'after':b}
        return None
    with sync_playwright() as play:
        browser=getattr(play,ENGINE).launch(headless=True)
        try:
            for width,height in ((320,568),(390,844)):
                for mode in ('panel','island','radial'):
                    case=f'{ENGINE}-{width}-{mode}'
                    entry={'case':case,'red':[],'green':[],'screens':[]}
                    try:
                        ctx,page=create_context(browser,width,height,browser_https,'other@example.test','wonderland',mode=mode,baseline=True)
                        try:
                            open_game(page)
                            expect(page.locator('#mobile-nav')).to_have_attribute('data-mode',mode)
                            before=page.evaluate(GEOMETRY)
                            for y in (1790,2148):
                                row=settle(page,y);entry['red'].append(row)
                                if width==320:entry['screens'].append(capture(page,f'{case}-red-{y}'))
                        finally:ctx.close()
                        ctx,page=create_context(browser,width,height,browser_https,'other@example.test','wonderland',mode=mode)
                        try:
                            open_game(page)
                            expect(page.locator('#mobile-nav')).to_have_attribute('data-mode',mode)
                            after=page.evaluate(GEOMETRY)
                            delta=geometry_delta(before,after)
                            if delta:failures.append({'case':case,'geometry':delta})
                            maximum=page.evaluate('document.scrollingElement.scrollHeight-innerHeight')
                            offsets=sorted(set([0,440,441,1790,2148,maximum]+list(range(0,maximum+1,36))))
                            for y in offsets:
                                row=settle(page,y);entry['green'].append(row)
                                if row['visible'] and (row['collisions'] or row['controls'] or not row['reachable'] or row['tab']!=0 or row['aria']!='false'):
                                    failures.append({'case':case,'visible_collision':row})
                                if not row['visible'] and (row['tab']!=-1 or row['aria']!='true'):
                                    failures.append({'case':case,'hidden_accessibility':row})
                                if y in (1790,2148):entry['screens'].append(capture(page,f'{case}-green-{y}'))
                            safe=[r for r in entry['green'] if r['visible'] and r['y']>440 and not r['collisions'] and not r['controls']]
                            assert safe,'No usable back-to-top at any sampled position'
                            row=settle(page,safe[len(safe)//2]['y'])
                            assert row['visible'] and row['reachable'],row
                            entry['screens'].append(capture(page,case+'-usable'))
                            if mode=='radial':
                                page.locator('.mobile-nav-handle').click()
                                expect(page.locator('.mobile-nav-arc')).to_be_visible()
                                page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))))")
                                opened=page.evaluate(PROBE)
                                assert not opened['visible'] and opened['tab']==-1,opened
                                entry['radial_open']=opened
                                entry['screens'].append(capture(page,case+'-radial-open'))
                                page.keyboard.press('Escape')
                                expect(page.locator('.mobile-nav-arc')).not_to_be_visible()
                                row=settle(page,safe[len(safe)//2]['y'])
                                assert row['visible'] and row['reachable'],row
                            page.locator('#scroll-to-top').click()
                            page.wait_for_function('()=>scrollY===0')
                            page.wait_for_function("()=>document.getElementById('scroll-to-top').tabIndex===-1")
                            entry['click_pass']=True
                            # Navigation remains operable after the arrow click.
                            expect(page.locator('#mobile-nav')).to_have_attribute('data-mode',mode)
                            assert page.evaluate("document.documentElement.dataset.mobileNavMode") == mode
                        finally:ctx.close()
                    except Exception as exc:
                        failures.append({'case':case,'error':str(exc)[:1500]})
                    results.append(entry);save()
                    print(case,'samples',len(entry['green']),'visible',sum(r['visible'] for r in entry['green']),'red collisions',sum(bool(r['collisions']) for r in entry['red']),flush=True)
            # Original desktop and both other themes retain the existing slot,
            # threshold and click behavior. The same game supplies long content.
            for theme,width,height in (('wonderland',1440,900),('base',320,568),('winter',320,568)):
                activate(owner,member,uid,theme)
                case=f'{ENGINE}-{width}-{theme}-control'
                entry={'case':case,'red':[],'green':[],'screens':[]}
                for baseline in (True,False):
                    ctx,page=create_context(browser,width,height,browser_https,'other@example.test',theme,baseline=baseline)
                    try:
                        open_game(page)
                        row=settle(page,716)
                        assert row['visible'] and row['tab']==0 and row['aria']=='false' and not row['shift'],row
                        entry['red' if baseline else 'green'].append(row)
                        page.locator('#scroll-to-top').click();page.wait_for_function('()=>scrollY===0')
                    finally:ctx.close()
                if any(abs(a-b)>1 for a,b in zip(entry['red'][0]['rect'],entry['green'][0]['rect'])):failures.append({'case':case,'slot_changed':entry})
                results.append(entry);save()
            activate(owner,member,uid,'wonderland')
        finally:browser.close();save()
    assert len(results)==9,len(results)
    assert any(r['visible'] and r['collisions'] for e in results if e['case']==ENGINE+'-320-'+('island' if ENGINE=='chromium' else 'panel') for r in e['red']), 'Historical RED not reproduced with visible arrow'
    assert not failures,failures
