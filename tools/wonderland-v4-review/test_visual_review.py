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

STYLES = """(remember)=>{
 const nodes=[document.documentElement,document.body,...document.querySelectorAll('#app *,#modal-root *')];
 const snapshot=nodes.map(e=>[null,'::before','::after'].map(p=>{
   const s=getComputedStyle(e,p);
   return Array.from(s,k=>s.getPropertyValue(k));
 }));
 if(remember){window.__controlStyles={nodes,snapshot};return null;}
 const old=window.__controlStyles;
 const changes=[];
 if(nodes.length!==old.nodes.length)return {count:-1,changes:[]};
 for(let i=0;i<nodes.length;i++){
   if(nodes[i]!==old.nodes[i]||JSON.stringify(snapshot[i])!==JSON.stringify(old.snapshot[i]))changes.push({index:i,tag:nodes[i].tagName,cls:String(nodes[i].className).slice(0,100)});
 }
 return {count:changes.length,changes:changes.slice(0,30)};
}"""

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

MASK = """enabled=>{
 const sheet=[...document.styleSheets].find(s=>s.href?.endsWith('/polish.css'));
 if(!sheet)throw Error('Missing stylesheet');
 if(enabled){
  if(window.__sceneMask)throw Error('Mask already active');
  const i=sheet.insertRule('html[data-wonderland] *,html[data-wonderland] *::placeholder { -webkit-text-fill-color: transparent !important; text-shadow:none !important; }',sheet.cssRules.length);
  window.__sceneMask=sheet.cssRules[i];
 }else if(window.__sceneMask){
  const i=[...sheet.cssRules].indexOf(window.__sceneMask);
  if(i<0)throw Error('Mask lost');
  sheet.deleteRule(i);
  window.__sceneMask=null;
 }
 return !!window.__sceneMask===enabled;
}"""

def diff_detail(a,b):
    with Image.open(a) as aa,Image.open(b) as bb:
        d=ImageChops.difference(aa.convert('RGB'),bb.convert('RGB'))
        count=sum(1 for p in d.getdata() if max(p)>0)
        return {'count':count,'bbox':d.getbbox(),'max_channel':max(v[1] for v in d.getextrema())}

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

def measure_lines(normal_a,mask_a,normal_b,mask_b,lines_a,lines_b):
    with Image.open(normal_a) as n1, Image.open(mask_a) as m1, Image.open(normal_b) as n2, Image.open(mask_b) as m2:
        n1,m1,n2,m2=[x.convert('RGB') for x in (n1,m1,n2,m2)]
        old={r['key']:r for r in lines_a}
        out=[]
        for r in lines_b:
            q=old.get(r['key'])
            item={'key':r['key'],'text':r['text'],'minimum':r['minimum'],'rect':r['rect'],'native':r.get('native',False)}
            if not q or q['text']!=r['text'] or max(abs(a-b) for a,b in zip(q['rect'],r['rect']))>.25:
                out.append({**item,'status':'unresolved','reason':'line_geometry'});continue
            x0,y0,x1,y1=r['clip']
            box=(math.ceil(x0),math.ceil(y0),math.floor(x1),math.floor(y1))
            if box[2]<=box[0] or box[3]<=box[1]:continue
            a,b,c,d=[list(im.crop(box).getdata()) for im in (n1,m1,n2,m2)]
            fg=parse_rgb(r['color']);fg0=parse_rgb(q['color'])
            if not fg or not fg0:
                out.append({**item,'status':'unresolved','reason':'foreground_color'});continue
            # Use changed backdrop pixels, not antialiased edge colors.
            # The entire visible line box is a conservative background bound;
            # core glyphs supply a second independent, location-specific bound.
            changed=sum(max(abs(x-y) for x,y in zip(p,z))>2 for p,z in zip(b,d))
            if not changed:
                out.append({**item,'status':'unchanged','changed_pixels':0});continue
            if r['complex'] or q['complex'] or r['opacity']!=1 or q['opacity']!=1:
                out.append({**item,'status':'unresolved','reason':'compositing','changed_pixels':changed});continue
            def core(f,normal,back):
                return [i for i,(p,z) in enumerate(zip(normal,back)) if max(abs(p[k]-(f[k]*f[3]+z[k]*(1-f[3]))) for k in range(3))<=12 and max(abs(p[k]-z[k]) for k in range(3))>=5]
            cores0=core(fg0,a,b);cores1=core(fg,c,d)
            bound0=min(ratio(fg0,p) for p in b);bound1=min(ratio(fg,p) for p in d)
            core0=min((ratio(fg0,b[i]) for i in cores0),default=None)
            core1=min((ratio(fg,d[i]) for i in cores1),default=None)
            item.update(changed_pixels=changed,full_line_before=bound0,full_line_after=bound1,core_before=core0,core_after=core1,core_count_before=len(cores0),core_count_after=len(cores1),partial=r['partial'])
            if bound1>=r['minimum']:
                item['status']='pass_bound'
            elif core1 is None or core0 is None:
                item.update(status='unresolved',reason='no_core_pixels')
            elif core1<r['minimum'] and (core0>=r['minimum'] or core1<core0-.01):
                item['status']='regression'
            elif core1<r['minimum']:
                item['status']='preexisting_low'
            else:
                item['status']='review_bound'
            out.append(item)
        return out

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
    def masked(page,case,phase):
        lines=page.evaluate(TEXT_LINES)
        assert page.evaluate(MASK,True)
        try:
            settle(page)
            path=OUT/(case+'-'+phase+'-masked.png')
            digest=capture(page,path)
            after=page.evaluate(TEXT_LINES)
            # Foreground color changes intentionally, geometry must not.
            assert [(r['key'],r['rect']) for r in lines]==[(r['key'],r['rect']) for r in after]
        finally:
            assert page.evaluate(MASK,False)
            settle(page)
        return path,digest,lines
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
            controls=[]
            if not active:
                page.evaluate(STYLES,True)
                controls=[a]
                for i in range(3):
                    settle(page)
                    q=OUT/(case+'-aa-'+str(i)+'.png')
                    capture(page,q)
                    controls.append(q)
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
                    style_diff=page.evaluate(STYLES,False)
                    check(style_diff['count']==0,case,'all_computed_styles',style_diff)
                    aa=[diff_detail(a,q) for q in controls[1:]]
                    ab=[diff_detail(q,b) for q in controls]
                    # Require an exact cross-pair match, not a pixel tolerance.
                    # If the first pair differs, also require independent A/A variation.
                    exact=any(x['count']==0 for x in ab)
                    explained=pixels['equal'] or (exact and any(x['count']>0 for x in aa))
                    check(explained,case,'control_pixels',{'aa':aa,'ab':ab,'style_diff':style_diff})
                    (OUT/(case+'-aa.json')).write_text(json.dumps({'aa':aa,'ab':ab,'styles':style_diff,'original_equal':pixels['equal'],'exact_cross_pair':exact,'sha256':{q.name:hashlib.sha256(q.read_bytes()).hexdigest() for q in controls+[b]}},indent=2))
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
        # Separate measurement pass: normal PNGs above are never masked.
        # Cover the full scroll range with overlapping viewports.
        if active:
            step=max(120,page.viewport_size['height']-250)
            for y in sorted(set(list(range(0,maximum+1,step))+[maximum])):
                case=f'{ENGINE}-{width}-{theme}-{name}-contrast-{y}'
                page.evaluate("y=>scrollTo({top:y,behavior:'instant'})",y)
                settle(page)
                pa=OUT/(case+'-a.png')
                ha=capture(page,pa)
                ma,hma,la=masked(page,case,'a')
                restored=OUT/(case+'-a-restored.png')
                capture(page,restored)
                # Compare the same paint state before and after the mask.
                # Any persistent text-mask artifact invalidates measurement.
                check(diff_detail(pa,restored)['count']==0,case,'mask_restore_a',diff_detail(pa,restored))
                assert page.evaluate(TOGGLE,[True,PATCH])
                try:
                    settle(page)
                    pb=OUT/(case+'-b.png')
                    hb=capture(page,pb)
                    mb,hmb,lb=masked(page,case,'b')
                    restored_b=OUT/(case+'-b-restored.png')
                    capture(page,restored_b)
                    check(diff_detail(pb,restored_b)['count']==0,case,'mask_restore_b',diff_detail(pb,restored_b))
                    measured=measure_lines(pa,ma,pb,mb,la,lb)
                    rejected=[r for r in measured if r['status'] in ('regression','unresolved','review_bound')]
                    check(not rejected,case,'pixel_contrast_review',rejected)
                    (OUT/(case+'.json')).write_text(json.dumps({'case':case,'sha256':{pa.name:ha,ma.name:hma,pb.name:hb,mb.name:hmb},'lines_before':la,'lines_after':lb,'measured':measured},ensure_ascii=False,indent=2))
                    print(case,'contrast lines',len(measured),'pending',len(rejected),flush=True)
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
