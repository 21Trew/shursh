"""Isolated target capture on the original CI database and source commit."""
import os, json, re, math, hashlib
from pathlib import Path
from urllib.parse import urlsplit
import pytest
from playwright.sync_api import sync_playwright, expect
from test_cloud import application, db_setup, login, call, IDS, browser_login
from test_pr4_acceptance import browser_https

SHA = '1c3b93e58426dfc47769dbcd81e7a4459e0ae79c'
VIEWPORTS = ((320,568),(390,844),(1440,900))

def nums(s):
    return [float(x) for x in re.findall(r'[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?',s)]

def geometry(row):
    g=row['geometry']; e=g['elementRect']; m=g['marker']
    w,h=float(m['width'].removesuffix('px')),float(m['height'].removesuffix('px'))
    left,top=float(m['left'].removesuffix('px')),float(m['top'].removesuffix('px'))
    ox,oy=nums(m['origin']); a,b,c,d,tx,ty=nums(m['transform'])
    det=a*d-b*c
    assert abs(det)>1e-8 and w>0 and h>0
    assert nums(m['clipPath'])==[0,0,100,0,100,100,0,100]
    rawx,rawy=m['borderRadius'].split('/')
    assert all(v.endswith('%') for v in (rawx+' '+rawy).split())
    rx=[n*w/100 for n in nums(rawx)]; ry=[n*h/100 for n in nums(rawy)]
    assert len(rx)==len(ry)==4
    scale=min(1,w/(rx[0]+rx[1]),w/(rx[3]+rx[2]),h/(ry[0]+ry[3]),h/(ry[1]+ry[2]))
    rx=[v*scale for v in rx]; ry=[v*scale for v in ry]
    margin=math.inf; ellipse=0.; points=[]
    assert g['textRects']
    for r in g['textRects']:
        for x in (r['x'],r['x']+r['width']):
            for y in (r['y'],r['y']+r['height']):
                X=x-e['x']-left-ox-tx; Y=y-e['y']-top-oy-ty
                u=(d*X-c*Y)/det+ox; v=(-b*X+a*Y)/det+oy
                margin=min(margin,u,v,w-u,h-v); points.append([u,v])
                for i,(cx,cy) in enumerate(((rx[0],ry[0]),(w-rx[1],ry[1]),(w-rx[2],h-ry[2]),(rx[3],h-ry[3]))):
                    if (u<cx if i in (0,3) else u>cx) and (v<cy if i in (0,1) else v>cy):
                        ellipse=max(ellipse,((u-cx)/rx[i])**2+((v-cy)/ry[i])**2)
    ratio=float(g['markerRatioBound'])
    assert margin>=0 and ellipse<=1 and ratio>=float(row['minimum']), (margin,ellipse,ratio)
    return dict(min_rect_margin_px=margin,max_corner_ellipse_value=ellipse,contrast_bound=ratio,text_corners_in_marker=points)

@pytest.mark.browser
def test_capture_seasonal_general_chat(browser_https,application,monkeypatch):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    cfg=conninfo_to_dict(os.environ['SHURSH_DATABASE_URL'])
    assert cfg.get('host') in ('localhost','127.0.0.1') and cfg.get('dbname')=='shursh_ci'
    assert urlsplit(browser_https).hostname=='localhost'
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    manager=login(application); member=login(application,'other@example.test')
    uid=str(IDS['other@example.test']); path=f'/api/admin/users/{uid}/themes'
    state=call(manager,'GET',path).json['theme']
    state=call(manager,'PATCH',path,{'themes':{'winter':True,'wonderland':True},'revision':state['revision']}).json['theme']
    assert set(state['available'])=={'base','winter','wonderland'}
    eid=call(member,'POST','/api/santas',{'title':'Winter UI fixture'},201).json['id']
    png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAU0lEQVR4nGP8/uY6Ay0BE01NH7Vg1AKqABbilb441A5nS9hVEqlr6AfRQMTBHPd0rEp9qhUIqknZORNNZOgH0agFoxaMWjBqwWCwgHG06Tj8LQAA5BoN6M6BEwYAAAAASUVORK5CYII='
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Winter photo','image_data':png},201)
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Winter wish'},201)
    out=Path(os.environ['SHURSH_MARKER_OUT'])
    audit=(Path.cwd()/'tests/contrast-audit.js').read_text(encoding='utf-8')
    results=[]; errors=[]
    def save():
        (out/'manifest.json').write_text(json.dumps({'sha':SHA,'expected':12,'results':results,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
    save()
    with sync_playwright() as play:
        for engine in ('chromium','webkit'):
            browser=getattr(play,engine).launch(headless=True)
            try:
                for season in ('winter','wonderland'):
                    state=call(manager,'GET',path).json['theme']
                    if state['active']!=season:
                        state=call(member,'PATCH','/api/profile/theme',{'theme':season,'revision':state['revision']}).json['theme']
                    assert state['active']==season
                    for width,height in VIEWPORTS:
                        stem=f'{season}-{engine}-{width}'
                        with psycopg.connect(os.environ['SHURSH_DATABASE_URL']) as con:
                            con.execute('DELETE FROM public.app_rate_limits')
                        ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},has_touch=width<=390,reduced_motion='no-preference',service_workers='block',device_scale_factor=1)
                        try:
                            ctx.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).hostname in ('localhost','127.0.0.1') or urlsplit(route.request.url).scheme in ('data','blob') else route.abort())
                            page=ctx.new_page(); page_errors=[]
                            page.on('pageerror',lambda error:page_errors.append(str(error)))
                            page.goto(browser_https+'/')
                            page.locator('.cookie-notice button').click()
                            browser_login(page,'other@example.test')
                            expect(page.locator('html')).to_have_attribute('data-christmas','')
                            assert page.evaluate('()=>currentUser.theme.active')==season
                            assert page.evaluate("()=>document.documentElement.hasAttribute('data-wonderland')")== (season=='wonderland')
                            page.evaluate('p=>nav(p)','/santa/'+str(eid))
                            expect(page.locator('.santa-game-hero')).to_be_visible()
                            tab=page.locator('#game-chat [data-chat-room="general"]')
                            expect(tab).to_be_visible()
                            expect(tab).to_have_attribute('aria-pressed','true')
                            expect(tab).to_have_text('Общий чат')
                            page.evaluate('()=>document.fonts.ready')
                            tab.evaluate("el=>el.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'})")
                            page.wait_for_function("""()=>{const b=document.querySelector('#game-chat [data-chat-room=general]'); if(!b)return false;const r=b.getBoundingClientRect(),s=getComputedStyle(b,'::before'); const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth&&s.content!=='none'&&Number(s.opacity)>=.9&&s.clipPath==='polygon(0px 0px, 100% 0px, 100% 100%, 0px 100%)'&&!!hit&&b.contains(hit)&&!b.getAnimations({subtree:true}).some(a=>a.playState==='running');}""",timeout=15000)
                            expect(page.locator('#game-chat [data-chat-room][aria-pressed="true"]')).to_have_count(1)
                            shot=out/f'{stem}.png'
                            page.screenshot(path=str(shot),animations='allow',timeout=15000)
                            rows=page.evaluate(audit,'body')
                            candidates=[r for r in rows if r.get('label')=='Общий чат' and r.get('tag')=='BUTTON']
                            assert len(candidates)==1,candidates
                            row=candidates[0]
                            (out/f'{stem}.json').write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding='utf-8')
                            assert row['status']!='fail',row
                            g=geometry(row); rect=row['geometry']['elementRect']
                            assert rect['x']>=0 and rect['y']>=0 and rect['x']+rect['width']<=width+0.01 and rect['y']+rect['height']<=height+0.01
                            assert not page_errors,page_errors
                            results.append(dict(case=stem,status='geometry-pass',width=width,height=height,browser_version=browser.version,png_sha256=hashlib.sha256(shot.read_bytes()).hexdigest(),**g))
                            print(stem, 'PASS', flush=True)
                        except Exception as error:
                            errors.append({'case':stem,'error':str(error)})
                            print(stem,'FAIL',str(error),flush=True)
                        finally:
                            ctx.close(); save()
            finally:
                browser.close()
    assert len(results)==12 and not errors,errors
