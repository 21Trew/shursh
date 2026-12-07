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
CANDIDATE='580ba268b41682d4f6577f6449668089c749521b'
ENGINE=os.environ['REVIEW_ENGINE']
OUT=Path(os.environ['REVIEW_OUT'])
VIEWPORTS=((390,844),(1440,900),(320,568))
AUDIT=Path('/work/tests/contrast-audit.js').read_text(encoding='utf-8')

# Add evidence to every original audit row without touching application DOM.
DETAIL=r"""const evidence=el=>{
 const r=el.getBoundingClientRect(),s=getComputedStyle(el);
 const rect=q=>({x:q.x,y:q.y,width:q.width,height:q.height});
 const textRects=[];
 const walk=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
 for(let n=walk.nextNode();n;n=walk.nextNode()){
  if(!n.textContent.trim())continue;
  const p=n.parentElement,t=getComputedStyle(p);
  if(t.visibility!=='visible'||t.display==='none'||Number(t.opacity)===0)continue;
  const range=document.createRange();range.selectNodeContents(n);
  for(const q of range.getClientRects())if(q.width&&q.height)textRects.push({...rect(q),color:t.color,fontSize:t.fontSize,fontWeight:t.fontWeight});
 }
 const hit=q=>{
  const x=q.x+q.width/2,y=q.y+q.height/2;
  if(x<0||y<0||x>=innerWidth||y>=innerHeight)return {visible:false};
  const h=document.elementFromPoint(x,y);
  return {visible:true,reachable:!!h&&(el===h||el.contains(h)||h.contains(el)),occluder:h?.closest('#mobile-nav,.site-header,.modal-fixed-header,.modal-fixed-footer,.modal-backdrop')?.className?.toString()||null,top:h?.tagName,cls:h?.className?.toString().slice(0,120)};
 };
 return {auditIndex:index,targetRect:rect(r),textRects,hit:hit(r),textHits:textRects.map(hit),
   fill:s.webkitTextFillColor||s.color,bg:s.backgroundColor,image:s.backgroundImage,
   opacity:s.opacity,clip:s.clipPath,appearance:s.appearance,disabled:!!el.disabled,
   hiddenSelect:el.matches('select')&&(Number(s.opacity)===0||r.width<=1||r.height<=1)};
};"""
assert AUDIT.count('const result=[];')==1
assert AUDIT.count('for(const el of root.querySelectorAll(selector)){')==1
assert AUDIT.count('result.push(control)')==1
assert AUDIT.count('result.push({label,tag:el.tagName')==1
AUDIT=AUDIT.replace('const result=[];',DETAIL+'\nconst result=[];let index=-1;')
AUDIT=AUDIT.replace('for(const el of root.querySelectorAll(selector)){','for(const el of root.querySelectorAll(selector)){index++;')
AUDIT=AUDIT.replace('result.push(control)','result.push({...evidence(el),...control})')
AUDIT=AUDIT.replace('result.push({label,tag:el.tagName','result.push({...evidence(el),label,tag:el.tagName')

TOGGLE="""(enabled)=>{
 const sheet=[...document.styleSheets].find(s=>s.href?.endsWith('/polish.css'));
 if(!sheet)throw Error('Missing actual polish stylesheet');
 const rule=[...sheet.cssRules].find(r=>r.cssText.includes('--ww-v4: 1'));
 if(!window.__wwReviewRule){if(!rule||rule!==sheet.cssRules[sheet.cssRules.length-1])throw Error('Missing V4 final group');window.__wwReviewRule=rule.cssText}
 if(enabled&&!rule)sheet.insertRule(window.__wwReviewRule,sheet.cssRules.length);
 if(!enabled&&rule)sheet.deleteRule([...sheet.cssRules].indexOf(rule));
 return !![...sheet.cssRules].find(r=>r.cssText.includes('--ww-v4: 1'))===enabled;
}"""
READY="""async()=>{
 await document.fonts.ready;
 const urls=new Set();
 for(const el of [document.body,...document.querySelectorAll('#app *,#modal-root *')]){
  if(!el.getClientRects().length)continue;
  for(const pseudo of [null,'::before','::after']){
   const s=getComputedStyle(el,pseudo);
   const bg=s.backgroundImage+' '+s.content;
   for(const m of bg.matchAll(/url\(["']?([^"')]+)["']?\)/g))
    if(m[1].includes('/art/wonderland/')||m[1].includes('/art/crayon/'))urls.add(m[1]);
  }
 }
 await Promise.all([...urls].map(async url=>{const img=new Image();img.src=url;await img.decode()}));
 await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
}"""
SNAPSHOT="""(start)=>{
 const els=[...document.querySelectorAll('#app *,#modal-root *')];
 const visible=els.filter(el=>el.getClientRects().length);
 const box=el=>{const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
 const body=getComputedStyle(document.body);
 const result={body:[body.backgroundImage,body.backgroundColor,body.backgroundSize,body.backgroundPosition,body.backgroundAttachment],width:innerWidth,scrollWidth:document.documentElement.scrollWidth,scrollY:scrollY,focus:document.activeElement?.outerHTML.slice(0,200),theme:currentUser?.theme?.active,nodes:els.length};
 if(start){window.__wwReviewNodes=els;window.__wwReviewVisible=visible;window.__wwReviewRects=visible.map(box);return result;}
 const prev=window.__wwReviewNodes, v=window.__wwReviewVisible, rects=window.__wwReviewRects;
 result.sameNodes=prev.length===els.length&&prev.every((el,i)=>el===els[i]);
 result.maxDelta=0;result.deltas=[];
 for(let i=0;i<v.length;i++){
   const now=box(v[i]),d=Math.max(...now.map((x,j)=>Math.abs(x-rects[i][j])));
   result.maxDelta=Math.max(result.maxDelta,d);
   if(d>.25&&result.deltas.length<30)result.deltas.push({tag:v[i].tagName,cls:String(v[i].className).slice(0,160),before:rects[i],after:now,delta:d});
 }
 return result;
}"""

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

def create_context(browser, width,height, url, email, theme, mode='panel', phase='normal'):
    reset_quota()
    ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='reduce',service_workers='block',device_scale_factor=1)
    ctx.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
    ctx.add_init_script("localStorage.setItem('shursh-mobile-navigation-v1', JSON.stringify({mode:"+json.dumps(mode)+",side:'right',ratio:.72}))")
    page=ctx.new_page()
    page.goto(url+'/')
    cookie=page.locator('.cookie-notice button')
    if cookie.is_visible():cookie.click()
    browser_login(page,email)
    page.wait_for_function("(theme)=>currentUser?.theme?.active===theme",arg=theme,timeout=15000)
    expect(page.locator('.dashboard-welcome')).to_be_visible()
    expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
    expect(page.locator('.list-card').first).to_be_visible(timeout=15000)
    if phase=='mask':
        # Mask paint in a dedicated context that never produces an original PNG.
        # Avoid WebKit retaining transparent glyph tiles after stylesheet removal.
        page.add_style_tag(content='html[data-wonderland] * {-webkit-text-fill-color:transparent!important;text-shadow:none!important;}')
        page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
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
    results=[]; errors=[]; geometry_failures=[]
    OUT.mkdir(parents=True,exist_ok=True)
    def save():
        (OUT/'manifest.json').write_text(json.dumps({'base':BASE,'candidate':CANDIDATE,'engine':ENGINE,'results':results,'errors':errors,'geometry_failures':geometry_failures},ensure_ascii=False,indent=2),encoding='utf-8')
    def capture(page,width,name,theme='wonderland',full=True):
        stem=f'{ENGINE}-{width}-{theme}-{name}'
        try:
            expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
            expect(page.locator('#app [aria-busy=true]')).to_have_count(0,timeout=15000)
            if name=='admin-audit':
                page.wait_for_function("()=>{const el=document.querySelector('[data-admin-audit-content]');return !!el&&el.children.length>0&&el.getAttribute('aria-busy')!=='true'}",timeout=15000)
            expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=15000)
            page.mouse.move(1,1)
            page.evaluate(READY)
            ismodal=page.locator('.modal-scroll-area').count()>0
            bounds=page.evaluate("""modal=>{
              const e=modal?document.querySelector('.modal-scroll-area'):document.scrollingElement;
              return {maximum:Math.max(0,e.scrollHeight-e.clientHeight),step:Math.max(80,e.clientHeight-(modal?70:210))};
            }""",ismodal)
            maximum=int(bounds['maximum']); step=int(bounds['step'])
            offsets=sorted(set(list(range(0,maximum+1,step))+[maximum]))
            evidence=[]
            for n,offset in enumerate(offsets):
                state=page.evaluate("""([modal,y])=>{
                 const e=modal?document.querySelector('.modal-scroll-area'):document.scrollingElement;
                 e.scrollTo({top:y,behavior:'instant'});
                 return new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve({top:e.scrollTop,pageY:scrollY,width:innerWidth,height:innerHeight,mode:document.documentElement.dataset.mobileNavMode||null}))));
                }""",[ismodal,offset])
                rows=page.evaluate(AUDIT,'body')
                visible=[r for r in rows if r.get('targetRect',{}).get('y',-1000)<state['height'] and r.get('targetRect',{}).get('y',-1000)+r.get('targetRect',{}).get('height',0)>0]
                f=OUT/f'{stem}-{phase}-scroll-{n:03d}.png'
                page.screenshot(path=str(f),animations='disabled',timeout=20000)
                evidence.append({'state':state,'png':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'rows':visible,'all_rows':rows if n==0 else None})
            reachability=[]
            if phase=='normal' and 'radial-open' not in name:
                # A fixed overlay at one scroll offset is not a permanent
                # obstruction: retry reachable positions using the real target.
                seen={}
                for item in evidence:
                    for row in item['rows']:
                        key=(row['auditIndex'],row['label'],row['tag'],row['cls'])
                        seen.setdefault(key,[]).append(row)
                for key,rs in seen.items():
                    r=rs[0];rect=r['targetRect']
                    if r['tag'] not in ('BUTTON','A','INPUT','SELECT','TEXTAREA') or r['disabled'] or r['hiddenSelect'] or rect['width']<=2 or rect['height']<=2:continue
                    if any(q['hit'].get('reachable') for q in rs):continue
                    if not any((q['hit'].get('occluder') or '') in ('mobile-nav','site-header') for q in rs):continue
                    result=page.evaluate("""async index=>{
                      const selector='h1,h2,h3,h4,h5,h6,p,label,button,a,input,textarea,select,th,td,small,strong,summary,[role=button],.note,.section-label';
                      const el=document.querySelectorAll(selector)[index];if(!el)return {missing:true};
                      const attempts=[];
                      el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
                      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                      const base=scrollY;
                      for(const delta of [0,-100,100,-180,180]){
                        scrollTo({top:base+delta,behavior:'instant'});
                        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                        const q=el.getBoundingClientRect(),x=q.x+q.width/2,y=q.y+q.height/2;
                        const h=x>=0&&y>=0&&x<innerWidth&&y<innerHeight?document.elementFromPoint(x,y):null;
                        attempts.push({scrollY,x,y,hit:h?.tagName,cls:h?.className?.toString(),reachable:!!h&&(h===el||el.contains(h))});
                        if(attempts.at(-1).reachable)break;
                      }
                      return {tag:el.tagName,cls:el.className.toString(),text:(el.innerText||el.getAttribute('aria-label')||'').trim().slice(0,100),attempts};
                    }""",r['auditIndex'])
                    reachability.append({'key':key,'result':result})
            page.evaluate("""modal=>{const e=modal?document.querySelector('.modal-scroll-area'):document.scrollingElement;e.scrollTo({top:0,behavior:'instant'})}""",ismodal)
            (OUT/f'{stem}-{phase}.json').write_text(json.dumps({'case':stem,'phase':phase,'offsets':evidence,'reachability':reachability},ensure_ascii=False,indent=2),encoding='utf-8')
            results.append({'case':stem,'phase':phase,'width':width,'theme':theme,'frames':len(evidence),'all_rows':len(evidence[0]['all_rows'])})
            print(stem,phase,'scroll evidence',len(evidence),flush=True)
        except Exception as exc:
            errors.append({'case':stem,'phase':phase,'error':str(exc)[:1800]})
            print(stem,phase,'ERROR',str(exc)[:400],flush=True)
        finally:
            save()
    def nav(page,path,selector):
        reset_quota()
        page.evaluate('p=>nav(p)',path)
        expect(page.locator(selector).first).to_be_visible(timeout=12000)
        page.wait_for_function("p=>location.pathname===p",arg=path)
    def modal(page,width,name,selector):
        try:
            page.locator(selector).first.click(timeout=10000)
            expect(page.locator('.modal')).to_be_visible(timeout=10000)
            capture(page,width,name,full=False)
        except Exception as e:
            errors.append({'case':f'{ENGINE}-{width}-{name}','error':str(e)[:1800]})
        finally:
            if page.locator('.modal').count():page.keyboard.press('Escape')
            expect(page.locator('.modal')).to_have_count(0)
            save()
    with sync_playwright() as play:
        browser=getattr(play,ENGINE).launch(headless=True)
        try:
            for phase in ('normal','mask'):
                for width,height in VIEWPORTS:
                    ctx,page=create_context(browser,width,height,browser_https,'other@example.test','wonderland',phase=phase)
                    try:
                        capture(page,width,'dashboard')
                        modal(page,width,'create-list-modal','.dashboard-new-list')
                        modal(page,width,'create-santa-modal','.santa-create-cta')
                        nav(page,'/lists','.wishlists-page .page-hero');capture(page,width,'wishlists')
                        page.locator('[data-wishlist-view=friends]').click()
                        expect(page.locator('.friend-wishlist-stack').first).to_be_visible()
                        capture(page,width,'friend-wishlists')
                        nav(page,'/list/'+str(lid),'.detail-top');capture(page,width,'wishlist-detail')
                        modal(page,width,'wish-modal','[data-action=show-wish]')
                        nav(page,'/friends','#social-search-form');capture(page,width,'friends')
                        nav(page,'/users/'+oid,'.profile-main-card');capture(page,width,'friend-profile')
                        nav(page,'/santas','.page-hero:has(>.santa-actions-row)');capture(page,width,'santas')
                        nav(page,'/santa/'+str(eid),'.santa-game-hero');capture(page,width,'santa-game')
                        nav(page,'/profile','.profile-main-card');capture(page,width,'profile')
                        modal(page,width,'profile-edit-modal','[data-social-action=edit-profile]')
                        page.locator('[data-profile-tab-choice=customization]').click()
                        expect(page.locator('[data-theme-settings]')).to_be_visible()
                        capture(page,width,'customization')
                        nav(page,'/notifications','main h1');expect(page.locator('main h1')).to_have_text('Уведомления')
                        capture(page,width,'notifications')
                    except Exception as exc:
                        errors.append({'case':f'{ENGINE}-{width}-member','error':str(exc)[:1800]})
                    finally:
                        ctx.close();save()
                    ctx,page=create_context(browser,width,height,browser_https,'owner@example.test','wonderland',phase=phase)
                    try:
                        for path,title in (('/admin','Центр управления'),('/admin/users','Пользователи'),('/admin/feedback','Обращения пользователей'),('/admin/audit','Журнал событий'),('/admin/support','Поддержка проекта')):
                            nav(page,path,'main h1');expect(page.locator('main h1')).to_have_text(title)
                            capture(page,width,'admin-'+path.rsplit('/',1)[-1])
                            if path=='/admin/users':modal(page,width,'admin-theme-modal','[data-user-theme="'+uid+'"]')
                    except Exception as exc:errors.append({'case':f'{ENGINE}-{width}-admin','error':str(exc)[:1800]})
                    finally:ctx.close();save()
                # Additional real navigation states, initialized using the existing
                # device-local preference before loading the app.
                for mode in ('island','radial'):
                    for width,height in ((320,568),(390,844)):
                        ctx,page=create_context(browser,width,height,browser_https,'other@example.test','wonderland',mode=mode,phase=phase)
                        try:
                            expect(page.locator('#mobile-nav')).to_have_attribute('data-mode',mode)
                            capture(page,width,'dashboard-nav-'+mode)
                            nav(page,'/santa/'+str(eid),'.santa-game-hero')
                            capture(page,width,'santa-game-nav-'+mode)
                            if mode=='radial':
                                page.locator('.mobile-nav-handle').click()
                                expect(page.locator('.mobile-nav-arc')).to_be_visible()
                                capture(page,width,'radial-open')
                        finally:
                            ctx.close();save()
            activate(owner,member,uid,'wonderland')
        finally:browser.close();save()
    assert not errors,errors
    assert len(results)==2*(3*21+10),(len(results),[r['case'] for r in results])
    assert not geometry_failures,geometry_failures
