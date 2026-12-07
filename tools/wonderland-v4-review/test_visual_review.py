import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import psycopg
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright, expect
from test_cloud import application, db_setup, login, call, IDS, browser_login
from test_pr4_acceptance import browser_https

SOURCE = 'f30c645760a45767150dd81ebaaf902214280fd8'
ENGINE = os.environ['REVIEW_ENGINE']
OUT = Path(os.environ['REVIEW_OUT'])
PATCH = Path(__file__).with_name('scene-continuation.css').read_text(encoding='utf-8')
AUDIT = Path('/work/tests/contrast-audit.js').read_text(encoding='utf-8')

TOGGLE = """([enabled,patch])=>{
  const sheet=[...document.styleSheets].find(s=>s.href?.endsWith('/polish.css'));
  if(!sheet)throw Error('Missing polish.css');
  const group=[...sheet.cssRules].find(r=>r.cssText.includes('--ww-v4: 1'));
  if(!group)throw Error('Missing V4 group');
  if(enabled){
    if(window.__scenePatchRule)throw Error('Already enabled');
    const i=group.insertRule(patch,group.cssRules.length);
    window.__scenePatchRule=group.cssRules[i];
  }else if(window.__scenePatchRule){
    const i=[...group.cssRules].indexOf(window.__scenePatchRule);
    if(i<0)throw Error('Rule lost');
    group.deleteRule(i);
    window.__scenePatchRule=null;
  }
  return !!window.__scenePatchRule===enabled;
}"""

PROBE = """(remember)=>{
  const nodes=[...document.querySelectorAll('#app *,#modal-root *')];
  const box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
  const rects=nodes.map(box);
  const hits=nodes.map((e,i)=>{
    const r=rects[i],x=r[0]+r[2]/2,y=r[1]+r[3]/2;
    return e.matches('button,a,input,select,textarea,[role=button]')&&r[2]>2&&r[3]>2&&x>0&&x<innerWidth&&y>0&&y<innerHeight?document.elementFromPoint(x,y):null;
  });
  const result={scroll:scrollY,height:document.scrollingElement.scrollHeight,width:document.documentElement.scrollWidth,nodes:nodes.length};
  if(remember){window.__sceneBefore={nodes,rects,hits};return result;}
  const old=window.__sceneBefore;
  result.sameNodes=nodes.length===old.nodes.length&&nodes.every((e,i)=>e===old.nodes[i]);
  result.maxDelta=result.sameNodes?rects.reduce((max,r,i)=>Math.max(max,...r.map((v,j)=>Math.abs(v-old.rects[i][j]))),0):null;
  result.hitChanges=result.sameNodes?hits.filter((e,i)=>e!==old.hits[i]).length:null;
  return result;
}"""

STYLE = """()=>{
  const b=getComputedStyle(document.body),s=getComputedStyle(document.body,'::before');
  return {body:b.backgroundImage,asset:b.getPropertyValue('--ww-scene').trim(),image:s.backgroundImage,
          position:s.position,pointer:s.pointerEvents,content:s.content,z:s.zIndex,isolation:b.isolation};
}"""

def reset_quota():
    with psycopg.connect(os.environ['SHURSH_DATABASE_URL']) as con:
        con.execute('DELETE FROM public.app_rate_limits')

def activate(admin, member, uid, theme):
    state=call(admin,'GET',f'/api/admin/users/{uid}/themes').json['theme']
    if not {'winter','wonderland'}<=set(state['available']):
        state=call(admin,'PATCH',f'/api/admin/users/{uid}/themes',{'themes':{'winter':True,'wonderland':True},'revision':state['revision']}).json['theme']
    if state['active']!=theme:
        state=call(member,'PATCH','/api/profile/theme',{'theme':theme,'revision':state['revision']}).json['theme']
    assert state['active']==theme

def settle(page):
    page.evaluate("()=>document.fonts.ready")
    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    page.wait_for_timeout(250)

def capture(page,path):
    page.screenshot(path=str(path),animations='disabled')
    return hashlib.sha256(path.read_bytes()).hexdigest()

def compare_pixels(a,b):
    with Image.open(a) as aa, Image.open(b) as bb:
        a,b=aa.convert('RGB'),bb.convert('RGB')
        diff=ImageChops.difference(a,b)
        w,h=a.size
        edge=(0,100,5,h-90)
        return {'equal':diff.getbbox() is None,
                'edge_diff':max(ImageStat.Stat(diff.crop(edge)).mean),
                'edge_std_before':max(ImageStat.Stat(a.crop(edge)).stddev),
                'edge_std_after':max(ImageStat.Stat(b.crop(edge)).stddev)}

@pytest.mark.browser
def test_visual_review(browser_https,application,monkeypatch):
    assert urlsplit(browser_https).hostname=='localhost'
    OUT.mkdir(parents=True,exist_ok=True)
    owner_email=next(k for k in IDS if k.startswith('owner@'))
    member_email=next(k for k in IDS if k.startswith('other@'))
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS',owner_email)
    monkeypatch.setenv('SHURSH_SUPPORT_MANAGED','1')
    reset_quota()
    owner=login(application,owner_email)
    member=login(application,member_email)
    uid=str(IDS[member_email])
    activate(owner,member,uid,'wonderland')
    for title,occasion in [('Зимние желания','Новый год'),('День рождения','День рождения')]:
        lid=call(member,'POST','/api/lists',{'title':title,'occasion':occasion},201).json['id']
        call(member,'POST',f'/api/lists/{lid}/wishes',{'title':'Подарок'},201)
    eid=call(member,'POST','/api/santas',{'title':'Рождественский Тайный Санта'},201).json['id']
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Сюрприз'},201)
    results,failures=[],[]
    def save():
        (OUT/'scene-manifest.json').write_text(json.dumps({'source':SOURCE,'engine':ENGINE,'patch_sha256':hashlib.sha256(PATCH.encode()).hexdigest(),'results':results,'failures':failures},ensure_ascii=False,indent=2),encoding='utf-8')
    def check(ok,case,kind,detail=None):
        if not ok:failures.append({'case':case,'kind':kind,'detail':detail})
    def review(page,theme,width,name):
        expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
        expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=15000)
        maximum=page.evaluate("()=>Math.max(0,document.scrollingElement.scrollHeight-innerHeight)")
        offsets=sorted(set([0,maximum//2,maximum]))
        active=theme=='wonderland' and width<=760
        for y in offsets:
            case=f'{ENGINE}-{width}-{theme}-{name}-{y}'
            page.evaluate("y=>scrollTo({top:y,behavior:'instant'})",y)
            settle(page)
            assert page.evaluate(TOGGLE,[False,PATCH])
            settle(page)
            before=page.evaluate(PROBE,True)
            oldstyle=page.evaluate(STYLE)
            a=OUT/(case+'-before.png')
            h1=capture(page,a)
            oldaudit=page.evaluate(AUDIT,'body')
            assert page.evaluate(TOGGLE,[True,PATCH])
            try:
                settle(page)
                after=page.evaluate(PROBE,False)
                style=page.evaluate(STYLE)
                b=OUT/(case+'-after.png')
                h2=capture(page,b)
                audit=page.evaluate(AUDIT,'body')
                pixels=compare_pixels(a,b)
                check(after['sameNodes'] and after['maxDelta'] is not None and after['maxDelta']<=.25 and after['hitChanges']==0 and before['scroll']==after['scroll'] and before['height']==after['height'] and before['width']==after['width'],case,'geometry',after)
                check(style['body']==oldstyle['body'] and style['asset']==oldstyle['asset'],case,'original_asset',style)
                if active:
                    check(style['asset'] and style['position']=='fixed' and style['pointer']=='none' and style['content']!='none' and style['z']=='-1' and style['isolation']=='isolate' and style['asset'].split('/')[-1].split('.webp')[0]+'.webp' in style['image'],case,'scene_layer',style)
                    if name=='dashboard' and y==maximum and maximum>0:
                        check(pixels['edge_diff']>4 and pixels['edge_std_after']>4,case,'scene_visible_at_bottom',pixels)
                else:
                    check(style==oldstyle,case,'control_styles',style)
                    check(pixels['equal'],case,'control_pixels',pixels)
                def fail_keys(rows):
                    return {(str(r.get('tag')),str(r.get('cls')),str(r.get('label'))) for r in rows if r.get('status')=='fail'}
                new=sorted(fail_keys(audit)-fail_keys(oldaudit))
                check(not new,case,'new_contrast_failures',new)
                item={'case':case,'before':before,'after':after,'style':style,'pixels':pixels,'before_file':a.name,'after_file':b.name,'before_sha256':h1,'after_sha256':h2,'new_contrast_failures':new}
                (OUT/(case+'.json')).write_text(json.dumps({'summary':item,'before_contrast':oldaudit,'after_contrast':audit},ensure_ascii=False,indent=2),encoding='utf-8')
                results.append(item)
                print(case,'geometry',after['maxDelta'],'edge',pixels['edge_diff'],'new contrast',len(new),flush=True)
            finally:
                assert page.evaluate(TOGGLE,[False,PATCH])
                save()
        page.evaluate("()=>scrollTo({top:0,behavior:'instant'})")
    with sync_playwright() as pw:
        browser=getattr(pw,ENGINE).launch(headless=True)
        try:
            for theme,width,height in [('wonderland',320,568),('wonderland',390,844),('wonderland',1440,900),('base',320,568),('base',390,844),('winter',320,568),('winter',390,844)]:
                activate(owner,member,uid,theme)
                reset_quota()
                ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='reduce',service_workers='block',device_scale_factor=1)
                ctx.route('**/*',lambda route:route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
                try:
                    page=ctx.new_page()
                    page.goto(browser_https+'/')
                    cookie=page.locator('.cookie-notice button')
                    if cookie.is_visible():cookie.click()
                    browser_login(page,member_email)
                    page.wait_for_function("(theme)=>currentUser?.theme?.active===theme",arg=theme,timeout=15000)
                    expect(page.locator('.dashboard-welcome')).to_be_visible(timeout=15000)
                    expect(page.locator('.list-card').first).to_be_visible(timeout=15000)
                    review(page,theme,width,'dashboard')
                    if theme=='wonderland':
                        for name,path,selector in [('game','/santa/'+str(eid),'.santa-game-hero'),('lists','/lists','.wishlists-page .page-hero'),('profile','/profile','.profile-main-card')]:
                            reset_quota()
                            page.evaluate('p=>nav(p)',path)
                            expect(page.locator(selector).first).to_be_visible(timeout=15000)
                            page.wait_for_function("p=>location.pathname===p",arg=path)
                            review(page,theme,width,name)
                except Exception as exc:
                    failures.append({'case':f'{ENGINE}-{theme}-{width}','error':str(exc)[:1600]})
                finally:
                    ctx.close()
                    save()
        finally:
            browser.close()
            save()
    assert len({r['case'].rsplit('-',1)[0] for r in results})==16
    assert not failures,failures
