import hashlib
import json
import os
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import psycopg
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright, expect
from test_cloud import application, db_setup, login, call, IDS, browser_login
from test_pr4_acceptance import browser_https

SOURCE='f30c645760a45767150dd81ebaaf902214280fd8'
ENGINE=os.environ['REVIEW_ENGINE']
OUT=Path(os.environ['REVIEW_OUT'])
PATCH=Path(__file__).with_name('scene-continuation.css').read_bytes()
CSS=Path('/work/public/polish.css')
TARGETS={'Установить Шурш!','L-code','Место для хотелок и сюрпризов'}

TEXT_LINES = """()=>{
 const root=document.body,walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),range=document.createRange(),rows=[];
 const rect=r=>[r.x,r.y,r.width,r.height];
 const path=e=>{const a=[];for(let n=e;n&&n!==root;n=n.parentElement)a.push(Array.prototype.indexOf.call(n.parentElement.children,n));return a.reverse().join('.')};
 const hit=(e,x,y)=>{const h=document.elementFromPoint(x,y);return !!h&&(h===e||e.contains(h)||h.contains(e));};
 for(let node=walker.nextNode();node;node=walker.nextNode()){
  const e=node.parentElement,t=node.nodeValue.trim();
  if(!t||!e||e.closest('[hidden],[aria-hidden=true],script,style,.sr-only,svg'))continue;
  const s=getComputedStyle(e);
  if(s.visibility!=='visible'||s.display==='none')continue;
  let opacity=1,complex=false;
  for(let n=e;n;n=n.parentElement){const q=getComputedStyle(n);opacity*=Number(q.opacity);if(q.filter!=='none'||q.mixBlendMode!=='normal')complex=true;}
  if(opacity===0)continue;
  range.selectNodeContents(node);
  let i=0;
  for(const r of range.getClientRects()){
   const key=path(e)+':'+Array.prototype.indexOf.call(e.childNodes,node)+':'+i++;
   const x0=Math.max(0,r.left),y0=Math.max(0,r.top),x1=Math.min(innerWidth,r.right),y1=Math.min(innerHeight,r.bottom);
   if(x1-x0<=1||y1-y0<=1)continue;
   const samples=[.2,.5,.8].flatMap(a=>[.3,.7].map(b=>hit(e,x0+(x1-x0)*a,y0+(y1-y0)*b)));
   if(!samples.some(Boolean))continue;
   rows.push({key,text:t.slice(0,150),rect:rect(r),clip:[x0,y0,x1,y1],partial:samples.some(v=>!v),color:s.webkitTextFillColor||s.color,opacity,complex,minimum:parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.667&&parseInt(s.fontWeight)>=700)?3:4.5});
  }
 }
 // Form control text is painted natively; keep a separate explicit coverage row.
 for(const e of root.querySelectorAll('input:not([type=hidden]),textarea,select')){
  const s=getComputedStyle(e),r=e.getBoundingClientRect();
  if(e.closest('[hidden],[aria-hidden=true]')||s.visibility!=='visible'||Number(s.opacity)===0||r.width<=2||r.height<=2||e.type==='checkbox'||e.type==='radio')continue;
  const text=e.matches('select')?e.selectedOptions[0]?.textContent:(e.value||e.placeholder);
  const x0=Math.max(0,r.left),y0=Math.max(0,r.top),x1=Math.min(innerWidth,r.right),y1=Math.min(innerHeight,r.bottom);
  if(!text||x1-x0<=1||y1-y0<=1||!hit(e,(x0+x1)/2,(y0+y1)/2))continue;
  rows.push({key:path(e)+':native',text:text.slice(0,150),rect:rect(r),clip:[x0,y0,x1,y1],color:s.webkitTextFillColor||s.color,opacity:Number(s.opacity),complex:false,partial:false,native:true,minimum:4.5});
 }
 return rows;
}"""

def parse_rgb(v):
    if not v.startswith(('rgb(','rgba(')):return None
    a=[float(x) for x in re.findall(r'[\d.]+',v)]
    return a if len(a)==4 else a+[1.] if len(a)==3 else None

LUMINANCE=[v/255/12.92 if v/255<=.04045 else ((v/255+.055)/1.055)**2.4 for v in range(256)]

def lum(p):
    return sum(LUMINANCE[max(0,min(255,round(x)))]*w for x,w in zip(p,(.2126,.7152,.0722)))

def ratio(fg,bg):
    a=lum([fg[i]*fg[3]+bg[i]*(1-fg[3]) for i in range(3)])
    b=lum(bg)
    return (max(a,b)+.05)/(min(a,b)+.05)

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


GEOMETRY="""()=>{
 const nodes=[...document.querySelectorAll('#app *,#modal-root *')];
 const rect=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
 const hits=nodes.map((e,i)=>{
   if(!e.matches('button,a,input,select,textarea,[role=button]'))return null;
   const [x,y,w,h]=rect(e),cx=x+w/2,cy=y+h/2;
   if(w<=2||h<=2||cx<0||cy<0||cx>=innerWidth||cy>=innerHeight)return null;
   const hit=document.elementFromPoint(cx,cy);
   return hit?nodes.indexOf(hit):null;
 });
 return {scroll:scrollY,height:document.scrollingElement.scrollHeight,width:document.documentElement.scrollWidth,
         nodes:nodes.map(e=>[e.tagName,String(e.className),rect(e)]),hits};
}"""

STYLES="""()=>{
 return [document.documentElement,document.body,...document.querySelectorAll('#app *,#modal-root *')].map(e=>[null,'::before','::after'].map(p=>{
   const s=getComputedStyle(e,p);
   return Array.from(s,k=>[k,s.getPropertyValue(k)]);
 }));
}"""

MASK_TARGET="""([rows,fill])=>{
 const sheet=[...document.styleSheets].find(s=>s.href?.split('?')[0].endsWith('/polish.css'));
 if(!sheet)throw Error('Missing stylesheet');
 const paths=[...new Set(rows.map(r=>r.key.split(':')[0]))];
 for(const path of paths){
   const parts=path.split('.').map(Number);
   let e=document.body;for(const p of parts)e=e.children[p];
   if(!e)throw Error('Missing target '+path);
   const selector='body'+parts.map(p=>' > :nth-child('+(p+1)+')').join('');
   sheet.insertRule(selector+' { -webkit-text-fill-color:'+fill+' !important; text-shadow:none !important; }',sheet.cssRules.length);
 }
 return paths.length;
}"""

def sha(data):
    return hashlib.sha256(data).hexdigest()

def diff_detail(a,b):
    with Image.open(a) as aa,Image.open(b) as bb:
        d=ImageChops.difference(aa.convert('RGB'),bb.convert('RGB'))
        return {'count':sum(1 for p in d.getdata() if max(p)>0),'bbox':d.getbbox(),'max_channel':max(v[1] for v in d.getextrema())}

def compare_geometry(a,b):
    if any(a[k]!=b[k] for k in ('scroll','width','height','hits')) or len(a['nodes'])!=len(b['nodes']):return False
    return all(x[:2]==y[:2] and max(abs(i-j) for i,j in zip(x[2],y[2]))<=.25 for x,y in zip(a['nodes'],b['nodes']))

def measure(normal,transparent,white,black,rows):
    with Image.open(normal) as n,Image.open(transparent) as t,Image.open(white) as w,Image.open(black) as k:
        n,t,w,k=[im.convert('RGB') for im in (n,t,w,k)]
        result=[]
        for r in rows:
            x0,y0,x1,y1=r['clip']
            box=(math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1))
            p,bg,hi,lo=[list(im.crop(box).getdata()) for im in (n,t,w,k)]
            fg=parse_rgb(r['color'])
            ratios=[];core=0;bad=0;coverage=0
            if fg and r['opacity']==1 and not r['complex'] and fg[3]==1:
                for original,back,h,l in zip(p,bg,hi,lo):
                    delta=[h[i]-l[i] for i in range(3)]
                    # Black/white captures expose glyph coverage independent of the original foreground.
                    if max(delta)<=2:continue
                    a=sum(delta)/(3*255)
                    coverage+=1
                    if a<=0 or max(delta)-min(delta)>5:
                        bad+=1;continue
                    # Both diagnostic paint states must reconstruct the same transparent background.
                    if max(abs(l[i]-back[i]*(1-a)) for i in range(3))>5 or max(abs(h[i]-(back[i]*(1-a)+255*a)) for i in range(3))>5:
                        bad+=1;continue
                    ratios.append(ratio(fg,back))
                    if a>=.8:core+=1
            minimum=min(ratios,default=None)
            result.append({'text':r['text'],'key':r['key'],'rect':r['rect'],'required':r['minimum'],'ratio':minimum,
                           'coverage_pixels':coverage,'measured_pixels':len(ratios),'core_pixels':core,'inconsistent_pixels':bad,
                           'partial':r['partial'],'status':'pass' if minimum is not None and minimum>=r['minimum'] and core>0 and bad==0 else 'review'})
        return result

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

    original=CSS.read_bytes()
    assert original.rstrip().endswith(b'}') and PATCH not in original
    i=original.rfind(b'}')
    candidate=original[:i]+b'\n'+PATCH+original[i:]
    versions={'a':original,'b':candidate}
    results=[];failures=[]
    def save():
        (OUT/'scene-independent-manifest.json').write_text(json.dumps({'source':SOURCE,'engine':ENGINE,'patch_sha256':sha(PATCH),'original_css_sha256':sha(original),'candidate_css_sha256':sha(candidate),'results':results,'failures':failures},ensure_ascii=False,indent=2),encoding='utf-8')
    def require(ok,case,kind,detail=None):
        if not ok:failures.append({'case':case,'kind':kind,'detail':detail})
    def open_context(browser,theme,width,height,version):
        reset_quota()
        CSS.write_bytes(versions[version])
        ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='reduce',service_workers='block',device_scale_factor=1)
        ctx.route('**/*',lambda route:route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
        try:
            page=ctx.new_page()
            with page.expect_response(lambda r:urlsplit(r.url).path.endswith('/polish.css') and r.status==200) as response:
                page.goto(browser_https+'/')
            actual=sha(response.value.body())
            assert actual==sha(versions[version]),('stylesheet bytes',actual,sha(versions[version]))
            cookie=page.locator('.cookie-notice button')
            if cookie.is_visible():cookie.click()
            browser_login(page,member_email)
            page.wait_for_function("(theme)=>currentUser?.theme?.active===theme",arg=theme,timeout=15000)
            expect(page.locator('.dashboard-welcome')).to_be_visible(timeout=15000)
            expect(page.locator('.list-card').first).to_be_visible(timeout=15000)
            return ctx,page
        except BaseException:
            ctx.close()
            raise
    routes={'dashboard':(None,'.dashboard-welcome'),'game':('/santa/'+str(eid),'.santa-game-hero'),'lists':('/lists','.wishlists-page .page-hero'),'profile':('/profile','.profile-main-card')}
    def go(page,name):
        path,selector=routes[name]
        if path:
            reset_quota()
            page.evaluate('p=>nav(p)',path)
            page.wait_for_function('p=>location.pathname===p',arg=path)
        expect(page.locator(selector).first).to_be_visible(timeout=15000)
        expect(page.locator('.dashboard-skeleton,.route-skeleton')).to_have_count(0,timeout=15000)
        expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=15000)
        page.evaluate("()=>document.fonts.ready")
    def shot(page,case,position,paint):
        maximum=page.evaluate("()=>Math.max(0,document.scrollingElement.scrollHeight-innerHeight)")
        y=0 if position=='top' else maximum//2 if position=='middle' else max(0,maximum-112) if position=='near-bottom' else maximum
        page.evaluate("y=>scrollTo({top:y,behavior:'instant'})",y)
        settle(page)
        rows=[r for r in page.evaluate(TEXT_LINES) if r['text'] in TARGETS]
        geometry=page.evaluate(GEOMETRY)
        if paint!='normal':
            assert rows,case
            assert page.evaluate(MASK_TARGET,[rows,paint])>0
            settle(page)
            assert compare_geometry(geometry,page.evaluate(GEOMETRY)),case
            masked_rows=[r for r in page.evaluate(TEXT_LINES) if r['text'] in TARGETS]
            assert [(r['key'],r['rect']) for r in rows]==[(r['key'],r['rect']) for r in masked_rows],case
        filename=case+'.png'
        file=OUT/filename
        digest=capture(page,file)
        style=sha(json.dumps(page.evaluate(STYLES),ensure_ascii=False,separators=(',',':')).encode()) if paint=='normal' and position in ('top','middle') else None
        return {'file':filename,'sha256':digest,'rows':rows,'geometry':geometry,'style_sha256':style}
    with sync_playwright() as pw:
        browser=getattr(pw,ENGINE).launch(headless=True)
        try:
            activate(owner,member,uid,'wonderland')
            # Independent page loads for both control routes, two captures per CSS version.
            controls={}
            for version in ('a','b'):
                for repetition in range(2):
                    ctx,page=open_context(browser,'wonderland',1440,900,version)
                    try:
                        for name,position in [('game','top'),('lists','middle')]:
                            go(page,name)
                            case=f'{ENGINE}-1440-{name}-{position}-{version}{repetition}'
                            controls.setdefault(name,{})[version+str(repetition)]=shot(page,case,position,'normal')
                    finally:ctx.close()
            for name,frames in controls.items():
                case=f'{ENGINE}-1440-{name}'
                aa=diff_detail(OUT/frames['a0']['file'],OUT/frames['a1']['file'])
                bb=diff_detail(OUT/frames['b0']['file'],OUT/frames['b1']['file'])
                ab=[diff_detail(OUT/frames[a]['file'],OUT/frames[b]['file']) for a in ('a0','a1') for b in ('b0','b1')]
                exact=any(x['count']==0 for x in ab)
                require(exact,case,'independent_control_pixels',{'aa':aa,'bb':bb,'ab':ab})
                require(len({x['style_sha256'] for x in frames.values()})==1,case,'computed_styles')
                require(all(compare_geometry(frames['a0']['geometry'],x['geometry']) for x in frames.values()),case,'geometry')
                results.append({'case':case,'frames':frames,'aa':aa,'bb':bb,'ab':ab,'exact_cross_pair':exact})
                save()
            # Separate browser contexts for every paint state; no original capture follows a mask.
            for width,height in ((320,568),(390,844)):
                for name in ('dashboard','game','lists','profile'):
                    positions=('bottom','near-bottom') if name=='game' else ('bottom',)
                    for position in positions:
                        case=f'{ENGINE}-{width}-{name}-{position}'
                        frames={}
                        try:
                            for version in ('a','b'):
                                for paint in ('normal','transparent','white','black'):
                                    ctx,page=open_context(browser,'wonderland',width,height,version)
                                    try:
                                        go(page,name)
                                        frames[version+'-'+paint]=shot(page,case+'-'+version+'-'+paint,position,paint)
                                    finally:ctx.close()
                            entry={'case':case,'frames':frames,'measured':{}}
                            for version in ('a','b'):
                                n=frames[version+'-normal']
                                for paint in ('transparent','white','black'):
                                    q=frames[version+'-'+paint]
                                    require(compare_geometry(n['geometry'],q['geometry']),case,'mask_geometry',paint)
                                    require([(r['key'],r['rect']) for r in n['rows']]==[(r['key'],r['rect']) for r in q['rows']],case,'mask_line_alignment',paint)
                                entry['measured'][version]=measure(OUT/n['file'],*[OUT/frames[version+'-'+p]['file'] for p in ('transparent','white','black')],n['rows'])
                            require(compare_geometry(frames['a-normal']['geometry'],frames['b-normal']['geometry']),case,'candidate_geometry')
                            require(bool(entry['measured']['b']),case,'missing_target')
                            require(all(r['status']=='pass' for r in entry['measured']['b']),case,'pixel_contrast',entry['measured']['b'])
                            results.append(entry)
                        except Exception as exc:
                            failures.append({'case':case,'error':str(exc)[:1800]})
                        finally:save()
        finally:
            CSS.write_bytes(original)
            browser.close()
            save()
    assert len(results)==12,(len(results),failures)
    assert {r['text'] for x in results for r in x.get('measured',{}).get('b',[])}==TARGETS
    assert not failures,failures
