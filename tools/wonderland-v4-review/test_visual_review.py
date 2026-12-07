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
CANDIDATE='14f7f59facf541b4ec6293a0530c6d7211bd7223'
ENGINE=os.environ['REVIEW_ENGINE']
OUT=Path(os.environ['REVIEW_OUT'])
VIEWPORTS=((390,844),(1440,900),(320,568))
AUDIT=Path('/work/tests/contrast-audit.js').read_text(encoding='utf-8')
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

def create_context(browser, width,height, url, email, theme):
    reset_quota()
    ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='reduce',service_workers='block',device_scale_factor=1)
    ctx.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
    page=ctx.new_page()
    page.goto(url+'/')
    cookie=page.locator('.cookie-notice button')
    if cookie.is_visible():cookie.click()
    browser_login(page,email)
    page.wait_for_function("(theme)=>currentUser?.theme?.active===theme",arg=theme,timeout=15000)
    expect(page.locator('.dashboard-welcome')).to_be_visible()
    expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
    expect(page.locator('.list-card').first).to_be_visible(timeout=15000)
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
            # Natural expiry of login toast; do not remove UI elements or alter the application.
            expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=15000)
            page.mouse.move(1,1)
            page.evaluate("()=>scrollTo({top:0,behavior:'instant'})")
            assert page.evaluate(TOGGLE,False)
            page.evaluate(READY)
            before=page.evaluate(SNAPSHOT,True)
            f1=OUT/f'{stem}-before.png'
            page.screenshot(path=str(f1),full_page=full,animations='disabled',timeout=20000)
            before_rows=page.evaluate(AUDIT,'body')
            assert page.evaluate(TOGGLE,True)
            page.evaluate(READY)
            f2=OUT/f'{stem}-after.png'
            page.screenshot(path=str(f2),full_page=full,animations='disabled',timeout=20000)
            after=page.evaluate(SNAPSHOT,False)
            after_rows=page.evaluate(AUDIT,'body')
            native_selects=page.locator('select').evaluate_all("els=>els.map(el=>{const s=getComputedStyle(el),r=el.getBoundingClientRect();return {value:el.value,text:el.selectedOptions[0]?.textContent,opacity:s.opacity,rect:[r.width,r.height],clipPath:s.clipPath,display:s.display,visibility:s.visibility}})")
            unchanged=before['body']==after['body'] and after['sameNodes'] and after['maxDelta']<=.25 and after['scrollWidth']<=width+2
            if not unchanged:geometry_failures.append({'case':stem,'before':before,'after':after})
            if theme!='wonderland' and f1.read_bytes()!=f2.read_bytes():
                geometry_failures.append({'case':stem,'reason':'base/winter pixel difference'})
            row={'case':stem,'width':width,'theme':theme,'before':before,'after':after,'same_geometry':unchanged,'before_fail':sum(x['status']=='fail' for x in before_rows),'after_fail':sum(x['status']=='fail' for x in after_rows),'before_review':sum(x['status']=='review' for x in before_rows),'after_review':sum(x['status']=='review' for x in after_rows),'before_sha256':hashlib.sha256(f1.read_bytes()).hexdigest(),'after_sha256':hashlib.sha256(f2.read_bytes()).hexdigest()}
            (OUT/f'{stem}.json').write_text(json.dumps({'summary':row,'before_contrast':before_rows,'after_contrast':after_rows,'native_selects':native_selects},ensure_ascii=False,indent=2),encoding='utf-8')
            results.append(row)
            print(stem, 'captured', 'geometry',after['maxDelta'],'contrast fails',row['after_fail'],flush=True)
        except Exception as exc:
            errors.append({'case':stem,'error':str(exc)[:1800]})
            print(stem,'ERROR',str(exc)[:400],flush=True)
        finally:
            try:page.evaluate(TOGGLE,True)
            except Exception:pass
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
            for width,height in VIEWPORTS:
                ctx,page=create_context(browser,width,height,browser_https,'other@example.test','wonderland')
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
                ctx,page=create_context(browser,width,height,browser_https,'owner@example.test','wonderland')
                try:
                    for path,title in (('/admin','Центр управления'),('/admin/users','Пользователи'),('/admin/feedback','Обращения пользователей'),('/admin/audit','Журнал событий'),('/admin/support','Поддержка проекта')):
                        nav(page,path,'main h1');expect(page.locator('main h1')).to_have_text(title)
                        capture(page,width,'admin-'+path.rsplit('/',1)[-1])
                        if path=='/admin/users':modal(page,width,'admin-theme-modal','[data-user-theme="'+uid+'"]')
                except Exception as exc:errors.append({'case':f'{ENGINE}-{width}-admin','error':str(exc)[:1800]})
                finally:ctx.close();save()
            for theme in ('base','winter'):
                activate(owner,member,uid,theme)
                for width,height in ((390,844),(1440,900)):
                    ctx,page=create_context(browser,width,height,browser_https,'other@example.test',theme)
                    try:capture(page,width,'dashboard',theme=theme)
                    finally:ctx.close()
            activate(owner,member,uid,'wonderland')
        finally:browser.close();save()
    assert not errors,errors
    assert len(results)==3*21+4,(len(results),[r['case'] for r in results])
    assert not geometry_failures,geometry_failures
