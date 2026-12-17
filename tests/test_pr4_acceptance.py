"""PR #4 acceptance: six authenticated tabs × four responsive viewports.

Runs only against browser_http, a localhost Flask server backed by disposable
shursh_ci PostgreSQL; Supabase Auth transport is mocked by the test fixture.
Never execute this module against a hosted database or a real user account.

MutationObserver counts DOM mutations, NOT browser paint/compositor frames.
The navigation time is browser performance.now() through the E2E readiness
assertion (includes the automation scheduling/polling overhead).
"""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright, expect

from test_cloud import browser_http, browser_login, application, db_setup

ROUTES = (
    ("/", "С возвращением", ':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/"]:visible'),
    ("/lists", "Вишлисты", ':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/lists"]:visible'),
    ("/santas", "Тайный Санта", ':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/santas"]:visible'),
    ("/friends", "Друзья", ':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/friends"]:visible'),
    ("/profile", "Мой профиль", ':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/profile"]:visible'),
    ("/notifications", "Уведомления", "header .header-bell"),
)
VIEWPORTS = (375, 390, 768, 1024, 1440)



@pytest.fixture
def browser_https(application, tmp_path):
    """HTTPS test origin is required: WebKit does not persist Secure cookies
    on HTTP localhost, while all real Production auth uses HTTPS.
    Only the CI-local Flask application and disposable database are used.
    """
    import subprocess
    import threading
    from werkzeug.serving import make_server, WSGIRequestHandler

    cert=tmp_path/"localhost.crt"
    key=tmp_path/"localhost.key"
    subprocess.run(
        ["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
         "-subj","/CN=localhost","-addext",
         "subjectAltName=DNS:localhost,IP:127.0.0.1",
         "-keyout",str(key),"-out",str(cert)],
        check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,
    )
    class PrivateHttpsHandler(WSGIRequestHandler):
        def log_request(self, code='-', size='-'):
            pass

    server=make_server(
        "127.0.0.1",0,application,threaded=True,
        ssl_context=(str(cert),str(key)),
        request_handler=PrivateHttpsHandler,
    )
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    try:
        yield f"https://localhost:{server.server_port}"
    finally:
        server.shutdown()
        worker.join(timeout=5)
OUTPUT = Path("artifacts/pr4-ui")

AUDIT_JS = r"""() => {
  const root = document.querySelector('#app');
  if (!root) throw new Error('App root missing');
  const seen = new WeakSet();
  root.querySelectorAll('*').forEach(el => seen.add(el));
  seen.add(root);
  const empty = () => ({mutationRecords:0, attributes:0, characterData:0,
    childList:0, addedElements:0, removedElements:0,
    newElements:0, reusedElements:0});
  const audit = {counts:empty(), started:0};
  const inspect = (node, added) => {
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const all = [node, ...node.querySelectorAll('*')];
    audit.counts[added ? 'addedElements' : 'removedElements'] += all.length;
    if (added) for (const el of all) {
      if (seen.has(el)) audit.counts.reusedElements++;
      else {seen.add(el);audit.counts.newElements++;}
    }
  };
  const tally = records => {
    for (const record of records) {
      audit.counts.mutationRecords++;
      audit.counts[record.type]++;
      if (record.type === 'childList') {
        record.addedNodes.forEach(n => inspect(n, true));
        record.removedNodes.forEach(n => inspect(n, false));
      }
    }
  };
  const observer = new MutationObserver(tally);
  observer.observe(root,{subtree:true,childList:true,attributes:true,
                         characterData:true});
  audit.begin = () => {
    observer.takeRecords(); // ignore mutations from the previous navigation
    audit.counts = empty();
    audit.started = performance.now();
  };
  audit.end = () => {
    tally(observer.takeRecords());
    return {...audit.counts,
      observedNavMs:Math.round((performance.now()-audit.started)*10)/10};
  };
  window.__pr4Audit = audit;
}"""


def _layout(page, width, path):
    return page.evaluate("""({width, path}) => {
      const doc = document.documentElement;
      const header = document.querySelector('.site-header');
      const footer = document.querySelector('footer');
      const bell = header?.querySelector('.header-bell');
      const main = document.querySelector('#page-view main');
      const nav = document.querySelector('#mobile-nav .mobile-nav-bar:not([hidden])') && innerWidth<=760 ? document.querySelector('#mobile-nav .mobile-nav-bar') : header?.querySelector('.nav');
      const r = el => {
        if (!el) return null;
        const b = el.getBoundingClientRect();
        return {x:Math.round(b.x), right:Math.round(b.right),
                width:Math.round(b.width), height:Math.round(b.height)};
      };
      const spacing=[];
      if(main){
        for(const el of [main,...main.querySelectorAll('section,div,article,aside,h1,h2,h3,h4,p,form,ul,li,button,a,label,input,textarea')]){
          if(el.closest('svg')||!el.getClientRects().length)continue;
          const style=getComputedStyle(el),b=el.getBoundingClientRect();
          if(style.display==='none'||style.visibility==='hidden'||style.position==='fixed'||style.position==='absolute'||!b.height)continue;
          const px=key=>Number.parseFloat(style[key])||0;
          const values={marginTop:px('marginTop'),marginBottom:px('marginBottom'),paddingTop:px('paddingTop'),paddingBottom:px('paddingBottom'),rowGap:px('rowGap')};
          spacing.push({tag:el.tagName.toLowerCase(),classes:typeof el.className==='string'?el.className:'',height:Math.round(b.height),...values});
        }
      }
      const topSpacing=spacing.slice().sort((a,b)=>
        Math.max(b.marginTop,b.marginBottom,b.paddingTop,b.paddingBottom,b.rowGap)-
        Math.max(a.marginTop,a.marginBottom,a.paddingTop,a.paddingBottom,a.rowGap)).slice(0,25);
      return {width,path,docWidth:doc.scrollWidth,viewport:innerWidth,spacing:{visibleElements:spacing.length,topSpacing},
        header:r(header),footer:r(footer),main:r(main),bell:r(bell),
        nav:r(nav),navScrollWidth:nav?.scrollWidth||0,
        navClientWidth:nav?.clientWidth||0,
        hasMetrics:!!document.querySelector('.dashboard-metrics'),
        hasHeaderNotificationsNav:!!nav?.querySelector('[data-nav="/notifications"]'),
        hasEmojiAvatar:!!main?.querySelector('.emoji-avatar'),
        errorVisible:!!main?.querySelector('.error-page'),
        heading:main?.querySelector('h1')?.textContent?.trim()||''};
    }""", {"width":width,"path":path})


@pytest.mark.browser
def test_pr4_six_tabs_dom_http_timings_and_all_viewports(browser_http):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    findings = []
    errors = []
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            for width in VIEWPORTS:
                context = browser.new_context(
                    viewport={"width":width,"height":860},
                    device_scale_factor=1,
                    reduced_motion="reduce",
                )
                page = context.new_page()
                page.set_default_timeout(15000)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(browser_http + "/", wait_until="domcontentloaded")
                browser_login(page)
                expect(page.locator(".dashboard-page")).to_be_visible()
                expect(page.locator("header .header-bell")).to_be_visible()
                page.wait_for_function("() => typeof ownerWarmupReady !== 'undefined' && ownerWarmupReady && !socialUnreadBusy",timeout=15000)
                page.evaluate("""() => {
                    window.__pr4Header = document.querySelector("header");
                    window.__pr4Footer = document.querySelector("footer");
                }""")
                page.locator("main").evaluate(
                    "(el) => el.dataset.acceptanceTab = '/'"
                )
                page.evaluate(AUDIT_JS)
                requests = []
                page.on("request", lambda request: requests.append({
                    "method":request.method,
                    "url":request.url,
                }) if request.url.startswith(browser_http) else None)

                # First visits load data, warm visits must use the original
                # six DOM trees without new API reads or reconstruction.
                for phase, routes in (
                    ("cold", ROUTES[1:]),
                    ("warm", ROUTES),
                ):
                    for path, heading, selector in routes:
                        before = len(requests)
                        page.evaluate("window.__pr4Audit.begin()")
                        (page.evaluate("() => nav('/notifications')") if path=='/notifications' else page.locator(selector).click())
                        expect(page.locator("#page-view main h1").first).to_contain_text(heading)
                        expect(page.locator("#page-view")).not_to_have_attribute(
                            "aria-busy", "true"
                        )
                        dom = page.evaluate("window.__pr4Audit.end()")
                        calls = requests[before:]
                        api = [r for r in calls
                               if urlsplit(r["url"]).path.startswith("/api/")]
                        layout = _layout(page, width, path)
                        findings.append({
                            "width":width,"phase":phase,"tab":path,
                            "dom":dom,"httpRequests":len(calls),
                            "apiRequests":len(api),
                            "apiByMethod":{
                                method:sum(r["method"] == method for r in api)
                                for method in ("GET","POST","PATCH","DELETE")
                            },
                            "layout":layout
                        })
                        assert not layout["errorVisible"], (width, phase, path)
                        assert layout["docWidth"] <= width + 2, (
                            "Page-wide horizontal overflow",width,phase,path,
                            layout["docWidth"]
                        )
                        assert layout["header"] and layout["footer"] and layout["main"]
                        assert layout["bell"] and layout["bell"]["width"] >= 40
                        assert not layout["hasHeaderNotificationsNav"]
                        assert not layout["hasMetrics"]
                        if path == "/profile":
                            assert layout["hasEmojiAvatar"]
                        if phase == "cold":
                            page.locator("main").evaluate(
                                "(el, key) => el.dataset.acceptanceTab = key",
                                path
                            )
                        else:
                            assert page.locator("main").get_attribute(
                                "data-acceptance-tab"
                            ) == path, ("DOM tree was rebuilt",width,path)
                            assert dom["newElements"] == 0, (
                                "New elements during cached tab return",
                                width,path,dom
                            )
                            assert not api, ("Unexpected warm navigation API",width,path,api)
                        # Screenshots contain only fake CI fixture users, no
                        # real cookies, credentials, or hosted account details.
                        page.screenshot(
                            path=str(OUTPUT / f"{width}-{phase}-{path.strip('/') or 'home'}.png"),
                            full_page=True, animations="disabled"
                        )
                        assert page.evaluate("""() =>
                            document.querySelector("header") === window.__pr4Header &&
                            document.querySelector("footer") === window.__pr4Footer
                        """)

                # Clicking already active tab should do no app work.
                page.evaluate("window.__pr4Audit.begin()")
                before = len(requests)
                assert page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/notifications"]:visible').count() == 0
                page.locator("header .header-bell").click()
                expect(page.get_by_role("dialog",name="Уведомления")).to_be_visible()
                expect(page.locator('[data-notification-tab]')).to_have_count(4)
                page.evaluate("window.__pr4Audit.end()")
                page.keyboard.press("Escape")
                expect(page.get_by_role("dialog",name="Уведомления")).to_have_count(0)
                context.close()
        finally:
            browser.close()

    OUTPUT.joinpath("metrics.json").write_text(
        json.dumps(findings,ensure_ascii=False,indent=2),encoding="utf-8"
    )
    assert not errors, ("Browser runtime errors",errors)
    summary = {
        "scope":"CI-local-PostgreSQL-mocked-Auth-Chromium",
        "viewports":list(VIEWPORTS),"tabs":[r[0] for r in ROUTES],
        "measure":"MutationObserver DOM mutations (not visual paints); "
                  "browser-to-E2E-ready elapsed time",
        "results":[{
            "width":width,"phase":phase,
            "n":len(samples),
            "http":sum(x["httpRequests"] for x in samples),
            "api":sum(x["apiRequests"] for x in samples),
            "newElements":sum(x["dom"]["newElements"] for x in samples),
            "mutationRecords":sum(x["dom"]["mutationRecords"] for x in samples),
            "maxObservedNavMs":max(x["dom"]["observedNavMs"] for x in samples),
        } for width in VIEWPORTS for phase in ("cold","warm")
          if (samples := [x for x in findings
                          if x["width"] == width and x["phase"] == phase])]
    }
    print("SHURSH_PR4_UI_AUDIT="+json.dumps(summary,ensure_ascii=False))


@pytest.mark.browser
def test_pr4_profile_mobile_sheet_and_footer(browser_http):
    """Protect removal of profile cruft and bottom sheet position at 375px."""
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width":375,"height":812},
                                    reduced_motion="reduce")
            page.goto(browser_http + "/")
            browser_login(page)
            page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/profile"]:visible').click()
            expect(page.locator("main h1").first).to_have_text("Мой профиль")
            expect(page.locator(".profile-public-lists")).to_have_count(0)
            expect(page.locator(".profile-visibility")).to_have_count(0)
            expect(page.locator(".social-page-heading")).to_contain_text(
                "Почта остаётся приватной"
            )
            assert "Почта остаётся приватной." not in page.locator(
                ".social-page-heading"
            ).inner_text()
            expect(page.locator("footer nav")).to_have_count(0)
            expect(page.locator("header .header-bell")).to_be_visible()
            assert page.locator("header .header-bell").evaluate(
                "(el) => getComputedStyle(el).borderTopWidth"
            ) == "0px"
            page.locator('[data-social-action="edit-profile"]').click()
            expect(page.locator(".modal")).to_be_visible()
            box = page.locator(".modal").bounding_box()
            assert box is not None and box["y"] >= 11 and abs(box["y"]+box["height"]-812)<=1, box
            assert abs(box["x"])<=1 and abs(box["width"]-375)<=1, box
            assert page.locator(".modal-backdrop").evaluate("(el) => +getComputedStyle(el).zIndex") > page.locator("header.site-header").evaluate("(el) => +getComputedStyle(el).zIndex")
        finally:
            browser.close()


@pytest.mark.browser
def test_pr4_santa_illustration_and_panels(browser_http):
    """The gift-card ornament must remain SVG; never render as a system emoji."""
    import re
    from uuid import uuid4
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width":390,"height":844},
                                    reduced_motion="reduce")
            page.goto(browser_http + "/")
            browser_login(page)
            page.locator('button[data-open="santa"]').first.click()
            page.locator("#fld-title").fill("UI polish "+uuid4().hex[:7])
            page.locator(
                '#modal-form button[type="submit"], .modal-fixed-footer button[type="submit"]'
            ).click()
            expect(page).to_have_url(re.compile(r"/santa/\d+$"))
            expect(page.locator("#game-chat")).to_be_visible()
            cards = page.locator(".santa-detail-layout > div:first-child > .panel")
            assert cards.count() >= 2
            first = cards.nth(0).bounding_box()
            second = cards.nth(1).bounding_box()
            assert first and second
            assert second["y"]-first["y"]-first["height"] >= 12, (
                "Missing Santa panel gap",first,second
            )
            page.locator(':is(header,#mobile-nav) [data-nav="/santas"]:visible').click()
            expect(page.locator(".santa-list-card")).to_have_count(1)
            expect(page.locator(".santa-list-card .sparkle-deco svg")).to_have_count(1)
            assert "✳" not in page.locator(".santa-list-card").first.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        finally:
            browser.close()


@pytest.mark.browser
def test_pr4_prefetch_makes_first_visits_and_hour_old_tabs_nonblocking(browser_http):
    '''Authenticated root prefetches all six owner tabs, and restores them offline.'''
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as play:
        browser=play.chromium.launch(headless=True,args=["--no-sandbox"])
        try:
            page=browser.new_page(viewport={"width":390,"height":844},
                                  reduced_motion="reduce")
            page.goto(browser_http+"/")
            browser_login(page)
            page.wait_for_function("() => typeof ownerWarmupReady !== 'undefined' && ownerWarmupReady && !socialUnreadBusy",timeout=15000)
            traffic=[]
            page.on("request", lambda request: traffic.append(request.url)
                    if "/api/" in request.url else None)
            # All first visits are in-memory, including social routes which
            # previously blocked on three separate HTTP requests.
            for path,heading,selector in ROUTES[1:]:
                (page.evaluate("() => nav('/notifications')") if path=='/notifications' else page.locator(selector).click())
                expect(page.locator("#page-view main h1").first).to_contain_text(heading)
                expect(page.locator(".route-skeleton")).to_have_count(0)
            assert not traffic, ("Prefetched first visits unexpectedly fetched", traffic)
            page.context.set_offline(True)
            page.evaluate("() => { window.__pr4Clock=Date.now; Date.now=()=>window.__pr4Clock()+60*60*1000; }")
            # One hour later (> previous 10min DOM cache and 45s API TTL)
            # the app must still work offline with its intact DOM trees.
            for path,heading,selector in ROUTES:
                (page.evaluate("() => nav('/notifications')") if path=='/notifications' else page.locator(selector).click())
                expect(page.locator("#page-view main h1").first).to_contain_text(heading)
                expect(page.locator(".route-skeleton")).to_have_count(0)
                expect(page.locator(".error-page")).to_have_count(0)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        finally:
            browser.close()


@pytest.mark.browser
def test_ui_gallery_layout_and_interaction_regression():
    """Local UI-kit browser visual contract + screenshots, not a pixel diff.

    Uses the same production CSS as the application, but no real account/API.
    Exact pixels of screenshots are reviewed as artifacts; computed layout/token
    invariants fail CI automatically on supported responsive widths.
    """
    from pathlib import Path
    import json

    from playwright.sync_api import sync_playwright, expect

    root = Path(__file__).resolve().parents[1]
    gallery = root / "tools" / "ui-gallery.html"
    assert gallery.exists()
    out = root / "artifacts" / "pr4-ui" / "gallery"
    out.mkdir(parents=True, exist_ok=True)
    report = []
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            for width in (375, 390, 768, 1024, 1440):
                context = browser.new_context(
                    viewport={"width": width, "height": 860},
                    reduced_motion="reduce",
                    device_scale_factor=1,
                )
                page = context.new_page()
                page.goto(gallery.as_uri(), wait_until="load")
                expect(page.locator("#gallery-open-modal")).to_be_visible()
                expect(page.locator(".gallery-swatch")).to_have_count(8)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), (
                    "Page-wide overflow", width
                )
                values = page.evaluate("""() => {
                    const css = getComputedStyle(document.documentElement);
                    const prop = name => css.getPropertyValue(name).trim();
                    const style = el => getComputedStyle(document.querySelector(el));
                    const rect = el => {
                        const b=document.querySelector(el).getBoundingClientRect();
                        return {width:b.width,height:b.height,x:b.x,right:b.right};
                    };
                    return {
                        color:prop('--paper'),
                        focus:prop('--focus-color'),
                        controlRadius:prop('--radius-control'),
                        panelRadius:prop('--radius-panel'),
                        buttonRadius:style('.btn').borderRadius,
                        panelComputedRadius:style('.panel').borderRadius,
                        fieldComputedRadius:style('.field input').borderRadius,
                        buttonMinHeight:parseFloat(style('.btn').minHeight),
                        fieldMinHeight:parseFloat(style('.field input').minHeight),
                        galleryIndex:rect('.gallery-index'),
                        panel:rect('.gallery-demo-forms'),
                    };
                }""")
                assert values["color"] == "#f9f7ef", values
                assert values["focus"] == "#7760b9", values
                assert values["controlRadius"] == "13px", values
                assert values["panelRadius"] == "24px", values
                assert values["buttonRadius"] == "100px", values
                assert values["panelComputedRadius"] == "24px", values
                assert values["fieldComputedRadius"] == "13px", values
                assert values["buttonMinHeight"] >= 49, values
                assert values["fieldMinHeight"] >= 48, values
                assert values["panel"]["x"] >= -1, values
                assert values["panel"]["right"] <= width + 1, values
                # Interactive UI: toast and tabs (no re-render of unrelated cards).
                page.locator('[data-gallery-toast]').first.click()
                expect(page.locator("#toast-root .toast")).to_have_text("Создан новый вишлист")
                page.locator('#gallery-nav-2').click()
                expect(page.locator('#gallery-nav-2')).to_have_attribute("aria-selected", "true")
                expect(page.locator('#gallery-tab-2')).to_be_visible()
                expect(page.locator('#gallery-tab-1')).to_be_hidden()
                page.locator('#gallery-nav-1').click()
                expect(page.locator('#gallery-tab-1')).to_be_visible()
                page.screenshot(
                    path=str(out / f"{width}-gallery.png"),
                    full_page=True,
                    animations="disabled",
                )
                page.locator("#toast-root").evaluate("(el) => el.replaceChildren()")
                page.locator("#gallery-open-modal").click()
                expect(page.get_by_role("dialog", name="Добавить желание")).to_be_visible()
                geometry = page.locator("#gallery-modal .modal").bounding_box()
                assert geometry
                if width <= 760:
                    assert geometry["x"] <= 2
                    assert geometry["width"] >= width-2
                    assert abs(geometry["y"]+geometry["height"]-860) <= 2
                page.screenshot(
                    path=str(out / f"{width}-dialog.png"),
                    full_page=False,
                    animations="disabled",
                )
                page.keyboard.press("Escape")
                expect(page.locator("#gallery-modal")).to_be_hidden()
                expect(page.locator("#gallery-open-modal")).to_be_focused()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), width
                report.append({"viewport":width,"tokens":values,"dialog":geometry})
                context.close()
        finally:
            browser.close()
    (out/"geometry.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))


@pytest.mark.browser
def test_ui_gallery_stable_palette_screenshot_baseline_chromium_webkit():
    """Pixel compare stable screenshot paint samples; other visuals are reviewed."""
    from io import BytesIO
    from PIL import Image, ImageChops

    root=Path(__file__).resolve().parents[1]
    gallery=root/"tools"/"ui-gallery.html"
    baseline=Image.open(root/"tests"/"baselines"/"ui-gallery-palette.png").convert("RGB")
    assert baseline.size==(96,192)
    with sync_playwright() as play:
        for engine in ("chromium","webkit"):
            browser=getattr(play,engine).launch(headless=True,args=["--no-sandbox"] if engine=="chromium" else [])
            try:
                for width in (375,390,768,1024,1440):
                    context=browser.new_context(
                        viewport={"width":width,"height":860},
                        reduced_motion="reduce",device_scale_factor=1,
                        is_mobile=(engine=="webkit" and width<=390),
                        has_touch=(engine=="webkit" and width<=390),
                    )
                    page=context.new_page()
                    page.goto(gallery.as_uri(),wait_until="load")
                    swatches=page.locator(".gallery-swatch-color")
                    expect(swatches).to_have_count(8)
                    actual=Image.new("RGB",(96,192))
                    for i in range(8):
                        # Screenshot the actual rendered element, then sample
                        # its flat-color center with no borders or text.
                        image=Image.open(BytesIO(swatches.nth(i).screenshot())).convert("RGB")
                        assert image.width>=96 and image.height>=44, (
                            engine,width,i,image.size
                        )
                        left=(image.width-96)//2
                        actual.paste(image.crop((left,20,left+96,44)),(0,i*24))
                    target=OUTPUT/"palette"
                    target.mkdir(parents=True,exist_ok=True)
                    actual.save(target/f"{engine}-{width}-actual.png")
                    delta=ImageChops.difference(actual,baseline)
                    assert delta.getbbox() is None, (
                        "Unexpected UI palette pixels",
                        engine,width,
                        sum(1 for p in delta.getdata() if p!=(0,0,0)),
                    )
                    context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_webkit_responsive_ui_gallery_visual_and_keyboard():
    """Mobile Safari engine + tablet/desktop width: screenshot/keyboard gates."""
    gallery=Path(__file__).resolve().parents[1]/"tools"/"ui-gallery.html"
    errors=[]
    with sync_playwright() as play:
        browser=play.webkit.launch(headless=True)
        try:
            for width in (375,390,768,1024,1440):
                context=browser.new_context(
                    viewport={"width":width,"height":860},device_scale_factor=1,
                    reduced_motion="reduce",has_touch=width<=390,
                    is_mobile=width<=390,
                )
                page=context.new_page()
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(gallery.as_uri(),wait_until="load")
                expect(page.locator(".gallery-swatch")).to_have_count(8)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"), (
                    width,"horizontal overflow in WebKit gallery"
                )
                page.locator("#gallery-nav-2").click()
                expect(page.locator("#gallery-tab-2")).to_be_visible()
                expect(page.locator("#gallery-tab-1")).to_be_hidden()
                output=OUTPUT/"webkit"
                output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(output/f"{width}-gallery.png"),
                                full_page=True,animations="disabled")
                page.locator("#gallery-open-modal").click()
                modal=page.get_by_role("dialog",name="Добавить желание")
                expect(modal).to_be_visible()
                rect=page.locator("#gallery-modal .modal").bounding_box()
                assert rect is not None
                if width<=760:
                    assert rect["x"]<=2 and rect["width"]>=width-2,rect
                    assert abs(rect["y"]+rect["height"]-860)<=2,rect
                expect(page.locator("#gallery-wish-modal")).to_be_focused()
                page.screenshot(path=str(output/f"{width}-dialog.png"),
                                full_page=False,animations="disabled")
                page.keyboard.press("Escape")
                expect(page.locator("#gallery-modal")).to_be_hidden()
                expect(page.locator("#gallery-open-modal")).to_be_focused()
                context.close()
        finally:
            browser.close()
    assert not errors, errors


@pytest.mark.browser
def test_webkit_mobile_six_tabs_and_create_flows(browser_https):
    """Mock-account WebKit: responsive navigation, wishlist and Santa details."""
    from uuid import uuid4
    import re
    errors=[]
    spacing_findings=[]
    with sync_playwright() as play:
        browser=play.webkit.launch(headless=True)
        try:
            for width in (375,390):
                context=browser.new_context(
                    viewport={"width":width,"height":844},
                    is_mobile=True,has_touch=True,device_scale_factor=1,
                    reduced_motion="reduce",ignore_https_errors=True,
                )
                page=context.new_page()
                page.set_default_timeout(15000)
                page.on("pageerror",lambda error:errors.append(str(error)))
                statuses=[]
                page.on("response", lambda response: statuses.append(
                    (urlsplit(response.url).path, response.status)
                ) if urlsplit(response.url).path.startswith("/api/") else None)
                page.goto(browser_https+"/",wait_until="domcontentloaded")
                login_requests=[]
                page.on("request",lambda req: login_requests.append((req.is_navigation_request(),req.headers.get("content-type","")))
                        if urlsplit(req.url).path=="/api/login" and req.method=="POST" else None)
                browser_login(page)
                assert len(login_requests)==1 and login_requests[0][0] and login_requests[0][1].startswith("application/x-www-form-urlencoded"), login_requests
                # Verify browser accepted the Production-like Secure session cookie.
                assert any(c["name"]=="shursh_sid" and c["secure"]
                           for c in context.cookies()), "WebKit HTTPS session cookie missing"
                try:
                    expect(page.locator(".dashboard-page")).to_be_visible(timeout=10000)
                except AssertionError:
                    diagnostics=OUTPUT/"webkit"/"diagnostics"
                    diagnostics.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(diagnostics/f"{width}-after-login.png"),
                                    full_page=True,animations="disabled")
                    state=page.evaluate("""() => ({
                        pathname: location.pathname,
                        route: typeof currentPath==='function' ? currentPath():null,
                        hasCurrentUser: typeof currentUser!=='undefined' && !!currentUser,
                        renderedOwnerTab: typeof renderedOwnerTab==='undefined'?null:renderedOwnerTab,
                        renderStarted: typeof renderStarted==='undefined'?null:renderStarted,
                        busy: document.querySelector('#page-view')?.getAttribute('aria-busy'),
                        mainClass: document.querySelector('main')?.className||null,
                        mainHeading: document.querySelector('main h1')?.textContent||null,
                        modalVisible: !!document.querySelector('.modal-backdrop'),
                    })""")
                    raise AssertionError(
                        f"WebKit login rendered no dashboard: width={width}, "
                        f"state={state}, apiStatuses={statuses}, "
                        f"browserErrors={errors}"
                    )
                page.wait_for_function(
                    "() => typeof ownerWarmupReady !== 'undefined' && ownerWarmupReady",
                    timeout=15000,
                )
                page.evaluate("window.__uiHeader=document.querySelector('header')")
                out=OUTPUT/"webkit"/"flows"/str(width)
                out.mkdir(parents=True,exist_ok=True)
                # All six authenticated owner tabs, horizontal navigation and footer.
                for path,heading,selector in ROUTES:
                    (page.evaluate("() => nav('/notifications')") if path=='/notifications' else page.locator(selector).click())
                    expect(page.locator("#page-view main h1").first).to_contain_text(heading)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"), (
                        width,path,"page overflow"
                    )
                    assert page.evaluate("document.querySelector('header')===window.__uiHeader")
                    spacing_findings.append(_layout(page,width,path))
                    (OUTPUT/'webkit'/'spacing-metrics.json').write_text(json.dumps(spacing_findings,ensure_ascii=False,indent=2),encoding='utf-8')
                    page.screenshot(path=str(out/f"route-{path.strip('/') or 'home'}.png"),
                                    full_page=True,animations="disabled")
                # Long profile modal: edge-to-edge bottom sheet.
                page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/profile"]:visible').click()
                page.locator('[data-social-action="edit-profile"]').click()
                expect(page.locator(".modal")).to_be_visible()
                bbox=page.locator(".modal").bounding_box()
                assert bbox and bbox["y"]>=11 and abs(bbox["y"]+bbox["height"]-844)<=1 and abs(bbox["x"])<=1 and abs(bbox["width"]-width)<=1,bbox
                page.screenshot(path=str(out/"profile-dialog.png"),
                                full_page=False,animations="disabled")
                page.keyboard.press("Escape")
                expect(page.locator(".modal-backdrop")).to_have_count(0)
                # Creation form and saved list page.
                page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/lists"]:visible').click()
                page.locator('main button[data-open="list"]').first.click()
                title="WebKit список "+uuid4().hex[:6]
                page.locator("#fld-title").fill(title)
                page.locator('#modal-form button[type="submit"], .modal-fixed-footer button[type="submit"]').click()
                expect(page).to_have_url(re.compile(r"/list/\d+$"))
                expect(page.locator("main h1")).to_contain_text(title)
                page.screenshot(path=str(out/"wishlist-detail.png"),
                                full_page=True,animations="disabled")
                # Santa game and chat, including initial loading and compact panels.
                page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/santas"]:visible').click()
                page.locator('main button[data-open="santa"]').first.click()
                game_title="WebKit игра "+uuid4().hex[:6]
                page.locator("#fld-title").fill(game_title)
                page.locator('#modal-form button[type="submit"], .modal-fixed-footer button[type="submit"]').click()
                expect(page).to_have_url(re.compile(r"/santa/\d+$"))
                expect(page.locator("main h1")).to_contain_text(game_title)
                expect(page.locator("#game-chat")).to_be_visible()
                page.screenshot(path=str(out/"santa-detail.png"),
                                full_page=True,animations="disabled")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
                context.close()
        finally:
            browser.close()
    assert not errors, errors


@pytest.mark.browser
def test_ui_component_flat_surface_screenshot_regression():
    """Screenshot stable color interiors of genuine button/card/field primitives.

    We deliberately do NOT pixel-lock typography, SVG, curved edges or shadows.
    Those are browser/OS dependent and still have human-reviewed full screenshots.
    """
    from io import BytesIO
    from PIL import Image, ImageChops

    root=Path(__file__).resolve().parents[1]
    gallery=root/"tools"/"ui-gallery.html"
    reference=Image.open(root/"tests"/"baselines"/"ui-components-flat.png").convert("RGB")
    fixtures=[
        ("button-dark","button","btn btn-dark"),
        ("button-peach","button","btn btn-peach"),
        ("button-lilac","button","btn btn-lilac"),
        ("button-soft","button","btn btn-soft"),
        ("button-danger","button","btn btn-danger"),
        ("card-panel","article","panel"),
        ("card-list","article","list-card"),
        ("card-santa-even","article","santa-list-card"),
        ("card-santa-odd","article","santa-list-card"),
        ("field-input","input","input"),
        ("field-textarea","textarea","input"),
        ("field-select","select","input"),
    ]
    assert reference.size==(96,(len(fixtures)-1)*24)  # Native select is OS-rasterized
    with sync_playwright() as play:
        for engine in ("chromium","webkit"):
            browser=getattr(play,engine).launch(headless=True,
                  args=["--no-sandbox"] if engine=="chromium" else [])
            try:
                for width in (375,390,768,1024,1440):
                    context=browser.new_context(
                        viewport={"width":width,"height":860},
                        reduced_motion="reduce",device_scale_factor=1,
                        is_mobile=(engine=="webkit" and width<=390),
                        has_touch=(engine=="webkit" and width<=390),
                    )
                    page=context.new_page()
                    page.goto(gallery.as_uri(),wait_until="load")
                    page.evaluate("""fixtures => {
                        const host=document.createElement('section');
                        host.id='gallery-regression-fixtures';
                        host.setAttribute('aria-label','Visual regression fixture');
                        host.style.cssText='width:220px;display:grid;gap:16px;margin:24px 0';
                        for(const [id,tag,classes] of fixtures){
                            const el=document.createElement(tag);
                            el.className=classes;
                            el.dataset.visualFixture=id;
                            el.setAttribute('aria-label',id);
                            el.style.cssText='width:200px;height:80px;min-height:80px;margin:0;'+
                                'box-shadow:none;transform:none;transition:none';
                            if(tag==='select')el.innerHTML='<option value=""></option>';
                            host.appendChild(el);
                        }
                        document.body.append(host);
                    }""",fixtures)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"),(
                        engine,width,"visual fixture overflow"
                    )
                    actual=Image.new("RGB",reference.size)
                    computed={}
                    for i,(name,tag,classes) in enumerate(fixtures):
                        locator=page.locator(f'[data-visual-fixture="{name}"]')
                        shot=Image.open(BytesIO(locator.screenshot(animations="disabled"))).convert("RGB")
                        assert shot.width>=96 and shot.height>=24, (engine,width,name,shot.size)
                        x=(shot.width-96)//2
                        y=(shot.height-24)//2
                        if name!="field-select":
                            actual.paste(shot.crop((x,y,x+96,y+24)),(0,i*24))
                        computed[name]=locator.evaluate("""el => {
                            const style=getComputedStyle(el);
                            return {
                                background:style.backgroundColor,
                                borderRadius:style.borderRadius,
                                borderWidth:style.borderTopWidth,
                                borderColor:style.borderTopColor,
                            };
                        }""")
                    out=OUTPUT/"component-surfaces"
                    out.mkdir(parents=True,exist_ok=True)
                    actual.save(out/f"{engine}-{width}-surface-atlas.png")
                    delta=ImageChops.difference(actual,reference)
                    assert delta.getbbox() is None, (
                        "Stable button/card/field pixel baseline differs",
                        engine,width,
                        delta.getbbox(),
                        {k:v["background"] for k,v in computed.items()},
                    )
                    assert computed["button-dark"]["borderRadius"]=="100px"
                    assert computed["card-panel"]["borderRadius"]=="24px"
                    assert computed["card-list"]["borderRadius"]=="25px"
                    for variant,border in (
                        ("card-santa-even","rgb(212, 201, 231)"),
                        ("card-santa-odd","rgb(234, 215, 198)")
                    ):
                        assert computed[variant]["borderRadius"]=="26px"
                        assert computed[variant]["borderColor"]==border, (
                            engine,width,variant,computed[variant]
                        )
                    for name in ("field-input","field-textarea","field-select"):
                        assert computed[name]["borderRadius"]=="13px",(
                            engine,width,name,computed[name]
                        )
                        assert computed[name]["borderColor"]=="rgb(230, 223, 214)",(
                            engine,width,name,computed[name]
                        )
                    # Full reference fixture and focus/hover states are visual
                    # artifacts; typography and curved edges are not pixel-gated.
                    page.locator('[data-visual-fixture="button-dark"]').hover()
                    page.locator('[data-visual-fixture="field-input"]').focus()
                    page.screenshot(path=str(out/f"{engine}-{width}-components.png"),
                                    full_page=True,animations="disabled")
                    context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_pr4_p1_mobile_contrast_touch_targets_and_scroll_cue(browser_https):
    """Secondary text WCAG AA, 44px touch areas and unobtrusive overflow cues.

    Runs with disposable CI accounts over local HTTPS. Full screenshots remain
    review artifacts rather than silently accepted full-component pixel goldens.
    """
    import re
    root=Path(__file__).resolve().parents[1]
    gallery=root/"tools"/"ui-gallery.html"
    output=OUTPUT/"p1-mobile"
    output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        for engine in ("chromium","webkit"):
            browser=getattr(play,engine).launch(
                headless=True,args=["--no-sandbox"] if engine=="chromium" else [])
            try:
                for width in (375,390,768):
                    context=browser.new_context(
                        viewport={"width":width,"height":844},
                        device_scale_factor=1,reduced_motion="reduce",
                        has_touch=True,is_mobile=True,ignore_https_errors=True,
                    )
                    page=context.new_page()
                    page.goto(gallery.as_uri(),wait_until="load")
                    ratios=page.evaluate("""() => {
                        const root=getComputedStyle(document.documentElement);
                        const ink=[root.getPropertyValue('--muted').trim(),
                            getComputedStyle(document.querySelector('.note')).color,
                            getComputedStyle(document.querySelector('.section-label')).color];
                        const surfaces=['#f9f7ef','#fffdf8','#f7e9db',
                                        '#e8e0f4','#f9c6ac','#d9c9f2'];
                        const rgb=s=>s.startsWith('#')
                          ?[0,2,4].map(i=>parseInt(s.slice(1+i,3+i),16))
                          :s.match(/[\\d.]+/g).slice(0,3).map(Number);
                        const light=s=>rgb(s).reduce((a,n,i)=>{
                          n=n/255;return a+(n<=.04045?n/12.92:((n+.055)/1.055)**2.4)
                            *[.2126,.7152,.0722][i];
                        },0);
                        const contrast=(a,b)=>{
                          const x=light(a),y=light(b);
                          return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);
                        };
                        return ink.map(color=>({
                           color,ratios:surfaces.map(background=>({
                               background,value:contrast(color,background)
                           }))
                        }));
                    }""")
                    for entry in ratios:
                        for ratio in entry["ratios"]:
                            assert ratio["value"]>=4.5, (
                                "WCAG AA contrast",engine,width,entry["color"],ratio
                            )
                    for selector in (".btn-small",".btn-square",".header-bell"):
                        box=page.locator(selector).first.bounding_box()
                        assert box and box["width"]>=43.9 and box["height"]>=43.9,(
                            engine,width,selector,box
                        )
                    page.locator("#gallery-open-modal").click()
                    close=page.locator("#gallery-modal .modal-close").bounding_box()
                    assert close and close["width"]>=43.9 and close["height"]>=43.9,(
                        engine,width,close
                    )
                    page.screenshot(
                        path=str(output/f"{engine}-{width}-dialog.png"),
                        full_page=False,animations="disabled",
                    )
                    page.keyboard.press("Escape")
                    page.goto(browser_https+"/",wait_until="domcontentloaded")
                    browser_login(page)
                    expect(page.locator(".dashboard-page")).to_be_visible()
                    nav=page.locator(":is(header .nav,#mobile-nav .mobile-nav-bar):visible")
                    expect(nav).to_be_visible()
                    sizes=nav.evaluate("""el=>({width:el.clientWidth,scroll:el.scrollWidth,
                        bottom:el.getBoundingClientRect().bottom,links:[...el.querySelectorAll('a')].map(a=>{const r=a.getBoundingClientRect();return {w:r.width,h:r.height}})})""")
                    assert min(r['h'] for r in sizes['links'])>=43.9,(engine,width,sizes)
                    if width<=760:
                        assert len(sizes['links'])==5 and min(r['w'] for r in sizes['links'])>=43.9
                        assert sizes['scroll']<=sizes['width']+2 and abs(sizes['bottom']-page.viewport_size['height'])<=1
                        expect(page.locator("header .nav")).to_be_hidden()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                    page.screenshot(
                        path=str(output/f"{engine}-{width}-header.png"),
                        full_page=False,animations="disabled",
                    )
                    context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_pr4_post_release_mobile_controls_chromium_webkit(browser_https):
    """The new compact header, notifications and wishlist tabs work on mobile."""
    output=OUTPUT/"ux-follow-up"
    output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        for engine in ("chromium","webkit"):
            browser=getattr(play,engine).launch(
                headless=True,args=["--no-sandbox"] if engine=="chromium" else [])
            try:
                for width in (375,390):
                    context=browser.new_context(
                        viewport={"width":width,"height":844},device_scale_factor=1,
                        reduced_motion="reduce",ignore_https_errors=True,
                        is_mobile=engine=="webkit",has_touch=engine=="webkit")
                    page=context.new_page()
                    page.set_default_timeout(15000)
                    page.goto(browser_https+"/",wait_until="domcontentloaded")
                    browser_login(page)
                    expect(page.locator(".dashboard-page")).to_be_visible()
                    page.locator("header .header-bell").click()
                    dialog=page.get_by_role("dialog",name="Уведомления")
                    expect(dialog).to_be_visible()
                    expect(dialog.locator('[data-notification-tab]')).to_have_count(4)
                    expect(dialog.get_by_role("button",name="Прочесть все")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                    page.screenshot(path=str(output/f"{engine}-{width}-notifications.png"),
                                    animations="disabled")
                    page.keyboard.press("Escape")
                    expect(dialog).to_have_count(0)
                    page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) [data-nav="/lists"]:visible').click()
                    expect(page.get_by_role("tab",name="Вишлисты друзей")).to_be_visible()
                    page.get_by_role("tab",name="Вишлисты друзей").click()
                    expect(page.get_by_role("tab",name="Вишлисты друзей")).to_have_attribute(
                        "aria-selected","true")
                    expect(page.locator("#wishlist-view-content")).not_to_contain_text(
                        "Загружаем вишлисты друзей…",timeout=15000)
                    page.screenshot(path=str(output/f"{engine}-{width}-friend-wishlists.png"),
                                    animations="disabled")
                    page.get_by_role("tab",name="Мои вишлисты").click()
                    page.locator('main button[data-open="list"]').first.click()
                    expect(page.locator(".modal>.modal-fixed-header")).to_be_visible()
                    expect(page.locator(".modal>.modal-fixed-footer")).to_be_visible()
                    assert page.locator(".modal-fixed-footer button[type=submit]").get_attribute(
                        "form")=="modal-form"
                    page.keyboard.press("Escape")
                    page.locator("header .logo").first.click()
                    page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
                    expect(page.locator("header.site-header")).to_have_class(
                        re.compile("is-condensed"))
                    for selector in ("header .logo","header .header-bell",
                                     "header .header-avatar",'header [data-action="logout"]'):
                        expect(page.locator(selector)).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                    page.screenshot(path=str(output/f"{engine}-{width}-compact-header.png"),
                                    animations="disabled")
                    context.close()
            finally:
                browser.close()



@pytest.mark.browser
def test_shursh_ux_followup_finish_game_and_sticky_modal(browser_https):
    """Signed-in owner can finish a drawn game without losing secrets."""
    from uuid import uuid4
    with sync_playwright() as play:
        browser=play.chromium.launch(headless=True,args=['--no-sandbox'])
        try:
            context=browser.new_context(viewport={'width':390,'height':844},
                reduced_motion='reduce',ignore_https_errors=True)
            page=context.new_page()
            page.set_default_timeout(15000)
            page.goto(browser_https+'/',wait_until='domcontentloaded')
            browser_login(page)
            expect(page.locator('header .user-name')).to_have_count(0)
            expect(page.locator('header .header-avatar')).to_be_visible()
            assert page.locator('header .nav a.active').count()==1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
            event=page.evaluate("""async title => {
              const response=await fetch('/api/santas',{method:'POST',
                headers:{'Content-Type':'application/json'},
                body:JSON.stringify({title})});
              if(!response.ok)throw Error('Could not create event');
              return await response.json();
            }""",'Visual status '+uuid4().hex[:8])
            id=event['id']
            for name in ('Гость один','Гость два'):
                page.evaluate("""async ({id,name}) => {
                  const response=await fetch('/api/santas/'+id+'/participants',{method:'POST',
                    headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({name})});
                  if(!response.ok)throw Error('Could not add participant');
                }""",{'id':id,'name':name})
            page.evaluate("""async id => {
                const response=await fetch('/api/santas/'+id+'/draw',{method:'POST',
                  headers:{'Content-Type':'application/json'},body:'{}'});
                if(!response.ok)throw Error('Could not draw');
            }""",id)
            page.evaluate("id => nav('/santa/'+id,{force:true})",id)
            expect(page.locator('[data-action="finish-santa"]')).to_be_hidden()
            expect(page.locator('.santa-game-status')).to_contain_text('Игра началась')
            page.locator('.santa-game-menu summary').click()
            expect(page.locator('[data-action="finish-santa"]')).to_be_visible()
            page.locator('[data-action="finish-santa"]').click()
            dialog=page.get_by_role('dialog',name='Завершить Тайного Санту?')
            expect(dialog).to_be_visible()
            assert page.locator('.modal-backdrop').evaluate(
                "(el) => +getComputedStyle(el).zIndex"
            )>page.locator('header.site-header').evaluate(
                "(el) => +getComputedStyle(el).zIndex")
            import struct,zlib
            def chunk(tag,payload):
                return struct.pack('>I',len(payload))+tag+payload+struct.pack('>I',zlib.crc32(tag+payload)&0xffffffff)
            photo=(b'\x89PNG\r\n\x1a\n'+
                   chunk(b'IHDR',struct.pack('>IIBBBBB',32,32,8,2,0,0,0))+
                   chunk(b'IDAT',zlib.compress(b''.join(b'\x00'+bytes([250,220,200])*32 for _ in range(32))))+
                   chunk(b'IEND',b''))
            page.locator('#finish-santa-photo').set_input_files({
                'name':'group-snapshot.png','mimeType':'image/png','buffer':photo})
            page.locator('.modal-fixed-footer [type="submit"]').click()
            expect(page.locator('.santa-game-status')).to_contain_text('Игра завершена')
            expect(page.locator('[data-action="finish-santa"]')).to_have_count(0)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
            assert page.evaluate("""async id => {
                const response=await fetch('/api/santas/'+id);
                return response.ok&&(await response.json()).event.status==='finished';
            }""",id)
            expect(page.locator('.santa-memory-panel')).to_be_visible()
            expect(page.locator('#santa-memory-input')).to_have_count(1)
            expect(page.locator('.santa-memory-photo')).to_be_visible()
            assert page.locator('.santa-memory-panel').evaluate("el=>el.previousElementSibling.querySelector('h2')?.textContent==='О событии'")
            assert page.locator('.santa-memory-photo').get_attribute('src').startswith('data:image/webp;base64,')
            for width in (390,1280):
                page.set_viewport_size({'width':width,'height':844})
                page.locator('.santa-memory-photo').evaluate("(img)=>img.decode()")
                geometry=page.locator('.santa-memory-photo').evaluate("""img=>{
                    const r=img.getBoundingClientRect(),parent=img.parentElement.getBoundingClientRect();
                    return {w:r.width,h:r.height,parent:parent.width,ratio:img.naturalWidth/img.naturalHeight,maxHeight:getComputedStyle(img).maxHeight};
                }""")
                assert abs(geometry['w']-geometry['parent'])<2,geometry
                assert abs(geometry['w']/geometry['h']-geometry['ratio'])<.02,geometry
                assert geometry['maxHeight']=='none',geometry
            page.set_viewport_size({'width':390,'height':844})
            page.locator('#santa-memory-input').set_input_files({
                'name':'all-together.png','mimeType':'image/png','buffer':photo})
            expect(page.locator('.santa-memory-photo')).to_be_visible(timeout=15000)
            assert page.locator('.santa-memory-photo').get_attribute('src').startswith('data:image/webp;base64,')
            assert page.evaluate("""async id => {
                const response=await fetch('/api/santas/'+id+'/memory');
                return response.ok&&!!(await response.json()).memory?.image_data;
            }""",id)
            # The switcher is client-only: moving an event into completed
            # does not trigger a new API request for every filter click.
            page.evaluate("nav('/santas',{force:true})")
            expect(page.locator('.santa-state-tabs [data-santa-state]')).to_have_count(2)
            page.locator('[data-santa-state="finished"]').click()
            expect(page.locator('[data-santa-card-state="finished"]:not([hidden]) a[href="/santa/'+str(id)+'"]')).to_have_count(1)
            expect(page.locator('[data-santa-card-state="current"]:not([hidden])')).to_have_count(0)
            page.locator('[data-santa-state="current"]').click()
            expect(page.locator('[data-santa-card-state="finished"][hidden] a[href="/santa/'+str(id)+'"]')).to_have_count(1)
            # Header collapse must not alter document flow or scroll position.
            page.evaluate("""() => {
                // Disable only the test's smooth scrolling, not the product.
                document.documentElement.style.scrollBehavior='auto';
                document.body.style.minHeight='3000px';
                window.scrollTo({top:300,behavior:'instant'});
            }""")
            expect(page.locator('.site-header')).to_have_class(re.compile(r'is-condensed'))
            stable=page.evaluate("({scrollY,padding:getComputedStyle(document.querySelector('#app')).paddingTop,top:document.querySelector('.site-header').getBoundingClientRect().top})")
            page.wait_for_timeout(160)
            again=page.evaluate("({scrollY,padding:getComputedStyle(document.querySelector('#app')).paddingTop,top:document.querySelector('.site-header').getBoundingClientRect().top})")
            assert abs(stable['scrollY']-again['scrollY'])<2,(stable,again)
            assert stable['padding']==again['padding'] and abs(again['top'])<2
            page.set_viewport_size({'width':1280,'height':900})
            page.evaluate("window.scrollTo(0,0)")
            page.locator('header .header-bell').click()
            expect(page.get_by_role('dialog',name='Уведомления')).to_be_visible()
            bell=page.locator('header .header-bell').bounding_box()
            pop=page.locator('.notification-popover .modal').bounding_box()
            assert bell and pop and pop['y']>=bell['y']+bell['height']-2,(bell,pop)
            assert pop['x']>=0 and pop['x']+pop['width']<=1280,(bell,pop)
            assert abs((pop['x']+pop['width'])-(bell['x']+bell['width']))<=16,(bell,pop)
        finally:
            browser.close()



@pytest.mark.browser
def test_cookie_notice_responsive_alignment_chromium_and_webkit(browser_https):
    """Real app/CSS, no hosted credentials: visual alignment at breakpoint edges."""
    from playwright.sync_api import sync_playwright, expect

    widths=(320,360,375,390,400,401,430,600,767,768,1024,1440)
    output=OUTPUT/"cookie-responsive"
    output.mkdir(parents=True,exist_ok=True)
    observations=[]
    with sync_playwright() as play:
        for engine in ("chromium","webkit"):
            browser=getattr(play,engine).launch(headless=True)
            try:
                for width in widths:
                    context=browser.new_context(
                        viewport={"width":width,"height":780},
                        device_scale_factor=1,
                        reduced_motion="reduce",
                        ignore_https_errors=True,
                    )
                    page=context.new_page()
                    try:
                        page.goto(browser_https+"/",wait_until="domcontentloaded")
                        notice=page.locator(".cookie-notice")
                        expect(notice).to_be_visible(timeout=12000)
                        expect(notice.locator(".cookie-message > span")).to_have_count(2)
                        expect(notice.locator("button")).to_have_text("Понятно")
                        metrics=notice.evaluate("""(el) => {
                            const r=el.getBoundingClientRect(), s=getComputedStyle(el);
                            const msg=el.querySelector('.cookie-message');
                            const m=msg.getBoundingClientRect();
                            const btn=el.querySelector('button');
                            const b=btn.getBoundingClientRect();
                            const lines=[...msg.children].map(x=>{
                                const rect=x.getBoundingClientRect(), css=getComputedStyle(x);
                                return {width:rect.width,height:rect.height,left:rect.left,
                                  centerX:rect.x+rect.width/2,overflow:x.scrollWidth>x.clientWidth+1,
                                  lineHeight:parseFloat(css.lineHeight)};
                            });
                            return {
                              width:r.width,left:r.left,right:r.right,centerX:r.x+r.width/2,
                              viewportWidth:innerWidth,docWidth:document.documentElement.scrollWidth,
                              flexDirection:s.flexDirection,
                              gap:parseFloat(s.gap)||0,
                              contentWidth:r.width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)-
                                parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth),
                              textWidth:m.width,textLeft:m.left,textCenterX:m.x+m.width/2,
                              textAlign:getComputedStyle(msg).textAlign,
                              justifyItems:getComputedStyle(msg).justifyItems,
                              textCenterY:m.y+m.height/2,
                              buttonWidth:b.width,buttonHeight:b.height,
                              buttonCenterX:b.x+b.width/2,buttonCenterY:b.y+b.height/2,
                              buttonLeft:b.left,buttonRight:b.right,
                              lines
                            };
                        }""")
                        assert abs(metrics["centerX"]-width/2)<=1,(engine,width,metrics)
                        assert metrics["left"]>=-1 and metrics["right"]<=width+1,(engine,width,metrics)
                        assert metrics["docWidth"]<=width+2,("horizontal overflow",engine,width,metrics)
                        assert metrics["buttonHeight"]>=44,("touch target",engine,width,metrics)
                        assert all(not line["overflow"] for line in metrics["lines"]),(engine,width,metrics)
                        assert all(line["height"]>=line["lineHeight"]-2 for line in metrics["lines"]),(engine,width,metrics)
                        assert metrics["textAlign"]=="left" and metrics["justifyItems"]=="start",(engine,width,metrics)
                        assert all(abs(line["left"]-metrics["textLeft"])<=1
                                   for line in metrics["lines"]),(engine,width,metrics)
                        assert metrics["flexDirection"]=="row",(engine,width,metrics)
                        assert notice.evaluate("""el=>{
                            const r=el.getBoundingClientRect(), main=document.querySelector('main');
                            const before=[main.getBoundingClientRect().top,main.offsetHeight,document.documentElement.scrollHeight];
                            const bottom=innerHeight-r.bottom-(document.querySelector('#mobile-nav .mobile-nav-bar')?.getClientRects().length?innerHeight-document.querySelector('#mobile-nav .mobile-nav-bar').getBoundingClientRect().top:0);
                            el.style.visibility='hidden';
                            const after=[main.getBoundingClientRect().top,main.offsetHeight,document.documentElement.scrollHeight];
                            el.style.removeProperty('visibility');
                            return getComputedStyle(el).position==='fixed' && bottom>=0 && bottom<=24 &&
                                JSON.stringify(before)===JSON.stringify(after);
                        }"""),(engine,width,"cookie must be fixed without layout shift")

                        assert abs(metrics["textCenterY"]-metrics["buttonCenterY"])<=1,(engine,width,metrics)
                        assert metrics["buttonLeft"]>=metrics["textLeft"]+metrics["textWidth"]-1,(engine,width,metrics)
                        expected=metrics["textWidth"]+metrics["buttonWidth"]+metrics["gap"]
                        assert abs(metrics["contentWidth"]-expected)<=2,(engine,width,metrics)
                        notice.screenshot(path=str(output/f"{engine}-{width}-banner.png"),
                                          animations="disabled")
                        if width in (320,390,401,430,768):
                            page.screenshot(path=str(output/f"{engine}-{width}-viewport.png"),
                                            animations="disabled")
                        observations.append({"engine":engine,"width":width,
                                             "noticeWidth":round(metrics["width"],1),
                                             "buttonHeight":round(metrics["buttonHeight"],1),
                                             "direction":metrics["flexDirection"],
                                             "offsetFromCenter":round(metrics["centerX"]-width/2,1)})
                    finally:
                        context.close()
            finally:
                browser.close()
    (output/"metrics.json").write_text(
        json.dumps(observations,ensure_ascii=False,indent=2),encoding="utf-8"
    )


@pytest.mark.browser
def test_guest_bootstrap_resilience_on_mobile_chromium_and_webkit(browser_https):
    """No empty guest list; a blocked optional script or API must not leave only the logo."""
    with sync_playwright() as play:
        for browser_type in (play.chromium, play.webkit):
            browser = browser_type.launch(headless=True)
            try:
                context = browser.new_context(
                    viewport={'width':390,'height':844}, is_mobile=True,
                    ignore_https_errors=True)
                page=context.new_page()
                try:
                    page.route('**/santa-ui.js*',lambda route:route.abort())
                    page.route('**/social-ui.js*',lambda route:route.abort())
                    page.goto(browser_https+'/',wait_until='domcontentloaded')
                    expect(page.locator('.hero-copy h1')).to_contain_text(
                        'Подарки, о которых',timeout=10000)
                    assert page.locator('.loading-screen').count()==0
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
                finally:
                    context.close()

                context=browser.new_context(viewport={'width':390,'height':844},
                                            is_mobile=True,ignore_https_errors=True)
                page=context.new_page()
                try:
                    page.route('**/api/dashboard',lambda route:route.abort())
                    page.goto(browser_https+'/',wait_until='domcontentloaded')
                    expect(page.locator('.error-page h1')).to_have_text(
                        'Не получилось загрузить Шурш',timeout=10000)
                    expect(page.locator('.error-page [data-nav="/"]')).to_be_visible()
                    expect(page.get_by_role('button',name='Попробовать снова')).to_be_visible()
                    expect(page.get_by_role('button',name='Сообщить об ошибке')).to_be_visible()
                finally:
                    context.close()

                context=browser.new_context(viewport={'width':390,'height':844},
                                            is_mobile=True,ignore_https_errors=True)
                page=context.new_page()
                try:
                    page.goto(browser_https+'/lists',wait_until='domcontentloaded')
                    expect(page.locator('.hero-copy h1')).to_contain_text(
                        'Подарки, о которых',timeout=10000)
                    assert page.url.rstrip('/')==browser_https
                    assert page.locator('.cookie-notice button').count()==1
                    assert page.locator('.loading-help').count()==0
                finally:
                    context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_mobile_webkit_signup_inline_validation(browser_https):
    """WebKit/iPhone: invalid signup stays local, corrected form can register."""
    with sync_playwright() as play:
        browser=play.webkit.launch(headless=True)
        try:
            context=browser.new_context(
                viewport={"width":390,"height":844},
                is_mobile=True,ignore_https_errors=True,service_workers='block'
            )
            # Network interception fixtures do not use the service worker.
            # The separate PWA test exercises real controlled navigation.
            context.add_init_script("if ('serviceWorker' in navigator) Object.defineProperty(navigator.serviceWorker,'register',{value:()=>Promise.reject(new Error('Network interception fixture'))})")
            page=context.new_page()
            requests=[]
            page.on('request',lambda req: requests.append('signup')
                    if req.url.endswith('/api/register') and req.method=='POST' else None)
            page.goto(browser_https+'/',wait_until='domcontentloaded')
            page.locator('header [data-open="login"]').click()
            page.locator('#fld-password').fill('valid-password')
            assert page.evaluate('strengthWorker===null'), 'Ordinary login must not load estimator'
            page.locator('.modal-foot [data-open="register"]').click()
            expect(page.locator('#fld-confirm_password')).to_be_visible()
            assert page.evaluate('strengthWorker===null'), 'Opening registration must not load estimator before input'
            email=page.locator('#fld-email')
            email.fill('h@h.ю')
            expect(email).to_have_value('h@h.ю')
            expect(email).to_be_focused()
            expect(email).to_have_attribute('aria-invalid','true')
            expect(page.locator('#auth-error-email')).to_have_text('Используй латинские буквы после @')
            overlay=page.locator('.auth-character-input-row .auth-character-overlay')
            expect(overlay).to_be_visible()
            assert overlay.evaluate("(c)=>Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data).some((v,i)=>i%4===3&&v>0)")
            email.fill('user@example.test')
            expect(page.locator('#auth-error-email')).to_be_hidden()
            expect(overlay).to_be_hidden()
            email.fill('')
            page.locator('.modal-fixed-footer [type=submit]').click()
            expect(page.locator('#auth-error-email')).to_have_text('Укажи почту')
            expect(page.locator('#auth-error-confirm_password')).to_have_text('Повтори пароль')
            assert requests==[]
            page.locator('#fld-name').fill('Аня')
            page.locator('#fld-email').fill('owner@example.test')
            page.locator('[data-password-generate]').click()
            password=page.locator('#fld-password').input_value()
            assert password and page.locator('#fld-confirm_password').input_value()==password
            expect(page.locator('[data-password-strength-label]')).to_have_text('Надёжный')
            assert page.evaluate('strengthWorker instanceof Worker')
            label=page.locator('[data-password-strength-label]')
            bars=page.locator('.password-strength-bars')
            # Measure both boxes in the same animation frame. The auth modal
            # can still be moving when the password estimator publishes its score.
            page.wait_for_function("""() => {
                const a=document.querySelector('[data-password-strength-label]').getBoundingClientRect();
                const b=document.querySelector('.password-strength-bars').getBoundingClientRect();
                return a.x<b.x && Math.abs(a.y+a.height/2-b.y-b.height/2)<2;
            }""")
            # The maintained estimator, not fixed length bands, owns the score.
            password_input=page.locator('#fld-password')
            toggle=page.locator('.password-field:has(#fld-password) [data-password-visibility]')
            overlay=page.locator('.password-field:has(#fld-password) .auth-character-overlay')
            password_input.fill('abЁcd123')
            expect(page.locator('#auth-error-password')).to_have_text('Убери русские буквы из пароля')
            expect(overlay).to_be_visible()
            toggle.click()
            expect(overlay).to_be_hidden()
            assert overlay.evaluate('(c)=>c.width===0 && c.height===0')
            toggle.click()
            expect(overlay).to_be_visible()
            password_input.fill('abcd1234')
            expect(overlay).to_be_hidden()
            page.locator('#fld-password').fill('Password1')
            expect(label).to_have_text('Слабый')
            page.locator('#fld-password').fill('Vq!7tZ#9mK2pF@8rYw4N')
            expect(label).to_have_text('Надёжный')
            # Rapid changes must not allow an obsolete strong result to win.
            page.locator('#fld-password').fill('Vq!7tZ#9mK2pF@8rYw4N')
            page.locator('#fld-password').fill('Password1')
            expect(label).to_have_text('Слабый')
            expect(page.locator('[data-password-strength]')).to_have_attribute('data-target-level','1')
            page.locator('#fld-password').fill('qvR!NtMkY@pLW')
            expect(label).to_have_text(__import__('re').compile('^(Хороший|Надёжный)$'))
            expect(page.locator('#auth-error-password')).to_be_hidden()
            page.locator('#fld-email').fill('почта@78.yy')
            expect(page.locator('#auth-error-email')).to_have_text('Перед @ используй латинские буквы, цифры и допустимые знаки')
            page.locator('#fld-email').fill('user,name@example.test')
            expect(page.locator('#auth-error-email')).to_contain_text('Убери запятую из адреса')
            page.locator('#fld-email').fill('not-email')
            expect(page.locator('#auth-error-email')).to_have_text('Добавь знак @')
            page.locator('#fld-email').fill('owner@example.test')
            # Check the actual interpolated fills, not integer DOM updates.
            meter=page.locator('[data-password-strength]')
            page.locator('#fld-password').fill('')
            expect(meter).to_be_hidden(timeout=3000)
            page.locator('[data-password-generate]').click()
            expect(label).to_have_text('Надёжный')
            expect(meter).to_have_attribute('data-level','4',timeout=3000)
            page.locator('#fld-password').fill('Password1')
            expect(label).to_have_text('Слабый')
            expect(meter).to_have_attribute('data-level','1',timeout=3000)
            page.locator('[data-password-generate]').click()
            expect(label).to_have_text('Надёжный')
            page.locator('.password-field:has(#fld-confirm_password) [data-password-visibility]').click()
            expect(page.locator('#fld-confirm_password')).to_have_attribute('type','text')
            page.locator('.password-field:has(#fld-confirm_password) [data-password-visibility]').click()
            expect(page.locator('#fld-confirm_password')).to_have_attribute('type','password')
            page.locator('.modal-fixed-footer [type=submit]').click()
            expect(page.get_by_role('dialog')).to_contain_text('Проверь почту',timeout=10000)
            assert requests==['signup']
            dialog=page.get_by_role('dialog')
            expect(dialog).to_contain_text('Если аккаунт уже есть')
            expect(dialog).not_to_contain_text('Письмо с подтверждением отправлено!')
            dialog.locator('[data-open="login"]').click()
            expect(page.locator('#fld-email')).to_have_value('owner@example.test')
            page.locator('#fld-password').fill('valid-password')
            page.route('**/api/login', lambda route: route.fulfill(
                status=429, json={'error':'Rate limit'}))
            page.locator('.modal-fixed-footer [type=submit]').click()
            expect(dialog.locator('.auth-form-warning')).to_have_text('Слишком много попыток. Попробуй позже')
            expect(dialog).to_be_visible()
            assert page.locator('.toast').count()==0
            page.unroute('**/api/login')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
        finally:
            browser.close()

@pytest.mark.browser
def test_auth_character_highlight_responsive(browser_https):
    """Synthetic inputs only; check overlay pixels, scrolling and privacy in both engines."""
    output=OUTPUT/"auth-character-highlights"
    output.mkdir(parents=True,exist_ok=True)
    pixel_test="""i=>{
      const c=i.parentElement.querySelector('canvas');
      if(!c||c.hidden||!c.width)return false;
      const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
      for(let k=3;k<d.length;k+=4)if(d[k])return true;
      return false;
    }"""
    with sync_playwright() as play:
        for engine in (play.chromium,play.webkit):
            browser=engine.launch(headless=True)
            try:
                for width in (375,390,1440):
                    context=browser.new_context(viewport={"width":width,"height":844},
                        device_scale_factor=2 if width<500 else 1,
                        is_mobile=width<500,has_touch=width<500,ignore_https_errors=True)
                    try:
                        page=context.new_page()
                        posts=[]
                        page.on('request',lambda req: posts.append(req.method)
                                if req.method=='POST' and '/api/' in req.url else None)
                        page.goto(browser_https+'/',wait_until='domcontentloaded')
                        page.locator('header [data-open="login"]').click()
                        page.locator('.modal-foot [data-open="register"]').click()
                        email=page.locator('#fld-email')
                        password=page.locator('#fld-password')
                        toggle=page.locator('.password-field:has(#fld-password) [data-password-visibility]')
                        # Incomplete syntax must not be painted as an invalid character.
                        for address,message,marked in (
                            ('почта','Перед @ используй латинские буквы, цифры и допустимые знаки','почта'),
                            ('почта@','Перед @ используй латинские буквы, цифры и допустимые знаки','почта'),
                            ('a..b','Исправь точки в части почты перед @','.'),
                            ('a.@','Исправь точки в части почты перед @','.'),
                            ('12@mail.','Допиши окончание домена, например ru или com',''),
                            ('12@#mail','Убери символ # из домена','#'),
                            ('#username@gmail.com','Убери символ # из имени почты Gmail','#'),
                            ('a@mail..','Убери лишние точки в домене','.')):
                            email.fill(address)
                            expect(page.locator('#auth-error-email')).to_have_text(message)
                            expect(email).to_have_attribute('aria-invalid','true')
                            assert email.evaluate("""(input,message)=>{
                              const ranges=authInvalidCharRanges(input,true,message);
                              return [...new Set(ranges.flatMap(([a,b])=>[...input.value.slice(a,b)]))].join('');
                            }""",message)==marked
                            assert email.evaluate(pixel_test)==bool(marked)
                        for valid in ('name+tag@gmail.com','first.last+tag@gmail.com','#user@example.com','12@mail.ru'):
                            email.fill(valid)
                            expect(page.locator('#auth-error-email')).to_be_hidden()
                            assert not email.evaluate(pixel_test)
                        for value in ('почта','user@example.123','user@example,com','h@h.ю'):
                            email.fill(value)
                            expect(email).to_have_attribute('aria-invalid','true')
                            assert email.evaluate(pixel_test)
                        # insert_text follows the non-keyboard input path used by paste/IME.
                        email.fill('')
                        email.focus()
                        page.keyboard.insert_text('x'*55+'я@example.com')
                        expect(email).to_have_value('x'*55+'я@example.com')
                        expect(email).to_have_attribute('aria-invalid','true')
                        if width<500:
                            email.evaluate("i=>{i.setSelectionRange(i.value.length,i.value.length);i.scrollLeft=i.scrollWidth;i.dispatchEvent(new Event('scroll'));}")
                            page.wait_for_function("i=>i.scrollLeft>0",arg=email.element_handle())
                            page.wait_for_function(pixel_test,arg=email.element_handle())
                            email.evaluate("i=>{i.setSelectionRange(0,0);i.scrollLeft=0;i.dispatchEvent(new Event('scroll'));}")
                            page.wait_for_function("i=>i.scrollLeft===0",arg=email.element_handle())
                            page.wait_for_function("i=>!("+pixel_test+")(i)",arg=email.element_handle())
                        email.fill('user@example,com')
                        expect(email).to_have_attribute('aria-describedby','auth-error-email')
                        email.locator('..').screenshot(path=str(output/f'{engine.name}-{width}-email.png'))
                        hint=page.locator('#password-hint')
                        field=password.locator('../..')
                        assert hint.evaluate("h=>h.hidden")
                        for count,word in ((7,'символов'),(6,'символов'),(5,'символов'),(4,'символа'),(3,'символа'),(2,'символа'),(1,'символ')):
                            password.fill('a'*(8-count))
                            expect(page.locator('#auth-error-password')).to_have_text(f'Добавь ещё {count} {word}')
                            expect(hint).to_have_text('Подходящие варианты от 8 символов, например:')
                            expect(page.locator('[data-password-suggestions] button:visible').first).to_be_visible()
                            expect(page.locator('[data-password-strength-label]')).to_have_text('Не подходит')
                        # Reproduce a six-character mixed password (synthetic fixture).
                        password.fill('7u#nQZ')
                        expect(page.locator('#auth-error-password')).to_have_text('Добавь ещё 2 символа')
                        expect(hint).to_have_text('Подходящие варианты от 8 символов, например:')
                        short_panel=page.locator('[data-password-suggestions]')
                        toggle.click()
                        short_option=short_panel.locator('button:visible').first
                        candidate=short_option.inner_text()
                        assert len(candidate)>=8 and candidate!='7u#nQZ'
                        assert short_panel.evaluate('p=>p.scrollWidth<=p.clientWidth+1')
                        field.screenshot(path=str(output/f'{engine.name}-{width}-length.png'))
                        short_option.click()
                        expect(password).to_have_value(candidate)
                        expect(page.locator('#fld-confirm_password')).to_have_value(candidate)
                        expect(page.locator('#auth-error-password')).to_be_hidden()
                        expect(short_panel).to_be_hidden()
                        toggle.click()
                        password.fill('')
                        expect(short_panel).to_be_hidden()
                        expect(hint).to_be_hidden()
                        for value,message in (
                            ('qvR!NtMkY@pLW','Добавь хотя бы 1 цифру, чтобы усилить пароль'),
                            ('qvr!ntmk9@plw','Добавь хотя бы 1 заглавную латинскую букву, чтобы усилить пароль'),
                            ('QVR!NTMK9@PLW','Добавь хотя бы 1 строчную латинскую букву, чтобы усилить пароль'),
                            ('qvR7NtMkY9pLW','Добавь хотя бы 1 спецсимвол, чтобы усилить пароль')):
                            password.fill(value)
                            expect(hint).to_contain_text(message)
                            expect(hint).to_be_visible()
                            expect(hint).to_contain_text(', например:')
                            expect(page.locator('[data-password-suggestions] button:visible').first).to_be_visible()
                            expect(page.locator('#auth-error-password')).to_be_hidden()
                            assert hint.evaluate("h=>h.scrollWidth<=h.clientWidth+1")
                        password.fill('abcdefgh1')
                        expect(hint).to_contain_text('Добавь хотя бы 1 заглавную латинскую букву и 1 спецсимвол, чтобы усилить пароль')
                        expect(hint).to_be_visible()
                        expect(page.locator('[data-password-strength-label]')).to_have_text('Слабый')
                        field.screenshot(path=str(output/f'{engine.name}-{width}-advice.png'))
                        password.fill('12345678!aB')
                        expect(page.locator('[data-password-strength-label]')).to_have_text('Слабый')
                        expect(hint).to_contain_text('последовательности')
                        panel=page.locator('[data-password-suggestions]')
                        options=panel.locator('button:visible')
                        expect(panel).to_be_visible()
                        expect(hint).to_contain_text(', например:')
                        expect(panel).to_have_attribute('aria-label','Более надёжные варианты пароля')
                        assert panel.evaluate("p=>getComputedStyle(p).display==='flex' && getComputedStyle(p).flexWrap==='nowrap'")
                        assert options.count()>=1
                        assert panel.evaluate("p=>{const r=p.getBoundingClientRect(),buttons=[...p.querySelectorAll('button:not([hidden])')];return buttons.every(b=>{const x=b.getBoundingClientRect();return Math.abs(x.top-buttons[0].getBoundingClientRect().top)<1&&x.height>=30&&x.height<=34&&x.right<=r.right+.5;});}")
                        expect(options.first).to_contain_text('Вариант')
                        page.evaluate("window.suggestionNodes=[...document.querySelectorAll('[data-password-suggestions] button')]")
                        toggle.click()
                        expect(password).to_have_attribute('type','text')
                        assert page.evaluate("window.suggestionNodes.every((n,i)=>n===document.querySelectorAll('[data-password-suggestions] button')[i])")
                        candidate=options.first.inner_text()
                        candidate_index=options.first.get_attribute('data-password-suggestion')
                        assert 12<=len(candidate)<=32 and '12345678' not in candidate
                        assert re.search('[a-z]',candidate) and re.search('[A-Z]',candidate) and re.search('[0-9]',candidate) and re.search('[!@#$%&*]',candidate)
                        assert panel.evaluate("p=>p.scrollWidth<=p.clientWidth+1")
                        # Compare the actual visible count against the optimal packing
                        # of measured widths, not merely absence of overflow.
                        assert panel.evaluate("""p=>{
                          const buttons=[...p.querySelectorAll('button')],count=buttons.filter(b=>!b.hidden).length;
                          const hidden=buttons.map(b=>b.hidden);
                          buttons.forEach(b=>b.hidden=false);
                          const sizes=buttons.map(b=>b.getBoundingClientRect().width).sort((a,b)=>a-b);
                          buttons.forEach((b,i)=>b.hidden=hidden[i]);
                          const gap=parseFloat(getComputedStyle(p).columnGap)||0;
                          let sum=0,n=0;
                          for(const width of sizes){const next=width+(n?gap:0);if(sum+next<=p.clientWidth+.1){sum+=next;n++;}else break;}
                          return n===count;
                        }""")
                        field.screenshot(path=str(output/f'{engine.name}-{width}-suggestions.png'))
                        toggle.click()
                        expect(options.first).to_contain_text('Вариант')
                        assert candidate not in panel.inner_text()
                        assert page.evaluate("window.suggestionNodes.every((n,i)=>n===document.querySelectorAll('[data-password-suggestions] button')[i])")
                        option=panel.locator('button[data-password-suggestion="'+candidate_index+'"]')
                        # Masked labels may pack differently; reveal if the selected
                        # option is not currently in the masked row.
                        if not option.is_visible():
                            toggle.click()
                            option.click()
                            toggle.click()
                        else:
                            option.click()
                        expect(password).to_have_value(candidate)
                        expect(password).to_have_attribute('type','password')
                        expect(page.locator('#fld-confirm_password')).to_have_value(candidate)
                        expect(panel).to_be_hidden()
                        password.fill('Vq!7tZ#9mK2pF@8rYw4N')
                        expect(page.locator('[data-password-strength-label]')).to_have_text('Надёжный')
                        expect(hint).to_be_hidden()
                        field.screenshot(path=str(output/f'{engine.name}-{width}-strong.png'))
                        password.fill('abЁcd123')
                        expect(hint).to_have_text('Варианты без русских букв, например:')
                        expect(page.locator('[data-password-suggestions] button:visible').first).to_be_visible()
                        expect(password).to_have_attribute('type','password')
                        expect(password).to_have_attribute('aria-invalid','true')
                        assert not password.evaluate(pixel_test)
                        toggle.click()
                        expect(password).to_have_attribute('type','text')
                        assert password.evaluate(pixel_test)
                        password.locator('..').screenshot(path=str(output/f'{engine.name}-{width}-password.png'))
                        toggle.click()
                        expect(password).to_have_attribute('type','password')
                        assert not password.evaluate(pixel_test)
                        canvas=password.locator('..').locator('canvas')
                        expect(canvas).to_be_hidden()
                        assert canvas.evaluate('c=>c.width===0&&c.height===0')
                        toggle.click()
                        password.fill('abcd1234')
                        expect(page.locator('#auth-error-password')).to_be_hidden()
                        assert not password.evaluate(pixel_test)
                        page.locator('[data-password-generate]').click()
                        expect(hint).to_contain_text('Пароль создан и повторён')
                        page.locator('#fld-confirm_password').fill('different-synthetic-value')
                        expect(hint).to_be_hidden()
                        email.fill('user@example.com')
                        expect(page.locator('#auth-error-email')).to_be_hidden()
                        assert not email.evaluate(pixel_test)
                        assert not posts
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_password_meter_continuous_motion(browser_https):
    """Sample real CSS transition transforms and a live transition in both engines."""
    with sync_playwright() as play:
        for engine in (play.chromium,play.webkit):
            browser=engine.launch(headless=True)
            try:
                for width in (375,1440):
                    context=browser.new_context(viewport={"width":width,"height":844},
                        reduced_motion="no-preference",ignore_https_errors=True)
                    try:
                        page=context.new_page()
                        page.goto(browser_https+'/',wait_until='domcontentloaded')
                        page.locator('header [data-open="login"]').click()
                        page.locator('.modal-foot [data-open="register"]').click()
                        samples=page.evaluate("""async () => {
                          const input=document.querySelector('#fld-password');
                          const meter=document.querySelector('[data-password-strength]');
                          const bars=[...meter.querySelectorAll('i')];
                          const values=()=>bars.map(b=>new DOMMatrixReadOnly(getComputedStyle(b,'::after').transform).a);
                          const durationMs=parseFloat(getComputedStyle(meter).transitionDuration)*1000;
                          const frame=()=>new Promise(requestAnimationFrame);
                          // Sample the browser's real CSS transition timeline.
                          // A busy CI runner can miss every intermediate rAF
                          // during the 420 ms transition despite correct CSS.
                          const startTransition=(target,status='')=>{
                            renderPasswordStrength(input,target,status);
                            void getComputedStyle(meter).getPropertyValue('--shursh-strength-progress');
                            const animation=meter.getAnimations().find(a=>a.transitionProperty==='--shursh-strength-progress');
                            if(!animation)throw Error('Missing CSS transition to '+target);
                            animation.pause();animation.currentTime=0;
                            return animation;
                          };
                          const sample=(animation)=>{
                            const duration=animation.effect.getComputedTiming().activeDuration;
                            const result=[];
                            for(let i=0;i<=24;i++){
                              animation.currentTime=duration*i/24;
                              result.push(values());
                            }
                            animation.finish();
                            return result;
                          };
                          const up=sample(startTransition(4));
                          const down=sample(startTransition(1));
                          // Reverse a real transition from its intermediate
                          // value, preserving continuity at the retarget.
                          const rise=startTransition(4);rise.currentTime=120;
                          const before=values();
                          renderPasswordStrength(input,0,'Не подходит');
                          const immediate=values();
                          const reverse=meter.getAnimations().find(a=>a.transitionProperty==='--shursh-strength-progress');
                          if(!reverse)throw Error('Missing reversed CSS transition');
                          reverse.pause();reverse.currentTime=0;
                          const reversed=sample(reverse);
                          // Also require a genuine, unpaused transition to
                          // finish in real time (not only seekable keyframes).
                          renderPasswordStrength(input,4);
                          void getComputedStyle(meter).getPropertyValue('--shursh-strength-progress');
                          const live=meter.getAnimations().find(a=>a.transitionProperty==='--shursh-strength-progress');
                          if(!live)throw Error('Missing live transition');
                          await live.finished;await frame();
                          const liveEnd=values();
                          return {up,down,before,immediate,reversed,durationMs,liveEnd};
                        }""")
                        assert abs(samples['durationMs']-420)<1
                        def total(frame): return sum(frame)
                        for key,direction,target in (('up',1,4),('down',-1,1),('reversed',-1,0)):
                            frames=samples[key]
                            assert len(frames)==25,(engine.name,width,key,len(frames))
                            assert abs(total(frames[-1])-target)<.03
                            for frame in frames:
                                assert all(-.01<=v<=1.01 for v in frame)
                                assert sum(.02<v<.98 for v in frame)<=1
                                assert all(a+.02>=b for a,b in zip(frame,frame[1:]))
                            sums=[total(f) for f in frames]
                            assert all(direction*(b-a)>=-.03 for a,b in zip(sums,sums[1:]))
                            assert any(.02<v<.98 for f in frames for v in f),(engine.name,width,key,frames)
                        assert abs(total(samples['before'])-total(samples['immediate']))<.25
                        assert all(abs(v-1)<.01 for v in samples['liveEnd'])
                        page.emulate_media(reduced_motion='reduce')
                        page.wait_for_function("()=>matchMedia('(prefers-reduced-motion: reduce)').matches")
                        assert page.evaluate("""async () => {
                          const i=document.querySelector('#fld-password');
                          renderPasswordStrength(i,4);
                          await new Promise(requestAnimationFrame);
                          return [...document.querySelectorAll('.password-strength-bars i')].every(b=>new DOMMatrixReadOnly(getComputedStyle(b,'::after').transform).a===1);
                        }""")
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_auth_modal_shared_shell(browser_https):
    """The backdrop and dialog survive mode changes; only one height animation."""
    with sync_playwright() as play:
        for engine in (play.chromium,play.webkit):
            browser=engine.launch(headless=True)
            try:
                for width in (375,390,1440):
                    context=browser.new_context(viewport={'width':width,'height':844},ignore_https_errors=True)
                    try:
                        page=context.new_page()
                        page.goto(browser_https+'/',wait_until='domcontentloaded')
                        page.locator('header [data-open="login"]').click()
                        page.locator('#fld-email').fill('owner@example.test')
                        page.locator('#fld-password').fill('synthetic-secret')
                        page.evaluate("""()=>{window.authShell=document.querySelector('.modal');window.authBackdrop=document.querySelector('[data-backdrop]');
                          window.authFixedSelectors=['.modal-fixed-header','.modal-close','.modal-scroll-area','.modal-toast-rail','.modal-fixed-footer'];
                          window.authFixed=window.authFixedSelectors.map(s=>window.authShell.querySelector(s));}""")
                        for mode in ('register','login','register','login'):
                            page.evaluate("window.authPreviousForm=document.querySelector('#modal-form')")
                            page.locator('.modal-foot [data-open="'+mode+'"]').click()
                            expect(page.locator('.modal')).to_have_attribute('data-auth-screen',mode)
                            expect(page.locator('#fld-email')).to_have_value('owner@example.test')
                            expect(page.locator('#fld-password')).to_have_value('')
                            assert page.evaluate("document.querySelector('.modal')===window.authShell && document.querySelector('[data-backdrop]')===window.authBackdrop")
                            assert page.evaluate("window.authShell.getAnimations().length<=1")
                            assert page.evaluate("window.authFixed.every((n,i)=>n===window.authShell.querySelector(window.authFixedSelectors[i])) && !window.authPreviousForm.isConnected")
                        page.wait_for_function("()=>!document.querySelector('.modal').classList.contains('auth-height-motion')",timeout=3000)
                        # Retarget while the previous transition is still running.
                        motion=page.evaluate("""async ()=>{
                          const shell=window.authShell,frame=()=>new Promise(requestAnimationFrame);
                          const height=()=>shell.getBoundingClientRect().height;
                          const initial=height();
                          shell.querySelector('[data-open="register"]').click();
                          const start=performance.now(),samples=[];
                          while(performance.now()-start<110){await frame();samples.push(height());}
                          const before=height();
                          shell.querySelector('[data-open="login"]').click();
                          const after=height(),reverse=[],end=performance.now();
                          while(performance.now()-end<400){await frame();reverse.push(height());}
                          return {initial,before,after,samples,reverse,final:height()};
                        }""")
                        assert abs(motion['before']-motion['after'])<3, motion
                        assert abs(motion['initial']-motion['final'])<3, motion
                        assert max(motion['samples'])>motion['initial']+2, motion
                        assert all(b<=a+3 for a,b in zip(motion['reverse'],motion['reverse'][1:])), motion
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                        page.emulate_media(reduced_motion='reduce')
                        page.wait_for_function("()=>matchMedia('(prefers-reduced-motion: reduce)').matches")
                        page.locator('.modal-foot [data-open="register"]').click()
                        assert page.evaluate("!document.querySelector('.modal').classList.contains('auth-height-motion')")
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_auth_mobile_bottom_sheet_and_compact_controls(browser_https):
    """Auth-only edge-to-edge geometry and compact controls, including short viewports."""
    out=OUTPUT/"auth-mobile-sheet"
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        for engine in (play.chromium,play.webkit):
            browser=engine.launch(headless=True)
            try:
                for width,height in ((320,568),(375,667),(390,844),(760,844),(768,844),(1440,900)):
                    context=browser.new_context(viewport={"width":width,"height":height},
                        is_mobile=width<=760,has_touch=width<=760,
                        device_scale_factor=2 if width<=760 else 1,
                        ignore_https_errors=True,reduced_motion="reduce")
                    try:
                        page=context.new_page()
                        page.goto(browser_https+'/',wait_until='domcontentloaded')
                        page.locator('header [data-open="login"]').click()
                        modal=page.locator('.modal[data-auth-screen]')
                        for index,mode in enumerate(('login','register','login')):
                            expect(modal).to_have_attribute('data-auth-screen',mode)
                            geometry=modal.evaluate("""m=>{
                              const r=m.getBoundingClientRect(),s=getComputedStyle(m);
                              const footer=m.querySelector('.modal-fixed-footer');
                              const f=footer.getBoundingClientRect();
                              const buttons=[...footer.querySelectorAll('.form-actions .btn')].map(b=>{
                                const r=b.getBoundingClientRect(),s=getComputedStyle(b);
                                return {height:r.height,width:r.width,padding:parseFloat(s.paddingTop),bottom:r.bottom};
                              });
                              return {x:r.x,right:r.right,bottom:r.bottom,top:r.top,
                                width:innerWidth,height:innerHeight,
                                radius:parseFloat(s.borderBottomLeftRadius),footerBottom:f.bottom,buttons};
                            }""")
                            if width<=760:
                                assert abs(geometry['x'])<=1 and abs(geometry['right']-width)<=1,geometry
                                assert abs(geometry['bottom']-height)<=1 and geometry['top']>=-1,geometry
                                assert geometry['radius']==0,geometry
                                assert abs(geometry['footerBottom']-height)<=1,geometry
                                for button in geometry['buttons']:
                                    assert 44<=button['height']<=64 and button['width']>=44 and button['padding']<=10,geometry
                                    assert button['bottom']<=height,geometry
                            else:
                                assert geometry['x']>0 and geometry['right']<width and geometry['radius']>0,geometry
                            if mode=='register':
                                password=page.locator('#fld-password')
                                password.fill('7u#nQZ')
                                expect(page.locator('#auth-error-password')).to_have_text('Добавь ещё 2 символа')
                                panel=page.locator('[data-password-suggestions]')
                                expect(panel).to_be_visible()
                                page.locator('.password-field:has(#fld-password) [data-password-visibility]').click()
                                assert panel.evaluate("""p=>{
                                  const r=p.getBoundingClientRect(),b=[...p.querySelectorAll('button:not([hidden])')];
                                  return b.length>0&&b.every(x=>{
                                    const q=x.getBoundingClientRect();
                                    return q.height>=30&&q.height<=34&&q.right<=r.right+.5&&Math.abs(q.top-b[0].getBoundingClientRect().top)<1;
                                  })&&p.scrollWidth<=p.clientWidth+1;
                                }""")
                                page.locator('#fld-confirm_password').scroll_into_view_if_needed()
                                assert page.locator('#fld-confirm_password').evaluate("""e=>{
                                  const r=e.getBoundingClientRect(),s=e.closest('.modal-scroll-area').getBoundingClientRect();
                                  return r.top>=s.top-1&&r.bottom<=s.bottom+1;
                                }""")
                                page.screenshot(path=str(out/f'{engine.name}-{width}-register.png'),animations='disabled')
                            else:
                                page.screenshot(path=str(out/f'{engine.name}-{width}-login.png'),animations='disabled')
                            if index<2:
                                next_mode='register' if mode=='login' else 'login'
                                page.locator('.modal-foot [data-open="'+next_mode+'"]').click()
                        page.locator('.modal-close').click()
                        expect(modal).to_have_count(0)
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_auth_email_incomplete_feedback_waits_for_idle(browser_https):
    """Typing, correcting, submitting and changing screens use the same deadline."""
    with sync_playwright() as play:
        for engine in (play.chromium,play.webkit):
            browser=engine.launch(headless=True)
            try:
                for width in (375,1440):
                    context=browser.new_context(viewport={"width":width,"height":844},
                        ignore_https_errors=True,reduced_motion="reduce")
                    try:
                        page=context.new_page()
                        page.goto(browser_https+'/',wait_until='domcontentloaded')
                        page.locator('header [data-open="login"]').click()
                        email=page.locator('#fld-email')
                        error=page.locator('#auth-error-email')
                        email.fill('12@mail')
                        page.wait_for_timeout(1100)
                        expect(error).to_be_hidden()
                        email.fill('12@mail.')
                        page.wait_for_timeout(1100)
                        expect(error).to_be_hidden()
                        assert email.get_attribute('aria-invalid') is None
                        expect(error).to_have_text('Допиши окончание домена, например ru или com',timeout=2500)
                        email.fill('12@mail.r')
                        expect(error).to_be_hidden()
                        email.fill('12@mail.ru')
                        page.wait_for_timeout(2100)
                        expect(error).to_be_hidden()
                        assert email.get_attribute('aria-invalid') is None
                        email.fill('12@#mail')
                        expect(error).to_have_text('Убери символ # из домена',timeout=500)
                        email.fill('12@mail.')
                        expect(error).to_be_hidden()
                        page.locator('#modal-form').evaluate('form=>form.requestSubmit()')
                        expect(error).to_have_text('Допиши окончание домена, например ru или com',timeout=500)
                        email.fill('12@mail')
                        expect(error).to_be_hidden()
                        page.locator('.modal-foot [data-open="register"]').click()
                        page.locator('#fld-email').fill('valid@example.com')
                        page.wait_for_timeout(2100)
                        expect(page.locator('#auth-error-email')).to_be_hidden()
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_chat_marker_exclusive_across_resolutions_and_pointer_types(browser_https,application):
    """Actual game + computed marker visibility, not merely aria attributes."""
    from uuid import uuid4
    from test_cloud import login, call
    owner=login(application)
    guest=application.test_client()
    eid=call(owner,'POST','/api/santas',{'title':'Chat marker '+uuid4().hex[:8]},201).json['id']
    token=call(owner,'POST',f'/api/santas/{eid}/participants',{'name':'Marker guest'},201).json['participant_token']
    call(owner,'POST',f'/api/santas/{eid}/participants',{'name':'Marker second guest'},201)
    endpoint=f'/api/participant/{token}/messages/'
    route=browser_https+'/p/'+token
    rooms=('general','to-recipient','from-santa')
    out=OUTPUT/'chat-marker'
    out.mkdir(parents=True,exist_ok=True)
    marker_visible="""room=>{
      const buttons=[...document.querySelectorAll('#game-chat button[data-chat-room]')];
      const selected=buttons.filter(b=>b.getAttribute('aria-pressed')==='true');
      return selected.length===1&&selected[0].dataset.chatRoom===room&&
       buttons.every(b=>{
         const s=getComputedStyle(b,'::before');
         return b.dataset.chatRoom===room?s.content!=='none'&&Number(s.opacity)>=.9:
           s.content==='none'&&Number(s.opacity)===0&&s.animationName==='none';
       });
    }"""
    with sync_playwright() as play:
        # Before drawing, the one available chat is selected, even on touch.
        browser=play.webkit.launch(headless=True)
        try:
            context=browser.new_context(viewport={'width':375,'height':812},
                is_mobile=True,has_touch=True,ignore_https_errors=True)
            page=context.new_page()
            page.goto(route)
            expect(page.locator('#game-chat [data-chat-room]')).to_have_count(1)
            page.wait_for_function(marker_visible,arg='general')
            context.close()
        finally:
            browser.close()
        call(owner,'POST',f'/api/santas/{eid}/draw',{})
        for room in rooms:
            call(guest,'POST',endpoint+room,{'message':'Marker '+room},201)
        for engine in ('chromium','webkit'):
            browser=getattr(play,engine).launch(headless=True)
            try:
                for touch in (False,True):
                    context=browser.new_context(viewport={'width':390,'height':844},
                        is_mobile=touch,has_touch=touch,ignore_https_errors=True)
                    try:
                        page=context.new_page()
                        page.goto(route)
                        tabs=page.locator('#game-chat [data-chat-room]')
                        expect(tabs).to_have_count(3)
                        page.wait_for_function(marker_visible,arg='general')
                        for width in (320,375,390,430,760,761,768,1024,1440):
                            page.set_viewport_size({'width':width,'height':844})
                            chat=page.locator('.game-chat-messages')
                            initial_height=chat.bounding_box()['height']
                            for room in ('to-recipient','from-santa','general'):
                                tab=page.locator(f'#game-chat [data-chat-room="{room}"]')
                                if not touch:
                                    tab.hover()
                                    # Hover must not create a second marker.
                                    assert tab.evaluate("""b=>{
                                      const s=getComputedStyle(b,'::before');
                                      return b.getAttribute('aria-pressed')==='true'||
                                        (s.content==='none'&&Number(s.opacity)===0);
                                    }""")
                                if touch:
                                    tab.tap()
                                else:
                                    tab.click()
                                # Inactive brushes disappear immediately, even
                                # before the new selected brush finishes drawing.
                                expect(page.locator('#game-chat [data-chat-room][aria-pressed="true"]')).to_have_count(1)
                                expect(tab).to_have_attribute('aria-pressed','true')
                                assert tabs.evaluate_all("""bs=>bs.filter(b=>b.getAttribute('aria-pressed')!=='true').every(b=>getComputedStyle(b,'::before').content==='none')""")
                                page.wait_for_function(marker_visible,arg=room)
                                expect(page.locator('.game-chat-messages')).to_contain_text('Marker '+room)
                                assert abs(chat.bounding_box()['height']-initial_height)<=1
                                assert chat.evaluate("el=>getComputedStyle(el).scrollbarWidth==='none'||getComputedStyle(el,'::-webkit-scrollbar').display==='none'")
                                for other in rooms:
                                    if other!=room:
                                        expect(page.locator('.game-chat-messages')).not_to_contain_text('Marker '+other)
                            assert page.locator('#game-chat').evaluate('e=>e.getBoundingClientRect().width<=innerWidth+1')
                            if width in (375,1440):
                                page.locator('#game-chat').screenshot(path=str(out/f'{engine}-{width}-{"touch" if touch else "mouse"}.png'),animations='disabled')
                        # Reduced motion, keyboard, and sending to the selected room.
                        page.emulate_media(reduced_motion='reduce')
                        tab=page.locator('#game-chat [data-chat-room="from-santa"]')
                        tab.focus()
                        tab.press('Enter')
                        page.wait_for_function(marker_visible,arg='from-santa')
                        message='Selected room '+engine+str(touch)
                        page.locator('#game-chat-input').fill(message)
                        page.locator('#game-chat-form button[type="submit"]').click()
                        expect(page.locator('.game-chat-messages')).to_contain_text(message)
                        page.wait_for_function(marker_visible,arg='from-santa')
                        tab=page.locator('#game-chat [data-chat-room="general"]')
                        tab.press('Enter')
                        expect(page.locator('.game-chat-messages')).not_to_contain_text(message)
                        page.wait_for_function(marker_visible,arg='general')
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
def test_navigation_filter_markers_focus_and_noop_mutations(browser_https,application):
    """Real local UI, computed brushes, responsive geometry and DOM no-op."""
    from uuid import uuid4
    from test_cloud import login, call
    owner=login(application)
    suffix=uuid4().hex[:8]
    for category in ('День рождения','Новый год'):
        call(owner,'POST','/api/lists',{'title':'Audit '+category+' '+suffix,
             'occasion':category,'visibility':'private'},201)
    eid=call(owner,'POST','/api/santas',{'title':'Navigation audit '+suffix},201).json['id']
    widths=(320,375,390,430,760,761,768,1024,1440)
    results=[]
    out=OUTPUT/'navigation-selection'
    out.mkdir(parents=True,exist_ok=True)
    visible="""({selector,attribute})=>{
      const elements=[...document.querySelectorAll(selector.replace(/:visible/g,''))].filter(e=>!selector.includes(':visible')||(e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'));
      const selected=elements.filter(e=>attribute==='aria-current'?e.hasAttribute(attribute):e.getAttribute(attribute)==='true');
      return elements.length>0&&selected.length===1&&elements.every(e=>{
        if(e.closest('#mobile-nav'))return e.classList.contains('active')===selected.includes(e)&&(selected.includes(e)?getComputedStyle(e).backgroundColor!=='rgba(0, 0, 0, 0)':true);
        const style=getComputedStyle(e,'::before');
        return selected.includes(e)?style.content!=='none'&&Number(style.opacity)>=.9:
          style.content==='none'&&Number(style.opacity)===0&&style.animationName==='none';
      });
    }"""
    noop="""el=>{
      const root=el.closest('main,.notification-dialog');
      const observer=new MutationObserver(()=>{});
      observer.observe(root,{subtree:true,attributes:true,childList:true,characterData:true});
      el.click();
      const records=observer.takeRecords();observer.disconnect();
      return records.length;
    }"""
    with sync_playwright() as play:
        for engine in ('chromium','webkit'):
            browser=getattr(play,engine).launch(headless=True)
            try:
                for touch in (False,True):
                    ctx=browser.new_context(viewport={'width':390,'height':844},
                        is_mobile=touch,has_touch=touch,ignore_https_errors=True,
                        reduced_motion='no-preference')
                    try:
                        page=ctx.new_page()
                        page.goto(browser_https+'/')
                        browser_login(page)
                        page.wait_for_function("() => typeof ownerWarmupReady !== 'undefined' && ownerWarmupReady && !socialUnreadBusy",timeout=15000)
                        traffic=[]
                        page.on('request',lambda req: traffic.append((req.method,urlsplit(req.url).path)) if req.url.startswith(browser_https+'/api/') else None)
                        def require_fresh_owner_cache(path):
                            # Warm-cache traffic assertions are independent of runner speed.
                            # Exercise the real TTL / revalidation outside the timed interval;
                            # the explicit stale-cache tests below still verify deduplication.
                            remaining=page.evaluate("""async path=>{
                                let entry=ownerEntry(path);
                                if(!entry)throw new Error('Missing warm cache: '+path);
                                if(entry.expires-Date.now()<5000){
                                    await revalidateOwnerRead(path,entry);
                                    entry=ownerEntry(path);
                                }
                                return entry.expires-Date.now();
                            }""",path)
                            assert remaining>=5000,(path,remaining)
                        def assert_group(selector,attribute):
                            page.wait_for_function(visible,arg={'selector':selector,'attribute':attribute})
                        def exercise(selector,attribute,indices=None):
                            buttons=page.locator(selector)
                            count=buttons.count()
                            assert count>=2
                            for i in (indices if indices is not None else range(count)):
                                b=buttons.nth(i)
                                if not touch:
                                    b.hover()
                                    assert_group(selector,attribute)
                                if touch:b.tap()
                                else:b.click()
                                expect(b).to_have_attribute(attribute,'true')
                                assert buttons.evaluate_all("""(bs,attr)=>bs.filter(e=>e.getAttribute(attr)!=='true').every(e=>getComputedStyle(e,'::before').content==='none')""",attribute), (engine,touch,selector,i)
                                if selector=='.wishlist-view-tabs button':
                                    expect(page.locator('#wishlist-view-content')).not_to_contain_text('Загружаем вишлисты друзей…')
                                assert_group(selector,attribute)
                                before=len(traffic)
                                assert b.evaluate(noop)==0, (engine,touch,selector,i)
                                page.evaluate('() => new Promise(requestAnimationFrame)')
                                assert not [r for r in traffic[before:] if r[1] != '/api/notifications/unread-count'], (engine,touch,selector,i,traffic[before:])
                            if attribute=='aria-selected':
                                selected=page.locator(selector+'[aria-selected="true"]')
                                assert selected.get_attribute('tabindex')=='0'
                                def assert_focus(button):
                                    expect(button).to_be_focused()
                                    expect(button).to_have_attribute('aria-selected','true')
                                    assert button.evaluate("""e=>{
                                      const s=getComputedStyle(e);
                                      return s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>=2;
                                    }"""), (engine,touch,selector)
                                selected.focus()
                                for key, target in (('Home',buttons.first),('End',buttons.last),
                                                    ('ArrowRight',buttons.first),('ArrowLeft',buttons.last)):
                                    page.keyboard.press(key)
                                    assert_focus(target)
                                page.keyboard.press('Tab')
                                assert not buttons.evaluate_all('bs=>bs.includes(document.activeElement)')
                                page.keyboard.press('Shift+Tab')
                                assert_focus(buttons.last)
                                page.keyboard.press('Home')
                                assert_focus(buttons.first)
                                assert_group(selector,attribute)
                        # Warm navigation must retain the existing header and
                        # previously rendered owner views. No new page request.
                        page.evaluate("nav('/lists')")
                        expect(page.locator('.wishlists-page')).to_be_visible()
                        page.evaluate("window.__auditHeader=document.querySelector('header');window.__auditLists=document.querySelector('main')")
                        page.evaluate("nav('/santas')")
                        expect(page.locator('.santa-state-tabs')).to_be_visible()
                        page.evaluate("nav('/lists')")
                        assert page.evaluate("window.__auditHeader===document.querySelector('header')&&window.__auditLists===document.querySelector('main')")
                        for width in widths:
                            page.set_viewport_size({'width':width,'height':844})
                            page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
                            expect(page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar):visible')).to_be_visible()
                            assert_group(':is(header .nav,#mobile-nav .mobile-nav-bar) a:visible','aria-current')
                            inactive=page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) a:not([aria-current]):visible').first
                            inactive.focus()
                            assert_group(':is(header .nav,#mobile-nav .mobile-nav-bar) a:visible','aria-current')
                            if not touch:inactive.hover()
                            assert_group(':is(header .nav,#mobile-nav .mobile-nav-bar) a:visible','aria-current')
                            expect(page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) a[data-nav="/lists"]:visible')).to_have_attribute('aria-current','page')
                            # Switch local filters: existing cards remain mounted.
                            filters='.wishlist-filters button'
                            all_filter=page.locator(filters).filter(has_text=re.compile('^Все$'))
                            all_filter.click()
                            page.evaluate("window.__auditCards=[...document.querySelectorAll('[data-occasion]')]")
                            exercise(filters,'aria-pressed',[1,0])
                            assert page.evaluate("window.__auditCards.every((node,i)=>node===document.querySelectorAll('[data-occasion]')[i])")
                            assert page.locator('[data-occasion][hidden]').count()==0
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                            page.locator('.wishlist-filters').screenshot(path=str(out/f'{engine}-{touch}-{width}-filters.png'),animations='disabled')
                            exercise('.wishlist-view-tabs button','aria-selected',[1,0])
                            expect(page.locator('#wishlist-view-content')).to_have_attribute('aria-labelledby','wishlist-tab-mine')
                            require_fresh_owner_cache('/api/santas')
                            before=len(traffic)
                            page.evaluate("nav('/santas')")
                            expect(page.locator('.santa-state-tabs')).to_be_visible()
                            assert not [r for r in traffic[before:] if r[1] == '/api/santas'], (engine,touch,width,traffic[before:])
                            exercise('.santa-state-tabs button','aria-selected',[1,0])
                            expect(page.locator('#santa-state-panel')).to_have_attribute('aria-labelledby','santa-tab-current')
                            expect(page.locator('[data-santa-card-state="finished"]:not([hidden])')).to_have_count(0)
                            require_fresh_owner_cache('/api/lists')
                            before=len(traffic)
                            page.evaluate("nav('/lists')")
                            expect(page.locator('.wishlist-view-tabs')).to_be_visible()
                            assert not [r for r in traffic[before:] if r[1] == '/api/lists'], (engine,touch,width,traffic[before:])
                            results.append({'engine':engine,'touch':touch,'width':width,'navigation':'passed'})
                        page.evaluate("id=>nav('/santa/'+id)",eid)
                        expect(page.locator('#game-chat')).to_be_visible()
                        expect(page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) a[data-nav="/santas"]:visible')).to_have_attribute('aria-current','location')
                        page.go_back()
                        expect(page.locator('.wishlist-view-tabs')).to_be_visible()
                        expect(page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) a[data-nav="/lists"]:visible')).to_have_attribute('aria-current','page')
                        bell=page.locator('header .header-bell')
                        bell.click()
                        expect(page.locator('.notification-dialog')).to_be_visible()
                        expect(bell).to_have_attribute('aria-expanded','true')
                        for width in widths:
                            page.set_viewport_size({'width':width,'height':844})
                            exercise('.notification-tabs button','aria-selected',[1,2,3,0])
                            assert page.locator('.notification-tabs').evaluate('e=>e.getBoundingClientRect().width<=innerWidth+1')
                            if width<=760:
                                toolbar=page.locator('.notification-dialog-toolbar')
                                geometry=toolbar.evaluate("""e=>{
                                  const tabs=e.querySelector('.notification-tabs'),all=e.querySelector('.notification-read-all');
                                  const buttons=[...tabs.querySelectorAll('button'),all];
                                  const rects=buttons.map(b=>b.getBoundingClientRect());
                                  const outer=e.getBoundingClientRect(),centers=rects.map(r=>r.y+r.height/2);
                                  return {spread:Math.max(...centers)-Math.min(...centers),tabs:rects.length-1,
                                    contained:rects.every(r=>r.left>=outer.left-.5&&r.right<=outer.right+.5),
                                    separated:rects.slice(0,-1).every((r,i)=>r.right<=rects[i+1].left+.5),
                                    hit:buttons.every((b,i)=>{const r=rects[i];return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}),
                                    minWidth:Math.min(...rects.map(r=>r.width)),minHeight:Math.min(...rects.map(r=>r.height)),
                                    overflow:tabs.scrollWidth-tabs.clientWidth};
                                }""")
                                assert geometry['tabs']==4 and geometry['spread']<=.5 and geometry['contained'] and geometry['separated'] and geometry['hit'],geometry
                                assert geometry['minWidth']>=43.9 and geometry['minHeight']>=43.9 and geometry['overflow']<=1,geometry
                                toolbar.screenshot(path=str(out/f'{engine}-{touch}-{width}-notifications-toolbar.png'),animations='disabled')
                            page.locator('.notification-tabs').screenshot(path=str(out/f'{engine}-{touch}-{width}-notifications.png'),animations='disabled')
                            next(r for r in results if r['engine']==engine and r['touch']==touch and r['width']==width)['notifications']='passed'
                        page.keyboard.press('Escape')
                        expect(bell).to_have_attribute('aria-expanded','false')
                        expect(bell).to_be_focused()
                    finally:
                        ctx.close()
            finally:
                browser.close()

    assert len(results)==36 and all(r.get('notifications')=='passed' for r in results)
    (out/'matrix.json').write_text(json.dumps(results,indent=2),encoding='utf-8')


@pytest.mark.browser
@pytest.mark.parametrize("engine", ["chromium","webkit"])
def test_owner_cache_revalidation_lru_session_and_dom(browser_https,application,engine):
    from test_cloud import login, call
    from uuid import uuid4
    owner=login(application)
    first='Cache first '+uuid4().hex[:8]
    second='Cache second '+uuid4().hex[:8]
    lid=call(owner,'POST','/api/lists',{'title':first,'occasion':'День рождения'},201).json['id']
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844})
            page=context.new_page()
            page.goto(browser_https+'/')
            browser_login(page)
            page.wait_for_function("() => ownerWarmupReady && !socialUnreadBusy",timeout=15000)
            page.evaluate("nav('/lists')")
            expect(page.get_by_text(first,exact=True)).to_be_visible()
            page.evaluate("""id=>{
              window.cacheMain=document.querySelector('#page-view main');
              window.cacheHeader=document.querySelector('header');
              window.cacheCard=document.querySelector('a[data-nav="/list/'+id+'"]').closest('article');
            }""",lid)
            page.locator('[data-wishlist-filter="День рождения"]').click()
            page.locator('[data-wishlist-filter="День рождения"]').focus()
            traffic=[]
            page.on('request',lambda r: traffic.append(urlsplit(r.url).path) if '/api/' in r.url else None)
            call(owner,'POST','/api/lists',{'title':second,'occasion':'День рождения'},201)
            page.evaluate("""async()=>{
              const entry=ownerDataCache.get('/api/lists');entry.expires=0;
              await Promise.all([revalidateOwnerRead('/api/lists',entry),revalidateOwnerRead('/api/lists',entry)]);
            }""")
            expect(page.get_by_text(second,exact=True)).to_be_visible()
            assert traffic.count('/api/lists')==1
            assert page.evaluate("""id=>cacheMain===document.querySelector('#page-view main') &&
              cacheHeader===document.querySelector('header') &&
              cacheCard===document.querySelector('a[data-nav="/list/'+id+'"]').closest('article') &&
              document.activeElement?.dataset.wishlistFilter==='День рождения' &&
              document.activeElement?.getAttribute('aria-pressed')==='true'""",lid)
            assert page.evaluate("""async()=>{
              const observer=new MutationObserver(()=>{});
              observer.observe(cacheMain,{subtree:true,childList:true,attributes:true,characterData:true});
              await revalidateOwnerRead('/api/lists',ownerDataCache.get('/api/lists'));
              const count=observer.takeRecords().length;observer.disconnect();return count;
            }""")==0
            # Check the actual cache implementation, without issuing synthetic HTTP requests.
            result=page.evaluate("""()=>{
              for(let i=1;i<=100;i++)seedOwnerCache('/api/lists/'+(90000+i),{id:i});
              const size=ownerDataCache.size;
              const firstGone=!ownerDataCache.has('/api/lists/90001');
              ownerEntry('/api/lists/90100');
              for(let i=101;i<=110;i++)seedOwnerCache('/api/lists/'+(90000+i),{id:i});
              const recentKept=ownerDataCache.has('/api/lists/90100');
              const original=Date.now;Date.now=()=>original()+11*60*1000;
              try{pruneOwnerData();return {size,firstGone,recentKept,remaining:[...ownerDataCache.keys()].filter(k=>!ownerPinned(k)).length,pinned:ownerDataCache.has('/api/lists')};}
              finally{Date.now=original;}
            }""")
            assert result['size']<=32 and result['firstGone'] and result['recentKept']
            assert result['remaining']==0 and result['pinned']
            assert page.evaluate("""()=>{
              seedOwnerCache('/api/lists/99998',{large:'x'.repeat(5*1024*1024)});
              return !ownerDataCache.has('/api/lists/99998');
            }""")
            # A GET started before a write cannot overwrite the newer result.
            assert page.evaluate("""async()=>{
              const original=window.fetch;const callbacks=[];
              window.fetch=()=>new Promise(resolve=>callbacks.push(resolve));
              try{
               const old=api('/api/lists/99997');
               invalidateOwnerDataForMutation('/api/lists/99997');
               const fresh=api('/api/lists/99997');
               callbacks[1](new Response(JSON.stringify({value:'fresh'}),{status:200}));
               await fresh;
               callbacks[0](new Response(JSON.stringify({value:'old'}),{status:200}));
               return (await old).value==='fresh'&&ownerDataCache.get('/api/lists/99997').value.value==='fresh'&&callbacks.length===2;
              }finally{window.fetch=original;}
            }""")
            # Stale network response may not cross even a same-user session epoch.
            assert page.evaluate("""async()=>{
              const original=window.fetch;let resolve;
              window.fetch=()=>new Promise(r=>resolve=r);
              try{
               const pending=api('/api/lists/99999').then(()=>false,e=>e.name==='AbortError');
               clearOwnerDataCache();
               resolve(new Response(JSON.stringify({private:'old-session'}),{status:200}));
               return await pending && !ownerDataCache.has('/api/lists/99999');
              }finally{window.fetch=original;}
            }""")
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize("engine", ["chromium","webkit"])
def test_chat_incremental_history_and_cleanup(browser_https,application,engine):
    from test_cloud import login,call
    from cloud import db
    owner=login(application)
    eid=call(owner,'POST','/api/santas',{'title':'Chat performance regression'},201).json['id']
    with db.transaction(write=True) as con:
        pid=con.execute('SELECT id FROM participants WHERE event_id=?',(eid,)).fetchone()['id']
        for i in range(65):
            con.execute("INSERT INTO santa_messages(event_id,sender_id,room,message,created_at) VALUES(?,?,'general',?,now())",(eid,pid,f'perf-message-{i}'))
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},service_workers='block')
            # Network interception fixtures do not use the service worker.
            # The separate PWA test exercises real controlled navigation.
            context.add_init_script("if ('serviceWorker' in navigator) Object.defineProperty(navigator.serviceWorker,'register',{value:()=>Promise.reject(new Error('Network interception fixture'))})")
            page=context.new_page()
            page.goto(browser_https+'/')
            browser_login(page)
            page.evaluate("id=>nav('/santa/'+id)",eid)
            expect(page.locator('.chat-message')).to_have_count(60)
            page.evaluate("window.chatLast=document.querySelector('.chat-message:last-child')")
            # Hold a real delta GET while a user asks for older history.
            # Two rapid clicks must deduplicate only the older-page request.
            held=[]
            older_requests=[]
            delta_pattern=re.compile(r'/messages/general\?after=\d+$')
            page.route(delta_pattern,lambda route:held.append(route))
            page.on('request',lambda r:older_requests.append(r.url) if '/messages/general?before=' in r.url else None)
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            for _ in range(100):
                if held:break
                page.wait_for_timeout(50)
            assert len(held)==1
            page.evaluate("""()=>{const button=document.querySelector('[data-chat-older]');button.click();button.click();}""")
            expect(page.locator('.chat-message')).to_have_count(65)
            assert len(older_requests)==1
            # Visibility refresh reschedules the timer only after the delta
            # response is consumed and merged. Wait for that observable
            # completion rather than assuming 150ms is sufficient.
            previous_timer=page.evaluate('gameChatTimer')
            with page.expect_response(lambda r:delta_pattern.search(r.url) is not None):
                held[0].continue_()
            page.unroute(delta_pattern)
            page.wait_for_function('(previous)=>gameChatTimer!==null&&gameChatTimer!==previous',
                                   arg=previous_timer,timeout=5000)
            assert page.evaluate("chatLast===document.querySelector('.chat-message:last-child')")
            with db.transaction(write=True) as con:
                con.execute("INSERT INTO santa_messages(event_id,sender_id,room,message,created_at) VALUES(?,?,'general',?,now())",(eid,pid,'perf-live-new'))
            requests=[]
            page.on('request',lambda r: requests.append(r.url) if '/messages/' in r.url else None)
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(page.get_by_text('perf-live-new',exact=True)).to_be_visible()
            assert any('?after=' in r for r in requests)
            assert page.evaluate("chatLast.isConnected")
            page.evaluate("nav('/lists')")
            expect(page.locator('.wishlists-page')).to_be_visible()
            assert page.evaluate("gameChatTimer===null && gameRosterTimer===null && gameLifecycleCleanup.length===0 && gameGiftDisposers.size===0")
            # Repeated route lifecycle, not a heap-size claim: every exit
            # must release timers, listeners and observers.
            for _ in range(3):
                page.evaluate("id=>nav('/santa/'+id)",eid)
                expect(page.locator('#game-chat')).to_be_visible()
                page.evaluate("nav('/lists')")
                expect(page.locator('.wishlists-page')).to_be_visible()
                assert page.evaluate("gameChatTimer===null && gameRosterTimer===null && gameLifecycleCleanup.length===0 && gameGiftDisposers.size===0")
            from test_cloud import IDS
            with db.transaction(write=True) as con:
                for i in range(65):
                    con.execute("INSERT INTO social_notifications(recipient_id,kind,message,target_path) VALUES(?,'wishlist_new',?,'/')",
                                (IDS['owner@example.test'],f'perf-{engine}-notice-{i}'))
            page.evaluate("dropOwnerRead('/api/notifications');nav('/notifications',{force:true})")
            expect(page.get_by_text(f'perf-{engine}-notice-64',exact=True)).to_be_visible()
            page.evaluate("window.noticeFirst=document.querySelector('[data-notification-id]')")
            page.locator('[data-notification-pagination] [data-social-action="notification-older"]').click()
            expect(page.get_by_text(f'perf-{engine}-notice-0',exact=True)).to_be_visible()
            assert page.evaluate("noticeFirst===document.querySelector('[data-notification-id]')")
            page.locator('header .header-bell').click()
            expect(page.locator('.notification-dialog')).to_be_visible()
            page.locator('.notification-dialog [data-social-action="notification-older"]').click()
            expect(page.locator('.notification-dialog').get_by_text(f'perf-{engine}-notice-0',exact=True)).to_be_visible()
            page.locator('.modal-close').click()
            assert page.evaluate("notificationModalItems.length===0")
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_performance_soak_real_polling_session_and_retention(browser_https, application, engine):
    """Real timers/HTTP and two authenticated fixture users. No hosted DB.
    Chromium CDP snapshots are analyzed in RAM; never upload raw heap contents.
    """
    import gc
    import time
    from uuid import uuid4
    from test_cloud import login, call
    from cloud import db

    owner=login(application)
    other=login(application,'other@example.test')
    suffix=uuid4().hex[:8]
    own_title='Soak private A '+suffix
    other_title='Soak private B '+suffix
    call(owner,'POST','/api/lists',{'title':own_title,'visibility':'private'},201)
    call(other,'POST','/api/lists',{'title':other_title,'visibility':'private'},201)
    eid=call(owner,'POST','/api/santas',{'title':'Soak game '+suffix},201).json['id']
    with db.transaction(write=True) as con:
        pid=con.execute('SELECT id FROM participants WHERE event_id=?',(eid,)).fetchone()['id']
        con.execute("INSERT INTO santa_messages(event_id,sender_id,room,message,created_at) VALUES(?,?,'general','soak seed',now())",(eid,pid))
    for n in range(2):
        call(owner,'POST',f'/api/santas/{eid}/my-wishes',{'title':f'Soak gift {n}'},201)

    output=OUTPUT/'performance-soak'
    output.mkdir(parents=True,exist_ok=True)
    report={'engine':engine,'scope':'CI localhost PostgreSQL; mock external Auth; real browser HTTP and wall time'}
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844})
            page=context.new_page()
            errors=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(browser_https+'/')
            browser_login(page)
            page.wait_for_function("()=>ownerWarmupReady&&!socialUnreadBusy",timeout=15000)
            page.evaluate("nav('/lists')")
            expect(page.get_by_text(own_title,exact=True)).to_be_visible()
            page.evaluate("window.soakRoots=[]")
            cdp=context.new_cdp_session(page) if engine=='chromium' else None

            def sample_heap():
                if cdp is None:
                    return None
                cdp.send('HeapProfiler.collectGarbage')
                cdp.send('HeapProfiler.collectGarbage')
                chunks=[]
                def add_chunk(event):
                    chunks.append(event['chunk'])
                cdp.on('HeapProfiler.addHeapSnapshotChunk',add_chunk)
                try:
                    cdp.send('HeapProfiler.takeHeapSnapshot',{'reportProgress':False})
                finally:
                    cdp.remove_listener('HeapProfiler.addHeapSnapshotChunk',add_chunk)
                raw=json.loads(''.join(chunks))
                fields=raw['snapshot']['meta']['node_fields']
                width=len(fields)
                nodes=raw['nodes']
                types=raw['snapshot']['meta']['node_types'][0]
                strings=raw['strings']
                detached=0
                if 'detachedness' in fields:
                    offset=fields.index('detachedness')
                    detached=sum(nodes[i+offset]==2 for i in range(0,len(nodes),width))
                native_detached=sum(types[nodes[i]]=='native' and strings[nodes[i+fields.index('name')]].startswith('Detached ')
                                    for i in range(0,len(nodes),width))
                result={'snapshot_nodes':len(nodes)//width,
                        'snapshot_detached':detached,'snapshot_native_detached':native_detached,
                        **cdp.send('Runtime.getHeapUsage'),**cdp.send('Memory.getDOMCounters')}
                del raw,nodes,strings,chunks
                gc.collect()
                return result

            def cycle():
                # Playwright locator waits can retain their matched DOM in the
                # injected automation world. Use an in-page readiness probe
                # returning primitives only; do not export handles to CDP.
                assert page.evaluate("""async({id,title})=>{
                  const until=async predicate=>{
                    const start=performance.now();
                    while(!predicate()){
                      if(performance.now()-start>15000)throw Error('soak route not ready');
                      await new Promise(resolve=>setTimeout(resolve,20));
                    }
                  };
                  nav('/santa/'+id);
                  await until(()=>[...document.querySelectorAll('.chat-message p')].some(n=>n.textContent==='soak seed'));
                  if(typeof WeakRef==='function')soakRoots.push(new WeakRef(document.querySelector('#game-chat')));
                  nav('/lists');
                  await until(()=>document.querySelector('.wishlists-page')?.textContent.includes(title));
                  return gameChatTimer===null&&gameRosterTimer===null&&gameLifecycleCleanup.length===0&&gameGiftDisposers.size===0;
                }""",{'id':eid,'title':own_title})
            for _ in range(3):cycle()
            page.wait_for_timeout(400)
            report['heap_before']=sample_heap()
            for _ in range(20):cycle()
            page.wait_for_timeout(400)
            report['heap_after']=sample_heap()
            if cdp:
                cdp.send('HeapProfiler.collectGarbage')
                report['old_chat_roots_retained']=page.evaluate("soakRoots.filter(r=>r.deref()).length")
                assert report['old_chat_roots_retained']<=2, report
                before,after=report['heap_before'],report['heap_after']
                # Bounded cache and unavoidable browser/automation noise, not a
                # universal proof of zero leaks. Allow warm JIT/DOM variation.
                assert after['usedSize']-before['usedSize']<4*1024*1024,report
                assert after['nodes']-before['nodes']<500,report
                assert after['jsEventListeners']-before['jsEventListeners']<80,report
            report['cycles']=23
            report['cache']=page.evaluate("""()=>({data:ownerDataCache.size,views:ownerTabViews.size,
                 detailBytes:[...ownerDataCache].filter(([k])=>!ownerPinned(k)).reduce((n,[k,v])=>n+(v.bytes||0),0)})""")
            assert report['cache']['data']<=32 and report['cache']['views']<=6
            assert report['cache']['detailBytes']<=8*1024*1024

            # Real wall-time polling: do not accelerate or replace application timers.
            events=[]
            finished=[]
            all_api=[]
            origin=browser_https
            def record_request(r):
                p=urlsplit(r.url).path
                if r.url.startswith(origin+'/api/'):all_api.append(r)
                if r.url.startswith(origin+'/api/') and (p.endswith('/roster') or '/messages/' in p):
                    events.append({'kind':'roster' if p.endswith('/roster') else 'chat',
                                   't':time.monotonic(),'delta':bool(urlsplit(r.url).query)})
            page.on('request',record_request)
            page.on('requestfinished',lambda r:finished.append(r) if r.url.startswith(origin+'/api/') else None)
            page.bring_to_front()
            page.evaluate("id=>nav('/santa/'+id)",eid)
            expect(page.get_by_text('soak seed',exact=True)).to_be_visible()
            page.wait_for_timeout(113000)
            chat=[x for x in events if x['kind']=='chat']
            roster=[x for x in events if x['kind']=='roster']
            report['polling']={'wall_seconds':113,'chat_count':len(chat),'roster_count':len(roster),
                'chat_intervals':[round(b['t']-a['t'],2) for a,b in zip(chat,chat[1:])],
                'roster_intervals':[round(b['t']-a['t'],2) for a,b in zip(roster,roster[1:])],
                'delta_requests':sum(x['delta'] for x in chat)}
            sizes=[]
            for req in finished:
                try:sizes.append(req.sizes())
                except Exception:pass
            report['polling']['api_requests']=len(all_api)
            report['polling']['sized_responses']=len(sizes)
            report['polling']['response_body_bytes']=sum(v['responseBodySize'] for v in sizes)
            report['polling']['response_header_bytes']=sum(v['responseHeadersSize'] for v in sizes)
            assert len(chat)==4 and len(roster)==3,report
            for actual,expected in zip(report['polling']['chat_intervals'],[15,30,60]):
                assert abs(actual-expected)<5,report
            for actual,expected in zip(report['polling']['roster_intervals'],[30,60]):
                assert abs(actual-expected)<5,report
            assert report['polling']['delta_requests']==3,report
            page.evaluate("nav('/lists')")
            expect(page.get_by_text(own_title,exact=True)).to_be_visible()
            count=len(events)
            page.wait_for_timeout(16000)
            assert len(events)==count,report
            report['requests_after_exit_16s']=len(events)-count

            # Real application logout/login in same browser context plus another
            # tab sharing cookies: previous private DOM must disappear.
            page.evaluate("nav('/')")
            expect(page.locator('.dashboard-page')).to_be_visible()
            second=context.new_page()
            second.goto(browser_https+'/')
            expect(second.locator('.dashboard-page')).to_be_visible()
            second.evaluate("nav('/lists')")
            expect(second.get_by_text(own_title,exact=True)).to_be_visible()
            page.bring_to_front()
            page.locator('header [data-action="logout"]').click()
            expect(page.locator('header [data-open="login"]')).to_be_visible()
            expect(second.locator('header [data-open="login"]')).to_be_visible()
            assert second.evaluate("ownerDataCache.size===0&&ownerTabViews.size===0&&gameLifecycleCleanup.length===0")
            expect(second.get_by_text(own_title,exact=True)).to_have_count(0)
            browser_login(page,'other@example.test')
            page.evaluate("nav('/lists')")
            expect(page.get_by_text(other_title,exact=True)).to_be_visible()
            expect(page.get_by_text(own_title,exact=True)).to_have_count(0)
            second.evaluate("nav('/lists',{force:true})")
            expect(second.get_by_text(other_title,exact=True)).to_be_visible()
            expect(second.get_by_text(own_title,exact=True)).to_have_count(0)
            report['account_switch']='passed'
            report['page_errors']=len(errors)
            assert not errors,errors
        finally:
            (output/f'{engine}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            browser.close()


def assert_invite_branding(container,hover_evidence=None):
    page=container.page
    controls=container.locator('.btn')
    expect(controls).to_have_count(5)
    expected=[
        ('Ссылка','rgb(249, 231, 163)','rgb(229, 213, 150)','rgb(48, 43, 36)'),
        ('QR','rgb(249, 231, 163)','rgb(229, 213, 150)','rgb(48, 43, 36)'),
        ('Telegram','rgb(19, 121, 173)','rgb(17, 111, 159)','rgb(255, 255, 255)'),
        ('VK','rgb(0, 98, 214)','rgb(0, 90, 197)','rgb(255, 255, 255)'),
        ('MAX','rgb(71, 26, 255)','rgb(65, 24, 235)','rgb(255, 255, 255)'),
    ]
    def contrast(control):
        assert control.evaluate("""el=>{
            const luminance=color=>color.match(/\\d+/g).slice(0,3).map(Number).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
            const css=getComputedStyle(el),a=luminance(css.color),b=luminance(css.backgroundColor);
            return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5;
        }""")
    def geometry():
        return controls.evaluate_all("""els=>els.map(el=>{
            const r=el.getBoundingClientRect(),p=el.parentElement.getBoundingClientRect();
            return [r.x-p.x,r.y-p.y,r.width,r.height];
        })""")
    def check_geometry(before):
        after=geometry()
        assert all(abs(a-b)<=1 for row1,row2 in zip(before,after)
                   for a,b in zip(row1,row2)),(before,after)
    def neutral():
        page.mouse.move(0,0)
        controls.evaluate_all("els=>els.forEach(el=>el.blur())")
    neutral()
    # Navigation may have just mounted an animated main. Hover is a pointer
    # interaction with a stable, visible control, not a race with route entry.
    page.evaluate("document.fonts.ready")
    page.wait_for_function("""()=>[...document.querySelectorAll('#page-view > main,.site-header')]
        .every(el=>el.getAnimations().every(a=>a.playState!=='running'&&!a.pending))""")
    controls.first.evaluate("""el=>el.parentElement.scrollIntoView(
        {block:'center',inline:'nearest',behavior:'instant'})""")
    page.wait_for_function("""()=>[...document.querySelectorAll('#page-view > main,.site-header')]
        .every(el=>el.getAnimations().every(a=>a.playState!=='running'&&!a.pending))""")
    # Require stable viewport geometry and hit-testing over consecutive frames.
    # Do not force the hover or bypass a real covering element.
    assert controls.first.evaluate("""el=>new Promise(resolve=>{
        const group=el.parentElement,start=performance.now();
        let previous='',stable=0;
        function frame(){
            const nodes=[...group.querySelectorAll('.btn')];
            const rects=nodes.map(n=>n.getBoundingClientRect());
            const signature=JSON.stringify(rects.map(r=>[r.x,r.y,r.width,r.height]));
            const hit=nodes.length===5&&nodes.every((n,i)=>{
                const r=rects[i];
                return n.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            });
            stable=hit&&signature===previous?stable+1:0;previous=signature;
            if(stable>=3){resolve(true);return;}
            if(performance.now()-start>3000){resolve(false);return;}
            requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
    })"""),'Invitation controls must be stable and reachable before hover'
    assert controls.evaluate_all("""els=>{
        const r=els.map(el=>el.getBoundingClientRect());
        return r.length===5&&r.every((v,i)=>Math.abs(v.top-r[0].top)<=1&&
            (!i||v.left>=r[i-1].right-1));
    }"""),'All five invite buttons must occupy one row without overlap'
    for i,(label,background,hover,foreground) in enumerate(expected):
        control=controls.nth(i)
        expect(control).to_be_visible()
        expect(control).to_have_text(label)
        if i>=2:
            expect(control).to_have_attribute('aria-label',label)
            if page.evaluate("matchMedia('(max-width:760px)').matches"):
                expect(control.locator('.invite-social-label')).to_be_hidden()
                expect(control.locator('svg')).to_have_css('width','22px')
            else:
                expect(control.locator('.invite-social-label')).to_be_visible()
        expect(control).to_have_css('background-color',background)
        expect(control).to_have_css('color',foreground)
        contrast(control)
        dimensions=control.evaluate("""el=>{
            const r=el.getBoundingClientRect();
            return {client:el.clientWidth,scroll:el.scrollWidth,width:r.width,height:r.height,
                    left:r.left,right:r.right,viewport:innerWidth};
        }""")
        assert dimensions['scroll']<=dimensions['client']+1,(label,dimensions)
        assert dimensions['height']>=44,(label,dimensions)
        assert dimensions['left']>=-1 and dimensions['right']<=dimensions['viewport']+1,(label,dimensions)
        if container.evaluate("el=>el.matches('.santa-share')"):
            assert dimensions['width']>=44,(label,dimensions)
        expect(control.locator('svg')).to_have_count(1)
        if i>=2:
            expect(control.locator('svg path')).to_have_count(1)
            expect(control.locator('svg')).to_have_css('color','rgb(255, 255, 255)')
            assert control.locator('svg path').evaluate("(path)=>{const b=path.getBBox();return b.width>0&&b.height>0&&getComputedStyle(path).fill==='rgb(255, 255, 255)'}")
            if label=='MAX':
                assert control.locator('svg path').get_attribute('d').startswith('M508.211 878.328')
        before=geometry()
        control.hover()
        expect(control).to_have_css('background-color',hover)
        assert control.evaluate("""el=>{
            const r=el.getBoundingClientRect();
            return el.matches(':hover')&&el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
        }"""),label
        expect(control).to_have_css('color',foreground)
        expect(control).to_have_css('box-shadow','none')
        expect(control).to_have_css('transform','none')
        contrast(control)
        check_geometry(before)
        if hover_evidence is not None and label=='Telegram':
            container.screenshot(path=str(hover_evidence),animations='disabled')
        neutral()
        # Enter focus using real keyboard navigation, independently of hover.
        controls.nth(i-1 if i else 1).focus()
        page.keyboard.press('Tab' if i else 'Shift+Tab')
        expect(control).to_be_focused()
        assert control.evaluate("el=>el.matches(':focus-visible')"),label
        expect(control).to_have_css('background-color',hover)
        expect(control).to_have_css('color',foreground)
        expect(control).to_have_css('box-shadow','none')
        assert control.evaluate("""el=>{
            const s=getComputedStyle(el);
            return s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>=2;
        }"""),label
        contrast(control)
        check_geometry(before)
        neutral()
        expect(control).to_have_css('background-color',background)


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_friends_exact_search_and_qr_invite(browser_https,application,engine):
    from test_cloud import login,call,IDS
    from cloud import db
    owner=login(application);other=login(application,'other@example.test')
    aid,bid=map(str,IDS.values())
    with db.transaction(write=True) as con:
        con.execute('DELETE FROM friendships WHERE user_low=? AND user_high=?',(aid,bid))
    call(owner,'PATCH','/api/profile/me',{'name':'Александр','handle':'qrowner','last_name':'Иванов','patronymic':'Петрович','show_full_name':True,'discoverable':True})
    call(other,'PATCH','/api/profile/me',{'name':'Александр','handle':'qrother','discoverable':True})
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            try:
                ctx=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844})
                page=ctx.new_page();page.goto(browser_https+'/');browser_login(page,landing='identity')
                page.evaluate("nav('/friends')")
                expect(page.get_by_role('heading',name='Приглашённые друзья')).to_be_visible()
                expect(page.get_by_role('button',name='Пригласить друга')).to_have_count(1)
                search=page.locator('#social-search-form input[name=q]')
                search.fill('@qrother');page.locator('#social-search-form button').click()
                result=page.locator('#social-search-results')
                expect(result.get_by_text('@qrother',exact=True)).to_be_visible()
                page.evaluate("""()=>{window.friendInput=document.querySelector('#social-search-form input');
                  window.searchRow=document.querySelector('#social-search-results [data-person-id]');
                  window.searchLink=window.searchRow.querySelector('.social-person-link');}""")
                search.focus()
                with page.expect_response(lambda r:'/api/users/search?' in r.url) as repeated:
                    page.evaluate("document.querySelector('#social-search-form').requestSubmit()")
                assert repeated.value.ok
                expect(result).not_to_have_attribute('aria-busy','true')
                assert page.evaluate("window.searchRow===document.querySelector('#social-search-results [data-person-id]')&&window.searchLink===window.searchRow.querySelector('.social-person-link')")
                expect(search).to_be_focused()
                result.get_by_role('button',name='В друзья',exact=True).click()
                expect(result.get_by_text('Заявка отправлена',exact=True)).to_be_visible()
                assert page.evaluate("friendInput===document.querySelector('#social-search-form input')")
                expect(search).to_have_value('@qrother')
                with page.expect_response(lambda res: res.url.endswith('/api/friend-invites/me') and res.request.method=='POST') as invite_response:
                    page.get_by_role('button',name='Пригласить друга').click()
                rows=invite_response.value.json()['qr']
                link=page.locator('#personal-invite-link')
                expect(link).to_be_visible()
                url=link.get_attribute('data-invite-url');assert url.startswith(browser_https+'/i/')
                expect(page.locator('.personal-invite-modal input')).to_have_count(0)
                expect(page.locator('.personal-invite-modal [data-referral-count]')).to_have_count(0)
                expect(page.get_by_role('button',name='Поделиться ссылкой',exact=True)).to_have_count(0)
                page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{window.copiedInvite=text;}}})")
                def check_copy_feedback(width,*,wait_for_expiry=False):
                    group=page.locator('.personal-invite-social')
                    rail=page.locator('.personal-invite-modal > .modal-toast-rail')
                    link.scroll_into_view_if_needed()
                    def geometry():
                        return group.evaluate("""e=>{
                          const r=e.getBoundingClientRect(),d=e.closest('.modal').getBoundingClientRect();
                          return [r.x-d.x,r.y-d.y,r.width,r.height];
                        }""")
                    before=geometry()
                    link.click()
                    page.wait_for_function('(url)=>window.copiedInvite===url',arg=url)
                    expect(rail.locator('.toast')).to_have_text('Ссылка скопирована')
                    assert group.evaluate("""e=>{
                      const a=e.getBoundingClientRect(),b=e.closest('.modal').querySelector('.modal-toast-rail .toast').getBoundingClientRect();
                      return a.bottom<=b.top+1;
                    }"""),'Invite feedback must not cover the share buttons'
                    assert all(abs(a-b)<=1 for a,b in zip(before,geometry())),(engine,width,before,geometry())
                    evidence=OUTPUT/'friend-invite';evidence.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(evidence/f'{engine}-copy-feedback-{width}.png'),animations='disabled')
                    if wait_for_expiry:
                        expect(rail.locator('.toast')).to_have_count(0,timeout=6500)
                        assert all(abs(a-b)<=1 for a,b in zip(before,geometry())),(engine,width,before,geometry())
                check_copy_feedback(390,wait_for_expiry=True)
                assert page.locator('.personal-invite-social').evaluate("el=>{const r=[...el.children].map(c=>c.getBoundingClientRect());return r.length===5&&r.every(x=>Math.abs(x.top-r[0].top)<1)&&r.every(x=>x.width>0&&x.height>=44)}")
                expect(page.locator('#personal-invite-qr')).to_be_visible()
                output=OUTPUT/'friend-invite';output.mkdir(parents=True,exist_ok=True)
                assert_invite_branding(page.locator('.personal-invite-social'),output/f'{engine}-friend-hover-390.png')
                page.wait_for_function("()=>document.querySelector('#personal-invite-qr')?.complete && document.querySelector('#personal-invite-qr')?.naturalWidth>0")
                assert page.locator('#personal-invite-qr').evaluate("img=>img.complete&&img.naturalWidth>0&&img.src.startsWith('data:image/png')")
                expect(page.get_by_role('button',name='QR',exact=True)).to_be_visible()
                expect(page.locator('.personal-invite-modal .modal-fixed-header .modal-close')).to_be_visible()
                expect(page.locator('.personal-invite-modal .modal-fixed-footer')).to_be_visible()
                # The shareable PNG keeps branding outside the matrix.
                # Compare every module outside the intentional avatar overlay, including its quiet zone.
                assert page.locator('.personal-invite-modal .invite-brand').count()==0
                pixels=page.locator('#personal-invite-qr').evaluate("""(img,rows)=>{
                    const c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight;
                    const ctx=c.getContext('2d');ctx.drawImage(img,0,0);
                    const band=c.height-c.width,scale=c.width/rows.length;
                    const data=ctx.getImageData(0,0,c.width,c.height).data;
                    let correct=true;
                    for(let y=0;y<rows.length;y++)for(let x=0;x<rows.length;x++){
                      const i=4*((band+y*scale+Math.floor(scale/2))*c.width+x*scale+Math.floor(scale/2));
                      if(Math.hypot(x-(rows.length-1)/2,y-(rows.length-1)/2)<=6.5)continue;
                      if([[4,4],[rows.length-11,4],[4,rows.length-11]].some(([a,b])=>x>=a&&x<a+7&&y>=b&&y<b+7))continue;
                      const v=rows[y][x]==='1'?0:255;
                      if(data[i]!==v||data[i+1]!==v||data[i+2]!==v||data[i+3]!==255)correct=false;
                    }
                    return {band,correct,branded:data[0]===249&&data[1]===231&&data[2]===163};
                }""",rows)
                assert pixels=={'band':104,'correct':True,'branded':True},pixels
                import base64, io, zxingcpp
                from PIL import Image
                png=base64.b64decode(page.locator('#personal-invite-qr').get_attribute('src').split(',',1)[1])
                decoded=zxingcpp.read_barcode(Image.open(io.BytesIO(png)))
                assert decoded and decoded.text==url, 'Branded invitation QR must decode to its exact URL'
                expect(page.locator('a[download="shursh-invite.png"]')).to_have_count(0)
                assert 'max.ru/:share?text=' in page.get_by_role('link',name='MAX',exact=True).get_attribute('href')
                assert 't.me/share/url' in page.get_by_role('link',name='Telegram',exact=True).get_attribute('href')
                assert 'vk.com/share.php' in page.get_by_role('link',name='VK',exact=True).get_attribute('href')
                # Capture actual new UI; generated fixture link is not a real hosted invitation.
                output=OUTPUT/'friend-invite';output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(output/f'{engine}-mobile-qr.png'),animations='disabled')
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                page.set_viewport_size({'width':320,'height':780})
                page.wait_for_function("""()=>{const el=document.querySelector('.personal-invite-social');if(!el)return false;const r=[...el.children].map(c=>c.getBoundingClientRect());return r.length===5&&r.every(x=>Math.abs(x.top-r[0].top)<1)&&r.every(x=>x.left>=0&&x.right<=innerWidth+1&&x.height>=44)}""")
                check_copy_feedback(320)
                assert_invite_branding(page.locator('.personal-invite-social'),output/f'{engine}-friend-hover-320.png')
                page.screenshot(path=str(output/f'{engine}-320-qr.png'),animations='disabled')
                page.set_viewport_size({'width':1440,'height':900})
                assert_invite_branding(page.locator('.personal-invite-social'),output/f'{engine}-friend-hover-1440.png')
                page.screenshot(path=str(output/f'{engine}-desktop-qr.png'),animations='disabled')
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                guest=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844}).new_page()
                guest.goto(url)
                expect(guest.get_by_text('Александр приглашает тебя в Шурш!',exact=True)).to_be_visible()
                expect(guest.get_by_role('button',name='Создать аккаунт',exact=True)).to_be_visible()
                browser_login(guest,'other@example.test',landing='friend_invite')
                expect(guest.get_by_role('button',name='Принять заявку',exact=True)).to_be_visible()
                guest.get_by_role('button',name='Принять заявку',exact=True).click()
                expect(guest.get_by_text('Вы уже друзья',exact=True)).to_be_visible()
                assert urlsplit(guest.url).path==urlsplit(url).path

                # Disabling search must not force the owner to navigate to
                # profile settings before deliberately sharing a new link.
                page.keyboard.press('Escape')
                expect(page.locator('.modal')).to_have_count(0)
                call(owner,'PATCH','/api/profile/me',{'discoverable':False,'allow_friend_invites':False})
                assert call(application.test_client(),'GET','/api/friend-invites/'+urlsplit(url).path.split('/')[-1]).json['relationship']=='guest'
                page.set_viewport_size({'width':390,'height':844})
                page.get_by_role('button',name='Пригласить друга').click()
                expect(page.locator('#personal-invite-link')).to_be_visible()
                new_url=page.locator('#personal-invite-link').get_attribute('data-invite-url')
                assert new_url==url
                profile=call(owner,'GET','/api/profile/me').json['profile']
                assert profile['discoverable'] is False and profile['allow_friend_invites'] is False
                assert not call(other,'GET','/api/users/search?q=%40qrowner').json['users']
                landing=call(application.test_client(),'GET','/api/friend-invites/'+urlsplit(new_url).path.split('/')[-1]).json
                assert landing['relationship']=='guest'
                expect(page.locator('#personal-invite-qr')).to_be_visible()
                page.screenshot(path=str(output/f'{engine}-hidden-profile-qr.png'),animations='disabled')
            finally:browser.close()
    finally:
        call(owner,'DELETE','/api/friend-invites/me',{})
        call(owner,'PATCH','/api/profile/me',{'name':'Owner','handle':'','last_name':'','patronymic':'','show_full_name':False,'discoverable':True,'allow_friend_invites':False})
        call(other,'PATCH','/api/profile/me',{'name':'Other','handle':''})
        with db.transaction(write=True) as con:
            con.execute('DELETE FROM friendships WHERE user_low=? AND user_high=?',(aid,bid))


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_mobile_shared_sheets_header_actions_and_swipes(browser_https,engine):
    out=OUTPUT/'mobile-interactions';out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((320,568),(390,844),(760,844)):
                ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=True,
                    is_mobile=True,ignore_https_errors=True,reduced_motion='no-preference')
                page=ctx.new_page()
                page.goto(browser_https+'/');browser_login(page)
                page.wait_for_function("()=>ownerWarmupReady",timeout=15000)
                buttons=page.locator('.dashboard-welcome .btn-row .btn')
                expect(buttons).to_have_count(2)
                # Compare both buttons in one layout snapshot. Sequential protocol
                # calls can sample different frames of the shared page translation.
                page.wait_for_function("""()=>{
                    const main=document.querySelector('#page-view > main');
                    return main && main.getAnimations().every(a=>a.playState!=='running'&&a.playState!=='pending');
                }""")
                boxes=buttons.evaluate_all("""els=>els.map(el=>{
                    const r=el.getBoundingClientRect();
                    return {x:r.x,y:r.y,width:r.width,height:r.height};
                })""")
                assert len(boxes)==2 and abs(boxes[0]['y']-boxes[1]['y'])<=1 and boxes[0]['x']+boxes[0]['width']<=boxes[1]['x']+1,boxes
                assert all(b['height']>=43.9 for b in boxes),boxes # subpixel tolerance, CSS min-height remains 44px
                assert buttons.evaluate_all("els=>els.every(el=>getComputedStyle(el).transform==='none')")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                for selector in ('.dashboard-new-list','.santa-create-cta','header .header-bell'):
                    page.locator(selector).click()
                    dialog=page.locator('.modal')
                    expect(dialog).to_be_visible()
                    page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
                    rect=dialog.bounding_box()
                    assert abs(rect['x'])<=1 and abs(rect['width']-width)<=1 and abs(rect['y']+rect['height']-height)<=1,rect
                    assert rect['y']>=-1,rect
                    header=dialog.locator('.modal-fixed-header')
                    close=header.locator('.modal-close')
                    expect(close).to_be_visible()
                    h,b=header.bounding_box(),close.bounding_box()
                    assert b['width']>=43.9 and b['height']>=43.9 and abs((h['y']+h['height']/2)-(b['y']+b['height']/2))<=2,(h,b)
                    assert b['x']+b['width']<=h['x']+h['width'],(h,b)
                    area=dialog.locator('.modal-scroll-area')
                    before=header.bounding_box()
                    footer=dialog.locator('.modal-fixed-footer')
                    foot_before=footer.bounding_box() if footer.count() else None
                    area.evaluate("el=>el.scrollTop=el.scrollHeight")
                    assert abs(header.bounding_box()['y']-before['y'])<=1
                    if foot_before:
                        assert abs(footer.bounding_box()['y']-foot_before['y'])<=1
                    area.evaluate("el=>el.scrollTop=0")
                    page.screenshot(path=str(out/f"{engine}-{width}-{selector.split()[-1].replace('.','')}.png"),animations='disabled')
                    page.keyboard.press('Escape')
                    expect(dialog).to_have_count(0)
                # Shared shell height increases and settles; close is not a delayed display:none.
                result=page.evaluate("""async()=>{
                  modal({title:'Размер',content:'<div id="motion-content" style="height:30px"></div>'});
                  await new Promise(r=>setTimeout(r,350));
                  const dialog=document.querySelector('.modal'),before=dialog.getBoundingClientRect().height;
                  document.querySelector('#motion-content').style.height='150px';
                  const samples=[];const start=performance.now();
                  while(performance.now()-start<400){await new Promise(requestAnimationFrame);samples.push(dialog.getBoundingClientRect().height);}
                  const after=dialog.getBoundingClientRect().height;
                  closeModal();const closing=dialog.isConnected&&dialog.closest('[data-backdrop]').inert;
                  await new Promise(r=>setTimeout(r,330));
                  return {before,after,samples,closing,removed:!dialog.isConnected};
                }""")
                assert result['after']>result['before']+50 and result['closing'] and result['removed'],result
                assert any(result['before']+2<h<result['after']-2 for h in result['samples']),result
                # The compact top header and persistent bottom navigation keep
                # their geometry while scrolling; no obsolete collapsing tab strip.
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
                page.wait_for_function("()=>Math.abs(document.querySelector('.site-header').getBoundingClientRect().height-70)<2")
                metrics=page.evaluate("""async()=>{
                  document.body.style.minHeight='3000px';
                  const h=document.querySelector('.site-header'),n=document.querySelector('#mobile-nav .mobile-nav-bar');
                  const rect=e=>{const r=e.getBoundingClientRect();return [r.top,r.bottom,r.height]};
                  const before=[rect(h),rect(n),getComputedStyle(document.querySelector('#app')).paddingTop];
                  scrollTo({top:300,behavior:'instant'});await new Promise(r=>setTimeout(r,350));
                  return {before,after:[rect(h),rect(n),getComputedStyle(document.querySelector('#app')).paddingTop],y:scrollY};
                }""")
                assert metrics['before']==metrics['after'] and abs(metrics['y']-300)<2,metrics
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
                # Synthetic touch events use the real handler, not a direct nav call.
                def swipe(selector,dx,dy=0,x=width/2):
                    return page.evaluate("""([selector,dx,dy,x])=>{
                      const target=document.querySelector(selector);if(!target)throw Error(selector);
                      const y=160,id=5;
                      const touch=(a,b)=>({identifier:id,clientX:a,clientY:b,target});
                      let movePrevented=false;
                      for(const [name,active,changed] of [['touchstart',[touch(x,y)],[touch(x,y)]],['touchmove',[touch(x+dx,y+dy)],[touch(x+dx,y+dy)]],['touchend',[],[touch(x+dx,y+dy)]]]){
                       const e=new Event(name,{bubbles:true,cancelable:true});Object.defineProperties(e,{touches:{value:active},changedTouches:{value:changed}});target.dispatchEvent(e);
                       if(name==='touchmove')movePrevented=e.defaultPrevented;
                      }
                      return movePrevented;
                    }""",[selector,dx,dy,x])
                if engine=='chromium':
                    # CDP delivers genuine browser touch input on the mobile context.
                    point=page.locator('.dashboard-welcome p').bounding_box()
                    x=width*.78;y=round(point['y']+point['height']/2)
                    client=ctx.new_cdp_session(page)
                    client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                    for i in range(1,7):
                        client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x-i*width*.08,'y':y}]})
                    client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    client.detach()
                else:swipe('.dashboard-welcome p',-100)
                expect(page).to_have_url(re.compile(r'/lists$'))
                expect(page.locator('[data-wishlist-view="mine"]')).to_have_attribute('aria-selected','true')
                swipe('#wishlist-view-content',-100)
                expect(page.locator('[data-wishlist-view="friends"]')).to_have_attribute('aria-selected','true')
                swipe('#wishlist-view-content',100)
                expect(page.locator('[data-wishlist-view="mine"]')).to_have_attribute('aria-selected','true')
                assert not swipe('main h1',-90,110)
                expect(page).to_have_url(re.compile(r'/lists$'))
                assert not swipe('main h1',-100,0,10)
                expect(page).to_have_url(re.compile(r'/lists$'))
                assert not swipe('main h1',-10)
                expect(page).to_have_url(re.compile(r'/lists$'))
                assert swipe('main h1',-100)
                expect(page).to_have_url(re.compile(r'/santas$'))
                assert swipe('#santa-state-panel',-100)
                expect(page.locator('[data-santa-state="finished"]')).to_have_attribute('aria-selected','true')
                # Exercise a cached owner-tab transition in addition to guest routes.
                page.evaluate("notice('Только на странице Санты')")
                expect(page.locator('#toast-root .toast')).to_have_text('Только на странице Санты')
                # A genuine new touch resets the swipe compatibility-click guard.
                page.locator(':is(header .nav,#mobile-nav .mobile-nav-bar) a[data-nav="/lists"]:visible').tap()
                expect(page).to_have_url(re.compile(r'/lists$'))
                expect(page.locator('.toast')).to_have_count(0)
                page.evaluate("notice('Только на странице вишлистов')")
                page.go_back()
                expect(page).to_have_url(re.compile(r'/santas$'))
                expect(page.locator('.toast')).to_have_count(0)
                page.evaluate("notice('Не переносить вперёд')")
                page.go_forward()
                expect(page).to_have_url(re.compile(r'/lists$'))
                expect(page.locator('.toast')).to_have_count(0)
                ctx.close()
        finally:browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_mobile_toast_in_sheet_flow_and_lifecycle(browser_https,engine):
    """Bottom overlay preserves modal geometry, form hit targets, focus and lifetime."""
    out=OUTPUT/'mobile-toast';out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((320,568),(390,844),(760,844),(568,320)):
                ctx=browser.new_context(viewport={'width':width,'height':height},
                    has_touch=True,is_mobile=True,ignore_https_errors=True,reduced_motion='no-preference')
                page=ctx.new_page();page.goto(browser_https+'/')
                expect(page.locator('main h1').first).to_be_visible()
                page.evaluate("""()=>{
                  notice('Уведомление перед открытием');
                  modal({title:'Проверка',content:'<input id="toast-test-input" class="input" aria-label="Тест"><div style="height:1200px"></div>',
                         onSubmit:async()=>{throw new Error('Проверь данные')}});
                }""")
                dialog=page.locator('.modal')
                rail=dialog.locator('.modal-toast-rail')
                toast=rail.locator('.toast')
                expect(toast).to_have_text('Уведомление перед открытием')
                expect(page.locator('#toast-root .toast')).to_have_count(0)
                page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
                def geometry():
                    return page.evaluate("""()=>{
                      const d=document.querySelector('.modal'),rail=d.querySelector('.modal-toast-rail');
                      const rect=e=>{const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,height:r.height}};
                      const footer=d.querySelector('.modal-fixed-footer'),scroller=d.querySelector('.modal-scroll-area');
                      const before=rect(scroller);
                      const sheetBefore=rect(d);
                      rail.style.display='none';
                      const after=rect(scroller),sheetAfter=rect(d);
                      rail.style.removeProperty('display');
                      return {sheet:rect(d),rail:rect(rail),header:rect(d.querySelector('.modal-fixed-header')),
                        body:rect(scroller),footer:rect(footer),toast:rect(rail.querySelector('.toast')),
                        scroll:scroller.scrollHeight>scroller.clientHeight,position:getComputedStyle(rail).position,
                        passThrough:getComputedStyle(rail).pointerEvents==='none',
                        stable:JSON.stringify(before)===JSON.stringify(after)&&JSON.stringify(sheetBefore)===JSON.stringify(sheetAfter),
                        width:innerWidth,height:innerHeight};
                    }""")
                def assert_geometry(g):
                    assert g['position']=='absolute' and g['scroll'] and g['stable'] and g['passThrough'],g
                    assert g['header']['bottom']<=g['rail']['top']+1,g
                    assert g['rail']['bottom']<=g['footer']['top']+1,g
                    assert g['body']['bottom']<=g['footer']['top']+1,g
                    assert g['footer']['bottom']<=g['height']+1,g
                    assert g['body']['height']>0 and g['rail']['height']>0,g
                    assert g['toast']['left']>=-1 and g['toast']['right']<=g['width']+1,g
                assert_geometry(geometry())
                field=dialog.locator('#toast-test-input');field.fill('Сохрани текст')
                page.evaluate("notice('Новое сообщение')")
                expect(toast).to_have_text('Новое сообщение')
                expect(field).to_be_focused();expect(field).to_have_value('Сохрани текст')
                expect(page.locator('.toast')).to_have_count(1)
                dialog.locator('.modal-fixed-footer button[type=submit]').click()
                expect(toast).to_have_text('Проверь данные')
                expect(toast).to_have_attribute('role','alert')
                expect(toast).to_have_class(re.compile(r'\berror\b'))
                page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
                assert_geometry(geometry())
                page.screenshot(path=str(out/f'{engine}-{width}x{height}-error.png'),animations='disabled')
                page.evaluate("notice('Длинное сообщение '.repeat(45))")
                page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
                assert_geometry(geometry())
                assert rail.evaluate("el=>el.scrollHeight>el.clientHeight")
                # Both breakpoints keep feedback inside the same modal and timer.
                # Isolate breakpoint timing from the long-message screenshot.
                page.evaluate("notice('Перенос уведомления');window.savedToast=document.querySelector('.toast');window.toastStarted=performance.now()")
                page.set_viewport_size({'width':900,'height':844})
                page.wait_for_function("()=>!matchMedia('(max-width:760px)').matches",timeout=2000)
                expect(page.locator('#toast-root .toast')).to_have_count(0)
                expect(toast).to_have_count(1)
                assert page.evaluate("savedToast===document.querySelector('.modal-toast-rail .toast')")
                page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
                assert_geometry(geometry())
                page.screenshot(path=str(out/f'{engine}-desktop-modal.png'),animations='disabled')
                page.set_viewport_size({'width':width,'height':height})
                page.wait_for_function("()=>matchMedia('(max-width:760px)').matches",timeout=2000)
                expect(toast).to_have_count(1)
                assert page.evaluate("savedToast===document.querySelector('.modal-toast-rail .toast')")
                # Replace the sheet (and then close it); never duplicate or lose feedback.
                page.evaluate("modal({title:'Следующая модалка',content:'<p>Новое содержимое</p>'})")
                expect(toast).to_have_count(1)
                assert page.evaluate("savedToast===document.querySelector('.modal-toast-rail .toast')")
                # Moving through both breakpoints and replacing the dialog must
                # not restart the notification's original 4.5-second lifetime.
                expect(toast).to_have_count(0,timeout=5500)
                elapsed=page.evaluate("performance.now()-toastStarted")
                assert 4300<=elapsed<=5400,elapsed
                page.evaluate("notice('Готово')")
                expect(toast).to_have_text('Готово')
                page.keyboard.press('Escape');expect(dialog).to_have_count(0)
                expect(page.locator('#toast-root .toast')).to_have_text('Готово')
                expect(page.locator('.toast')).to_have_count(1)
                expect(page.locator('.toast')).to_have_count(0,timeout=6500)
                ctx.close()
        finally:browser.close()

@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_toast_route_scope_and_page_flow(browser_https,engine):
    out=OUTPUT/'route-toast';out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((390,844),(1280,800)):
                ctx=browser.new_context(viewport={'width':width,'height':height},
                    ignore_https_errors=True,reduced_motion='reduce')
                page=ctx.new_page();page.goto(browser_https+'/')
                expect(page.locator('main h1').first).to_be_visible()
                page.evaluate("document.fonts.ready")
                page.evaluate("""()=>{window.toastPageGeometry=()=>{const r=document.querySelector('main').getBoundingClientRect();return [r.x,r.y,r.width,r.height,document.documentElement.scrollHeight,scrollY]};window.toastBefore=toastPageGeometry();notice('Сохранено на этой странице')}""")
                toast=page.locator('#toast-root .toast')
                expect(toast).to_be_visible()
                assert toast.evaluate("""el=>{
                    const root=el.parentElement,r=el.getBoundingClientRect();
                    const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
                    const cookie=document.querySelector('.cookie-notice')?.getBoundingClientRect();
                    const bottomOK=cookie?.height?r.bottom<=cookie.top+1&&cookie.top-r.bottom<=48:
                      innerHeight-r.bottom>=0&&innerHeight-r.bottom<=30+(document.querySelector('#mobile-nav .mobile-nav-bar')?.getBoundingClientRect().height||0);
                    return root.parentElement===document.body&&getComputedStyle(root).position==='fixed'&&
                      innerWidth-r.right>=0&&innerWidth-r.right<=30&&bottomOK&&
                      !root.contains(hit)&&JSON.stringify(toastBefore)===JSON.stringify(toastPageGeometry());
                }""")
                page.screenshot(path=str(out/f'{engine}-{width}-page.png'),animations='disabled')
                page.evaluate("nav('/toast-scope-test')")
                expect(page.locator('.toast')).to_have_count(0)
                expect(page.locator('main h1').first).to_be_visible()
                page.evaluate("notice('Сообщение другого маршрута')")
                page.go_back()
                expect(page.locator('.toast')).to_have_count(0)
                expect(page.locator('main h1').first).to_be_visible()
                page.evaluate("""()=>{
                    modal({title:'Ошибка',content:'<input aria-label="Поле">',onSubmit:async()=>{throw new Error('Проверь данные')}});
                }""")
                dialog=page.locator('.modal')
                dialog.locator('button[type=submit]').click()
                expect(dialog.locator('.modal-toast-rail .toast')).to_have_attribute('role','alert')
                expect(page.locator('#toast-root .toast')).to_have_count(0)
                page.screenshot(path=str(out/f'{engine}-{width}-modal-error.png'),animations='disabled')
                page.keyboard.press('Escape')
                expect(dialog).to_have_count(0)
                expect(page.locator('.toast')).to_have_count(0)
                page.evaluate("""()=>{
                    modal({title:'Отложенная ошибка',content:'<p>Проверка</p>',onSubmit:()=>new Promise((_,reject)=>{window.rejectToastTest=reject})});
                }""")
                dialog.locator('button[type=submit]').click()
                page.evaluate("nav('/toast-scope-test');rejectToastTest(new Error('Устаревшая ошибка'))")
                expect(dialog).to_have_count(0)
                expect(page.locator('main h1').first).to_be_visible()
                expect(page.locator('.toast')).to_have_count(0)
                page.evaluate("nav('/');notice('Новый маршрут готов')")
                expect(toast).to_have_text('Новый маршрут готов')
                ctx.close()
        finally:browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine', ['chromium','webkit'])
def test_landing_crayon_art_responsive_motion_and_decoding(browser_https, engine):
    """Real guest shell, approved assets, two engines and six responsive widths."""
    from app import UI_VERSION, LANDING_ART_ASSETS
    expected = {Path(asset).stem for asset in LANDING_ART_ASSETS}
    with sync_playwright() as play:
        browser = getattr(play,engine).launch(headless=True)
        try:
            for width in (320,375,390,768,1024,1440):
                context = browser.new_context(viewport={'width':width,'height':900},
                    is_mobile=width<=390, has_touch=width<=390, ignore_https_errors=True,
                    reduced_motion='no-preference')
                try:
                    page = context.new_page()
                    errors = []
                    failures = []
                    page.on('pageerror', lambda err: errors.append(str(err)))
                    page.on('requestfailed', lambda req: failures.append(req.url) if '/art/crayon/' in req.url else None)
                    page.on('response', lambda res: failures.append(res.url) if '/art/crayon/' in res.url and res.status not in (200,304) else None)
                    page.goto(browser_https+'/', wait_until='domcontentloaded')
                    expect(page.locator('.hero-copy h1')).to_contain_text('Подарки, о которых',timeout=10000)
                    # The cookie acknowledgment is independently covered by the
                    # existing cookie tests. Dismiss it for clean visual evidence.
                    notice = page.locator('.cookie-notice button')
                    expect(notice).to_be_visible()
                    notice.click()
                    expect(page.locator('.cookie-notice')).to_have_count(0)
                    page.evaluate("()=>document.fonts.ready")
                    expect(page.locator('img[data-art]')).to_have_count(12)
                    assert set(page.locator('img[data-art]').evaluate_all('(imgs)=>imgs.map(i=>i.dataset.art)')) == expected
                    # Hero layers are eagerly requested and move continuously.
                    # Do not use an actionability check on an animated element.
                    # Scroll only the static lazy illustrations; preserve native lazy loading.
                    for image in page.locator('img[data-art][loading="lazy"]').all():
                        image.evaluate("(img)=>img.scrollIntoView({block:'center',behavior:'instant'})")
                        image.evaluate("""img=>Promise.race([
                            img.decode(),new Promise((_,reject)=>setTimeout(
                                ()=>reject(Error('WebP decode timeout: '+img.dataset.art)),8000))
                        ])""")
                    page.evaluate("""()=>Promise.race([
                        Promise.all([...document.querySelectorAll('.hero-stage img')].map(img=>img.decode())),
                        new Promise((_,reject)=>setTimeout(()=>reject(Error('Hero WebP decode timeout')),8000))
                    ])""")
                    page.evaluate("scrollTo({top:0,behavior:'instant'})")
                    metrics = page.evaluate("""() => {
                      const imgs=[...document.querySelectorAll('img[data-art]')];
                      const a=imgs.map(i=>{
                        const c=document.createElement('canvas');c.width=i.naturalWidth;c.height=i.naturalHeight;
                        const ctx=c.getContext('2d');ctx.drawImage(i,0,0);
                        const pixels=ctx.getImageData(0,0,c.width,c.height).data;
                        let transparent=false,opaque=false;
                        for(let p=3;p<pixels.length;p+=4){transparent||=pixels[p]===0;opaque||=pixels[p]>240;if(transparent&&opaque)break;}
                        return {name:i.dataset.art,src:new URL(i.src).pathname,valid:i.complete&&i.naturalWidth===Number(i.getAttribute('width'))&&i.naturalHeight===Number(i.getAttribute('height')),transparent,opaque};
                      });
                      return {images:a,overflow:document.documentElement.scrollWidth-innerWidth,
                        layers:document.querySelectorAll('.hero-stage > img').length,
                        labels:document.querySelectorAll('.hero-visual > .tiny-bubble').length,
                        svgArt:document.querySelectorAll('.hero-stage svg,.step-art svg,.mock-art svg,.santa-art svg,.privacy-illustration svg').length};
                    }""")
                    # Bounding-box visibility: a heading clipped by its overflow
                    # ancestor can still pass Playwright's to_be_visible assertion.
                    showcase = page.evaluate("""() => {
                      const card=document.querySelector('.showcase');
                      const box=card.getBoundingClientRect();
                      const copy=card.querySelector('.showcase-copy').getBoundingClientRect();
                      const mock=card.querySelector('.showcase-mock').getBoundingClientRect();
                      const pieces=[...card.querySelectorAll('.showcase-copy .section-label,.showcase-copy h2,.showcase-copy p,.showcase-copy button,.showcase-mock')];
                      return {scrollTop:card.scrollTop,scrollLeft:card.scrollLeft,overflow:getComputedStyle(card).overflowY,contained:pieces.every(el=>{
                        const r=el.getBoundingClientRect();
                        return r.width>0&&r.height>0&&r.top>=box.top-1&&r.bottom<=box.bottom+1&&r.left>=box.left-1&&r.right<=box.right+1;
                      }),ordered:mock.top>=copy.bottom-1,gap:box.bottom-mock.bottom};
                    }""")
                    assert showcase['scrollTop']==0 and showcase['scrollLeft']==0 and showcase['overflow']=='clip', (engine,width,showcase)
                    assert showcase['contained'], (engine,width,showcase)
                    if width<=760:
                        assert showcase['ordered'] and 0<=showcase['gap']<=60, (engine,width,showcase)
                    # Decorative U+2733 previously rendered as a green system
                    # emoji on iOS. Geometry, not font fallback, must paint all
                    # three sites, including the large final CTA decoration.
                    ornaments = page.evaluate("""() => {
                      const selectors=[['.bubble-gift','::before'],
                        ['.marquee-inner span','::before'],['.final-cta','::after']];
                      return selectors.flatMap(([selector,pseudo])=>
                        [...document.querySelectorAll(selector)].map(el=>{
                          const s=getComputedStyle(el,pseudo);
                          const visible=el.getClientRects().length>0;
                          return {selector,visible,content:s.content,clip:s.clipPath,
                            background:s.backgroundColor,color:s.color,
                            width:parseFloat(s.width),height:parseFloat(s.height),
                            position:s.position,pointerEvents:s.pointerEvents};
                        }));
                    }""")
                    assert len(ornaments)==6, (engine,width,ornaments)
                    for mark in ornaments:
                        assert mark['content'] in ('""',"''"), (engine,width,mark)
                        assert mark['clip'].startswith('polygon('), (engine,width,mark)
                        assert mark['background']==mark['color'], (engine,width,mark)
                        assert mark['pointerEvents']=='none', (engine,width,mark)
                        if mark['visible']:
                            assert mark['width']>0 and abs(mark['width']-mark['height'])<1, (engine,width,mark)
                        if mark['selector']=='.final-cta':
                            assert mark['position']=='absolute', (engine,width,mark)
                    # The large background ornament must not intercept the CTA.
                    page.locator('.final-cta button').click(trial=True)
                    page.evaluate("scrollTo({top:0,behavior:'instant'})")
                    assert metrics['overflow']<=2, (engine,width,metrics)
                    assert metrics['layers']==4 and metrics['labels']==2 and metrics['svgArt']==0
                    for item in metrics['images']:
                        assert item['valid'] and item['transparent'] and item['opaque'], item
                        assert item['src']==f"/ui/{UI_VERSION}/art/crayon/{item['name']}.webp"
                    motion = page.evaluate("""async () => {
                      const layers=[...document.querySelectorAll('.hero-stage img')];
                      const moving=layers.filter(i=>i.matches('.float-one,.float-two,.wobble'));
                      const animations=moving.map(i=>i.getAnimations()[0]);
                      if(animations.some(a=>!a))return {moving:0,clear:false};
                      for(const a of animations)a.pause();
                      await Promise.all(animations.map(a=>a.ready));
                      const bubbles=[...document.querySelectorAll('.hero-visual .tiny-bubble')];
                      const overlaps=(a,b)=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>0.5&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>0.5;
                      const transforms=[];let clear=true;
                      for(const phase of [0,.25,.5,.75,1]){
                        for(const a of animations){const t=a.effect.getTiming();a.currentTime=Number(t.delay)+Number(t.duration)*phase;}
                        transforms.push(moving.map(i=>getComputedStyle(i).transform));
                        for(const i of layers)for(const b of bubbles)if(overlaps(i.getBoundingClientRect(),b.getBoundingClientRect()))clear=false;
                      }
                      const changed=moving.map((_,i)=>new Set(transforms.map(t=>t[i])).size>1);
                      for(const a of animations)a.play();
                      return {moving:moving.length,changed,clear};
                    }""")
                    assert motion['moving']==3 and all(motion['changed']) and motion['clear'], (engine,width,motion)
                    page.emulate_media(reduced_motion='reduce')
                    page.wait_for_function("()=>[...document.querySelectorAll('.hero-stage img')].every(i=>getComputedStyle(i).animationName==='none')")
                    assert not errors and not failures, (engine,width,errors,failures)
                    folder=OUTPUT/'landing-crayon'
                    folder.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(folder/f'{engine}-{width}-full.png'),full_page=True)
                    page.locator('.hero-visual').screenshot(path=str(folder/f'{engine}-{width}-hero.png'))
                    page.locator('.final-cta').screenshot(path=str(folder/f'{engine}-{width}-cta.png'))
                finally:
                    context.close()
        finally:
            browser.close()

@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_service_crayon_covers_footer_and_circular_gift_gallery(browser_https,engine):
    """Exercise the real shared renderers without any mutation of hosted data."""
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width in (320,390,1280):
                ctx=browser.new_context(viewport={'width':width,'height':844},has_touch=width<760,
                    is_mobile=width<760,ignore_https_errors=True,reduced_motion='reduce')
                page=ctx.new_page()
                try:
                    page.goto(browser_https+'/')
                    expect(page.locator('main h1').first).to_be_visible()
                    data=page.evaluate("""()=>{
                      const lists=Array.from({length:150},(_,i)=>1+i*10).map(id=>({id,title:'Список '+id,theme:'mint',occasion:'Просто так',wish_count:0}));
                      const map=assignWishlistCovers(lists);
                      const again=assignWishlistCovers([...lists].reverse());
                      const node=document.createElement('div');
                      node.innerHTML=lists.map(l=>listCard(l,map)).join('');
                      const slots=[...node.querySelectorAll('[data-cover-variant]')].map(x=>x.dataset.coverVariant);
                      const srcs=[...node.querySelectorAll('.wishlist-cover-art')].map(x=>[...x.querySelectorAll('img')].map(i=>i.getAttribute('src')).join('|'));
                      const f=document.querySelector('.footer'),c=f.querySelector('.footer-credit');
                      const fr=f.getBoundingClientRect(),cr=c.getBoundingClientRect();
                      return {unique:new Set(slots).size,art:new Set(srcs).size,stable:lists.every(l=>map.get(wishlistCoverKey(l))===again.get(wishlistCoverKey(l))),
                        right:Math.abs(fr.right-cr.right),align:getComputedStyle(c).textAlign};
                    }""")
                    assert data['unique']==150 and data['art']==150 and data['stable'],data
                    themed=page.evaluate("""async()=>{
                      // Independent semantic allowlist: do not derive the oracle
                      // from the implementation's own pools.
                      const allowed={
                        'День рождения':['step-gift','hero-gift'],
                        'Годовщина':['privacy','step-share','hero-mail'],
                        'Новоселье':['cup','step-gift','hero-gift'],
                        'Свадьба':['step-share','privacy','hero-mail','hero-gift'],
                        'Новый год':['santa','hero-gift','step-gift'],
                        'Просто так':['camera','ticket','cup','step-list','step-gift','hero-gift','step-share','hero-mail','hero-mascot','privacy'],
                        'Другое':['step-share','camera','hero-mascot','hero-mail','cup','ticket','step-list','step-gift','hero-gift','privacy']
                      };
                      const primary={'Новый год':['santa'],'Новоселье':['cup'],'Свадьба':['step-share','privacy','hero-mail']};
                      const occasions=Object.keys(allowed);
                      const lists=occasions.flatMap((occasion,i)=>Array.from({length:20},(_,j)=>({id:2000+i*100+j,occasion})));
                      const map=assignWishlistCovers(lists);
                      const again=assignWishlistCovers([...lists].reverse());
                      const node=document.createElement('div');
                      node.innerHTML=lists.map(l=>wishlistCover(l,map)).join('');
                      const cards=[...node.children];
                      const names=cards.map(c=>[...c.querySelectorAll('img')].map(img=>img.dataset.serviceArt));
                      const variants=names.map(a=>a.join('|'));
                      const images=[...new Map([...node.querySelectorAll('img')].map(i=>[i.src,i])).values()];
                      await Promise.all(images.map(i=>{i.loading='eager';return i.decode()}));
                      const fallback=['','Unknown','__proto__','constructor',null].every(occasion=>
                        wishlistCoverParts({occasion},50).every(name=>allowed['Другое'].includes(name)));
                      return {pools:occasions.length,unique:new Set(variants).size,stable:lists.every(l=>map.get(wishlistCoverKey(l))===again.get(wishlistCoverKey(l))),
                        thematic:lists.every((l,i)=>names[i].every(name=>allowed[l.occasion].includes(name))&&(primary[l.occasion]||allowed[l.occasion]).includes(names[i][0])),
                        fallback,trimmed:wishlistCoverParts({occasion:' День рождения '},0)[0]==='step-gift',
                        decoded:images.every(i=>i.naturalWidth>0&&i.naturalHeight>0)};
                    }""")
                    assert themed=={'pools':7,'unique':140,'stable':True,'thematic':True,'fallback':True,'trimmed':True,'decoded':True},themed
                    order=page.evaluate("""async()=>{
                      const l={id:98765,occasion:'День рождения'},slot=2;
                      const host=document.createElement('div');host.className='list-cover';
                      host.style.cssText='position:fixed;left:0;top:0;width:280px;height:150px;visibility:hidden';
                      host.innerHTML=wishlistCover(l,new Map([[wishlistCoverKey(l),slot]]));
                      document.body.append(host);
                      try{
                        const art=host.firstElementChild,big=art.firstElementChild,small=art.querySelector('.cover-companions img');
                        if(!small)return false;
                        const a=big.getBoundingClientRect(),b=small.getBoundingClientRect();
                        return art.classList.contains('wishlist-cover-gifts-reversed')&&a.width>b.width&&a.left+a.width/2>b.left+b.width/2;
                      }finally{host.remove();}
                    }""")
                    assert order
                    assert data['right']<=2 and data['align']=='right',data
                    page.evaluate("contactDeveloperModal()")
                    expect(page.locator('.modal')).not_to_contain_text('кабинет')
                    expect(page.locator('.modal-fixed-header .modal-close')).to_be_visible()
                    expect(page.locator('.modal-fixed-footer [type=submit]')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(page.locator('.modal')).to_have_count(0)
                    page.evaluate("loginModal()")
                    expect(page.locator('[name=remember]')).to_be_checked()
                    page.locator('label.shursh-checkbox').filter(has=page.locator('[name=remember]')).click()
                    expect(page.locator('[name=remember]')).not_to_be_checked()
                    page.keyboard.press('Escape')
                    expect(page.locator('.modal')).to_have_count(0)
                    page.evaluate("loginModal()")
                    expect(page.locator('[name=remember]')).to_be_checked()
                    page.keyboard.press('Escape')
                    expect(page.locator('.modal')).to_have_count(0)
                    page.evaluate("modal({title:'Дата обмена',content:field('Дата обмена','exchange_date','','date','2027-02-12',true)})")
                    expect(page.locator('input[type=date]')).to_have_attribute('aria-hidden','true')
                    page.locator('.ui-calendar-trigger').click()
                    expect(page.locator('.ui-calendar-popover')).to_be_visible()
                    assert page.locator('.ui-calendar-popover').evaluate("el=>{const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1}")
                    page.locator('.ui-calendar-popover [data-date="2027-02-15"]').click()
                    expect(page.locator('input[type=date]')).to_have_value('2027-02-15')
                    expect(page.locator('.ui-calendar-popover')).to_have_count(0)
                    page.keyboard.press('Escape')
                    expect(page.locator('.modal')).to_have_count(0)
                    # Load the real versioned WebP resources via the shared service
                    # renderer and verify decoding, rather than only inspecting URLs.
                    decoded=page.evaluate("""async()=>{
                      const names=['step-gift','camera','cup','ticket','step-list','step-share','hero-gift','hero-mail','hero-mascot','privacy','santa'];
                      return await Promise.all(names.map(async name=>{
                        const holder=document.createElement('div');
                        holder.innerHTML=serviceArt(name);
                        const img=holder.firstElementChild;
                        img.loading='eager';
                        await img.decode();
                        return img.naturalWidth>0&&img.naturalHeight>0;
                      }));
                    }""")
                    assert len(decoded)==11 and all(decoded)
                    page.evaluate("""()=>{
                      activeGameContext={own:[{id:1,title:'Первый',description:'Первое описание'},
                        {id:2,title:'Второй',description:'Длинное описание '.repeat(150),image_data:'data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="400"><rect width="80" height="400" fill="purple"/></svg>')},{id:3,title:'Третий'}],
                        recipient:[{id:4,title:'Только получатель'},{id:5,title:'Другой подарок'}]};
                      showGameWishDetails({dataset:{source:'own',id:'1'}});
                    }""")
                    dialog=page.locator('.gift-details-modal')
                    expect(dialog).to_have_attribute('aria-label','Первый')
                    expect(dialog.locator('.gift-gallery-peek')).to_have_count(2)
                    expect(dialog.locator('.gift-gallery-count')).to_have_text('1 / 3')
                    expect(dialog.locator('.gift-gallery-prev')).to_have_attribute('aria-label','Предыдущий подарок: Третий')
                    expect(dialog.locator('.gift-gallery-next')).to_have_attribute('aria-label','Следующий подарок: Второй')
                    geometry=dialog.locator('.gift-gallery').evaluate("""el=>{
                      const a=el.querySelector('.gift-gallery-prev').getBoundingClientRect(),
                        b=el.querySelector('.gift-dialog-media').getBoundingClientRect(),
                        c=el.querySelector('.gift-gallery-next').getBoundingClientRect();
                      const left=el.querySelector('.gift-gallery-prev .gift-gallery-preview-art').getBoundingClientRect(),
                        right=el.querySelector('.gift-gallery-next .gift-gallery-preview-art').getBoundingClientRect();
                      return {ordered:a.right<=b.left+1&&b.right<=c.left+1,peeks:a.width>=44&&c.width>=44,
                        sameSize:Math.abs(left.width-b.width)<=1&&Math.abs(right.width-b.width)<=1&&Math.abs(left.height-b.height)<=1&&Math.abs(right.height-b.height)<=1,
                        overlap:left.right>b.left&&right.left<b.right,
                        hit:[a,b,c].every((r,i)=>document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest(['.gift-gallery-prev','.gift-dialog-media','.gift-gallery-next'][i])),
                        dark:getComputedStyle(el.querySelector('.gift-gallery-preview-art')).filter,
                        overflow:el.scrollWidth-el.clientWidth};
                    }""")
                    assert geometry['ordered'] and geometry['peeks'] and geometry['sameSize'] and geometry['overlap'] and geometry['hit'] and geometry['dark']=='none' and geometry['overflow']<=2,geometry
                    def deck_size():
                        return dialog.evaluate("""el=>[el.offsetWidth,el.offsetHeight,el.querySelector('.gift-dialog-media').offsetWidth,el.querySelector('.gift-dialog-media').offsetHeight]""")
                    initial_size=deck_size()
                    page.evaluate("""()=>{window.galleryStableSelectors=['.gift-gallery','.gift-gallery-prev','.gift-gallery-next','.gift-dialog-media','.gift-gallery-count','.gift-dialog-copy','.gift-dialog-edit','.gift-dialog-price','.modal-fixed-header','.modal-fixed-footer'];
                      window.galleryStable=window.galleryStableSelectors.map(s=>document.querySelector('.gift-details-modal '+s));}""")
                    dialog.locator('.gift-gallery-prev').click()
                    expect(dialog).to_have_attribute('aria-label','Третий')
                    dialog.locator('.gift-gallery-next').click()
                    expect(dialog).to_have_attribute('aria-label','Первый')
                    page.evaluate("window.adjacentGiftImage=document.querySelector('.gift-gallery-next .gift-dialog-image')")
                    page.keyboard.press('ArrowRight')
                    expect(dialog).to_have_attribute('aria-label','Второй')
                    assert page.evaluate("window.adjacentGiftImage===document.querySelector('.gift-dialog-media .gift-dialog-image')")
                    assert page.evaluate("window.galleryStable.every((n,i)=>n&&n===document.querySelector('.gift-details-modal '+window.galleryStableSelectors[i]))")
                    assert deck_size()==initial_size
                    page.evaluate("""()=>{
                      const target=document.querySelector('.gift-gallery .gift-dialog-media');
                      const t=(x)=>({identifier:1,clientX:x,clientY:150,target});
                      for(const [name,active,changed] of [['touchstart',[t(150)],[t(150)]],['touchend',[],[t(60)]]]){
                        const e=new Event(name,{bubbles:true});Object.defineProperties(e,{touches:{value:active},changedTouches:{value:changed}});target.dispatchEvent(e);
                      }
                    }""")
                    expect(dialog).to_have_attribute('aria-label','Третий')
                    expect(dialog.locator('.gift-dialog-edit')).to_have_attribute('data-id','3')
                    assert deck_size()==initial_size
                    if width>=760:
                        media=dialog.locator('.gift-dialog-media').bounding_box()
                        x=media['x']+media['width']/2;y=media['y']+media['height']/2
                        page.mouse.move(x+50,y);page.mouse.down();page.mouse.move(x-55,y,steps=8);page.mouse.up()
                        expect(dialog).to_have_attribute('aria-label','Первый')
                        assert deck_size()==initial_size
                        page.keyboard.press('ArrowLeft')
                        expect(dialog).to_have_attribute('aria-label','Третий')
                    dialog.locator('.gift-dialog-edit').focus()
                    page.keyboard.press('ArrowRight')
                    expect(dialog).to_have_attribute('aria-label','Первый')
                    expect(dialog).to_be_focused()
                    page.keyboard.press('ArrowLeft')
                    expect(dialog).to_have_attribute('aria-label','Третий')
                    for image in dialog.locator('img').all():
                        image.evaluate("(img)=>{img.loading='eager';return img.decode()}")
                    folder=OUTPUT/'service-crayon-gallery';folder.mkdir(parents=True,exist_ok=True)
                    dialog.screenshot(path=str(folder/f'{engine}-{width}-gallery.png'))
                    page.keyboard.press('Escape');expect(dialog).to_have_count(0)
                    page.evaluate("showGameWishDetails({dataset:{source:'recipient',id:'4'}})")
                    expect(dialog).to_have_attribute('aria-label','Только получатель')
                    expect(dialog.locator('.gift-dialog-edit')).to_have_count(0)
                    dialog.locator('.gift-gallery-prev').click()
                    expect(dialog).to_have_attribute('aria-label','Другой подарок')
                    expect(dialog.locator('.gift-gallery-count')).to_have_text('2 / 2')
                    page.keyboard.press('Escape');expect(dialog).to_have_count(0)
                    page.evaluate("activeGameContext.own=[{id:1,title:'Один'}];showGameWishDetails({dataset:{source:'own',id:'1'}})")
                    expect(dialog.locator('.gift-gallery')).to_have_count(0)
                    expect(dialog.locator('.gift-dialog-fallback img.service-art')).to_be_visible()
                finally:ctx.close()
        finally:browser.close()


@pytest.mark.browser
def test_mobile_cookie_notice_never_overlays_owner_tabs(browser_https):
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as play:
        for engine in ("chromium", "webkit"):
            browser = getattr(play, engine).launch(headless=True)
            try:
                for width in (320, 390, 760):
                    context = browser.new_context(viewport={"width":width,"height":640},
                        ignore_https_errors=True, reduced_motion="reduce", has_touch=True)
                    try:
                        page = context.new_page()
                        page.goto(browser_https + "/", wait_until="domcontentloaded")
                        notice = page.locator(".cookie-notice")
                        expect(notice).to_be_visible()
                        browser_login(page)
                        expect(page.locator(".dashboard-page")).to_be_visible()
                        for path, heading, selector in ROUTES:
                            page.evaluate("(path)=>nav(path)", path)
                            expect(page.locator("#page-view main h1").first).to_contain_text(heading)
                            expect(page.locator("#page-view")).not_to_have_attribute("aria-busy","true")
                            expect(notice).to_have_count(1)
                            assert notice.evaluate("""el=>{
                                const r=el.getBoundingClientRect();
                                return getComputedStyle(el).position==='fixed' && innerHeight-r.bottom>=0 && innerHeight-r.bottom<=24+(document.querySelector('#mobile-nav .mobile-nav-bar')?.getBoundingClientRect().height||0);
                            }"""),(engine,width,path)
                        notice.locator("button").click()
                        expect(notice).to_have_count(0)
                        page.reload(wait_until="domcontentloaded")
                        expect(page.locator("#page-view main h1").first).to_be_visible()
                        expect(notice).to_have_count(0)
                    finally:
                        context.close()
            finally:
                browser.close()


@pytest.mark.browser
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_cookie_notice_nested_routes_dialogs_and_keyboard_viewport(browser_https, application, engine):
    """Keep consent unacknowledged; test real renderers and pointer hit targets.
    Viewport resize models available keyboard space, not a native OS keyboard.
    """
    from test_cloud import login, call, make_list, IDS
    from uuid import uuid4

    owner = login(application)
    lid, wid, key = make_list(owner)
    eid = call(owner, 'POST', '/api/santas',
               {'title': 'Cookie audit ' + uuid4().hex[:8]}, 201).json['id']
    invite = call(owner, 'GET', f'/api/santas/{eid}').json['event']['invite_key']
    out = OUTPUT / 'cookie-interactions'
    out.mkdir(parents=True, exist_ok=True)
    report = []

    def hit(locator):
        locator.scroll_into_view_if_needed()
        result = locator.evaluate("""el => {
          const r=el.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
          const target=document.elementFromPoint(x,y);
          return {hit:!!target&&(target===el||el.contains(target)),
                  cookie:!!target?.closest('.cookie-notice'),
                  inViewport:x>=0&&x<innerWidth&&y>=0&&y<innerHeight};
        }""")
        assert result['inViewport'] and result['hit'] and not result['cookie'], result
        locator.click(trial=True)

    def page_gate(page):
        notice = page.locator('.cookie-notice')
        expect(notice).to_have_count(1)
        expect(notice).to_be_visible()
        page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        assert notice.evaluate("""el => {
          const r=el.getBoundingClientRect(),view=document.querySelector('#page-view');
          const before=[view.offsetTop,view.offsetHeight,document.documentElement.scrollHeight];
          el.style.display='none';
          const after=[view.offsetTop,view.offsetHeight,document.documentElement.scrollHeight];
          el.style.removeProperty('display');
          return getComputedStyle(el).position==='fixed' && innerHeight-r.bottom>=0 &&
            innerHeight-r.bottom<=24+(document.querySelector('#mobile-nav .mobile-nav-bar')?.getBoundingClientRect().height||0) && JSON.stringify(before)===JSON.stringify(after);
        }""")
        assert page.evaluate("localStorage.getItem('shursh-cookie-notice-v1')!=='yes'")

    def dialog_gate(page, label, width, height):
        dialog = page.locator('.modal')
        expect(dialog).to_be_visible()
        expect(page.locator('.cookie-notice')).to_have_count(1)
        expect(page.locator('.cookie-notice')).to_be_hidden()
        page.wait_for_function("()=>document.querySelector('.modal')?.getAnimations().length===0")
        close = dialog.locator('.modal-close').first
        hit(close)
        fields = dialog.locator('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=date]):not([readonly]):not([disabled]):visible, textarea:not([readonly]):not([disabled]):visible')
        editable = bool(fields.count())
        if editable:
            field = fields.first
            hit(field)
            field.click()
            expect(field).to_be_focused()
            value = field.input_value()
            page.set_viewport_size({'width':width,'height':max(320, height-300)})
            expect(field).to_be_focused()
            expect(field).to_have_value(value)
            hit(field)
            expect(field).to_be_focused()
            hit(close)
            footer = dialog.locator('.modal-fixed-footer button:not([disabled]):visible')
            if footer.count():
                hit(footer.last)
            page.screenshot(path=str(out/f'{engine}-{width}-{label}-reduced.png'), animations='disabled')
            page.set_viewport_size({'width':width,'height':height})
            expect(field).to_be_focused()
            expect(field).to_have_value(value)
        else:
            page.set_viewport_size({'width':width,'height':max(320,height-300)})
            hit(close)
            page.set_viewport_size({'width':width,'height':height})
        hit(close)
        close.click()
        expect(dialog).to_have_count(0)
        page_gate(page)
        report.append({'width':width,'dialog':label,'editable':editable})

    with sync_playwright() as play:
        browser = getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((320,640),(390,844),(760,844)):
                context = browser.new_context(viewport={'width':width,'height':height},
                    has_touch=True,is_mobile=True,ignore_https_errors=True,reduced_motion='reduce')
                try:
                    page = context.new_page()
                    page.goto(browser_https+'/',wait_until='domcontentloaded')
                    expect(page.locator('main h1').first).to_be_visible()
                    page_gate(page)
                    for label, opener in (
                        ('login', "loginModal()"),
                        ('register', "loginModal('register')"),
                        ('confirmation', "confirmationModal('fixture@example.test')"),
                        ('feedback-guest', "contactDeveloperModal()"),
                    ):
                        page.evaluate(opener)
                        dialog_gate(page,label,width,height)
                    browser_login(page)
                    expect(page.locator('.dashboard-page')).to_be_visible()
                    for path,label in ((f'/list/{lid}','list'),(f'/santa/{eid}','santa'),
                                       (f'/w/{key}','shared-list'),(f'/join/{invite}','invite'),
                                       (f"/users/{IDS['other@example.test']}",'profile')):
                        page.evaluate("(path)=>nav(path)",path)
                        expect(page).to_have_url(re.compile(re.escape(path)+r'$'))
                        expect(page.locator('#page-view main h1').first).to_be_visible()
                        expect(page.locator('#page-view')).not_to_have_attribute('aria-busy','true')
                        page_gate(page)
                        page.screenshot(path=str(out/f'{engine}-{width}-{label}.png'),animations='disabled')
                        if label=='list':
                            page.evaluate("wishModal()")
                            dialog_gate(page,'wish',width,height)
                        if label=='santa':
                            page.evaluate("addPlayerModal()")
                            dialog_gate(page,'santa-personal-invite',width,height)
                    page.evaluate("nav('/profile')")
                    expect(page.locator('main h1').first).to_contain_text('Мой профиль')
                    for label, opener in (
                        ('profile-edit','socialEditProfileModal()'),
                        ('avatar','socialEditAvatarModal()'),
                        ('email',"socialAccountModal('email')"),
                        ('password',"socialAccountModal('password')"),
                        ('wishlist','listModal()'),
                        ('santa-create','santaModal()'),
                        ('connect-game','connectGameModal()'),
                        ('notifications','socialNotificationsModal()'),
                        ('confirm',"confirmAction('Проверка','Тест',async()=>{})"),
                        ('feedback','contactDeveloperModal()'),
                    ):
                        page.evaluate(opener)
                        dialog_gate(page,label,width,height)
                    page.evaluate("nav('/friends')")
                    expect(page.locator('main h1').first).to_contain_text('Друзья')
                    search=page.locator('#social-search-form input[name=q]')
                    hit(search)
                    search.click()
                    expect(search).to_be_focused()
                    page.set_viewport_size({'width':width,'height':max(320,height-300)})
                    hit(search)
                    expect(search).to_be_focused()
                    page.set_viewport_size({'width':width,'height':height})
                    page.evaluate("socialPersonalInviteModal()")
                    # A dialog parks the page editor and ends its pointer sequence.
                    expect(search).not_to_be_focused()
                    dialog_gate(page,'friend-qr',width,height)
                    page.evaluate("document.activeElement?.blur()")
                    notice=page.locator('.cookie-notice')
                    expect(notice).to_be_visible()
                    notice.locator('button').click()
                    expect(notice).to_have_count(0)
                    page.reload(wait_until='domcontentloaded')
                    expect(page.locator('main h1').first).to_be_visible()
                    expect(notice).to_have_count(0)
                finally:
                    context.close()
        finally:
            browser.close()
    (out/f'{engine}-metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


@pytest.mark.browser
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_admin_device_presence_color_and_refresh(browser_https, application, monkeypatch, engine):
    """Presence is an advisory visible-tab heartbeat; admin refresh keeps focus."""
    from test_cloud import login, call, IDS
    from cloud import db

    monkeypatch.setenv('SHURSH_ADMIN_EMAILS', 'owner@example.test')
    member=login(application,'other@example.test')
    uid=str(IDS['other@example.test'])
    with db.transaction(write=True) as con:
        con.execute("UPDATE admin_user_activity SET last_seen_at=now()-interval '10 minutes',last_platform='windows' WHERE user_id=?",(uid,))
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            # Playwright routing can miss POST requests from SW-controlled pages
            # in WebKit. Isolate synthetic API fixtures; separate PWA tests cover SW.
            context=browser.new_context(viewport={'width':390,'height':844},ignore_https_errors=True,reduced_motion='reduce',service_workers='block')
            page=context.new_page()
            page.goto(browser_https+'/')
            assert page.evaluate("!navigator.serviceWorker?.controller")
            browser_login(page)
            page.evaluate("nav('/admin/users')")
            expect(page.locator('main h1')).to_have_text('Пользователи')
            cell=page.locator('[data-admin-visit-user="'+uid+'"]')
            icon=cell.locator('.admin-device-presence')
            expect(icon).to_be_visible()
            expect(icon).not_to_have_class(re.compile(r'\bis-online\b'))
            search=page.locator('#admin-users-query')
            search.focus()
            page.evaluate("window.presenceSearch=document.querySelector('#admin-users-query');window.presenceTable=document.querySelector('.admin-users-table')")
            call(member,'GET','/api/notifications/unread',headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0)','X-Shursh-Visit':'1'})
            traffic=[]
            page.on('request',lambda r:traffic.append(r.url) if '/api/admin/users' in r.url else None)
            page.evaluate("socialRefreshAdminPresence()")
            assert len(traffic)==1 and 'presence=1' in traffic[0],traffic
            expect(icon).to_have_class(re.compile(r'\bis-online\b'))
            expect(icon).to_have_css('color','rgb(22, 163, 74)')
            expect(icon).to_have_attribute('title',re.compile('В сети'))
            expect(search).to_be_focused()
            assert page.locator('.admin-users-table th').all_text_contents()[4:7]==['Вишлисты','Подарки','Рефы']
            expect(page.locator('.admin-users-table [data-admin-count="gifts"]').first).to_be_visible()
            expect(page.locator('.admin-users-table [data-admin-count="referrals"]').first).to_be_visible()
            assert page.evaluate("presenceSearch===document.querySelector('#admin-users-query')&&presenceTable===document.querySelector('.admin-users-table')")
            boundaries=page.evaluate("""()=>{
                const now=Date.now(),stamp=delta=>new Date(now-delta).toISOString();
                return [0,299999,300000,300001,-1].map(delta=>socialAdminPresenceOnline({last_seen_at:stamp(delta),last_seen_source:'visit'},now))
                  .concat(socialAdminPresenceOnline({last_seen_at:stamp(0),last_seen_source:'session'},now));
            }""")
            assert boundaries==[True,True,False,False,False,False]
            with db.transaction(write=True) as con:
                con.execute("UPDATE admin_user_activity SET last_seen_at=now()-interval '10 minutes' WHERE user_id=?",(uid,))
            page.evaluate("socialRefreshAdminPresence()")
            expect(icon).not_to_have_class(re.compile(r'\bis-online\b'))
            expect(search).to_be_focused()
            row=cell.locator('xpath=..')
            row.locator('[data-admin-count="gifts"]').click()
            expect(page.get_by_role('dialog',name='Подарки')).to_be_visible()
            expect(page.locator('.modal-fixed-header')).to_be_visible()
            expect(page.locator('.modal-fixed-footer')).to_be_visible()
            # Synthetic paging data, only for this browser context; no hosted writes.
            gift_hits=[]
            def gift_page(route):
                assert route.request.method=='POST'
                gift_hits.append(urlsplit(route.request.url).query)
                second='offset=25' in route.request.url
                route.fulfill(json={'profile':{'name':'Fixture'},'items':[{'id':2,'title':'Stable gift'},{'id':3 if second else 1,'title':'Page gift'}],'more':not second})
            pattern=re.compile(r'/api/admin/users/[^/]+/gifts\?offset=\d+$')
            page.route(pattern,gift_page)
            page.evaluate("(uid)=>socialAdminDetails(uid,'gifts',0,document.querySelector('.admin-detail-pager button:last-child'))",uid)
            expect(page.locator('.admin-detail-row').first).to_contain_text('Stable gift')
            page.evaluate("""()=>{window.detailDialog=document.querySelector('.modal');window.detailPager=document.querySelector('.admin-detail-pager');
              window.detailRow=document.querySelector('.admin-detail-row');window.detailNext=window.detailPager.lastElementChild;}""")
            page.locator('.admin-detail-pager button:last-child').click()
            expect(page.locator('.modal')).to_have_attribute('data-admin-detail-offset','25')
            expect(page.locator('.admin-detail-pager button:last-child')).to_be_disabled()
            assert page.evaluate("window.detailDialog===document.querySelector('.modal')&&window.detailPager===document.querySelector('.admin-detail-pager')&&window.detailRow===document.querySelector('.admin-detail-row')&&window.detailNext===window.detailPager.lastElementChild")
            # Both calls start in one JS task; the second is rejected before the
            # first network response can be applied. No artificial timers.
            for rejected in ('detached-pager','invalid-category'):
                hits_before=len(gift_hits)
                result=page.evaluate("""async ({uid,rejected})=>{
                    const dialog=document.querySelector('.modal'),pager=dialog.querySelector('.admin-detail-pager');
                    const stable=dialog.querySelector('.admin-detail-row'),previous=pager.firstElementChild;
                    const stale=pager.cloneNode(true).firstElementChild;
                    const start=adminDetailRequest;
                    const valid=socialAdminDetails(uid,'gifts',0,previous);
                    const invalid=rejected==='detached-pager'
                      ?socialAdminDetails(uid,'gifts',25,stale)
                      :socialAdminDetails(uid,'invalid-category',25);
                    await Promise.all([valid,invalid]);
                    return {counterDelta:adminDetailRequest-start,offset:dialog.dataset.adminDetailOffset,
                      dialogRetained:dialog===document.querySelector('.modal'),
                      pagerRetained:pager===dialog.querySelector('.admin-detail-pager'),
                      stableRetained:stable===dialog.querySelector('.admin-detail-row'),
                      staleConnected:stale.isConnected};
                }""",{'uid':uid,'rejected':rejected})
                result['requests']=gift_hits[hits_before:]
                assert result['requests']==['offset=0'],result
                assert result['dialogRetained'] and result['pagerRetained'] and result['stableRetained'] and not result['staleConnected'],result
                assert result['counterDelta']==1 and result['offset']=='0',result
                expect(page.locator('.admin-detail-pager button:first-child')).to_be_disabled()
                expect(page.locator('.admin-detail-pager button:last-child')).to_be_enabled()
                page.locator('.admin-detail-pager button:last-child').click()
                expect(page.locator('.modal')).to_have_attribute('data-admin-detail-offset','25')
                expect(page.locator('.admin-detail-pager button:last-child')).to_be_disabled()
            page.unroute(pattern,gift_page)
            page.keyboard.press('Escape')
            row.locator('[data-admin-count="discoverable"]').click()
            expect(page.locator('#fld-current_password')).to_be_visible()
            page.keyboard.press('Escape')
            page.goto(browser_https+'/admin/audit')
            expect(page.locator('main h1')).to_have_text('Журнал событий')
            page.get_by_role('tab',name='Пользователи').click()
            expect(page.get_by_role('tab',name='Пользователи')).to_have_attribute('aria-selected','true')
            page.get_by_role('tab',name='Админы').click()
            expect(page.get_by_role('tab',name='Админы')).to_have_attribute('aria-selected','true')
            expect(page.locator('.admin-audit-row').first).to_be_visible()
            page.evaluate("""()=>{window.auditRow=document.querySelector('.admin-audit-row');window.auditPager=document.querySelector('[data-admin-audit-content] .admin-users-pager');}""")
            page.evaluate("socialLoadAudit('admins',0)")
            assert page.evaluate("window.auditRow===document.querySelector('.admin-audit-row')&&window.auditPager===document.querySelector('[data-admin-audit-content] .admin-users-pager')")
            page.locator('.admin-audit-row').first.click()
            expect(page.get_by_role('dialog',name='Подробности события')).to_be_visible()
            output=OUTPUT/'admin-audit';output.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(output/f'{engine}-details.png'),animations='disabled')
            page.keyboard.press('Escape')
            feedback={'items':[{'id':1,'topic':'idea','name':'Fixture','message':'Fixture message','created_at':'2026-01-01','status':'new'}]}
            def feedback_response(route):
                if route.request.method=='PATCH':
                    feedback['items'][0]['status']='resolved'
                    route.fulfill(json={'ok':True})
                else:
                    route.fulfill(json=feedback)
            feedback_pattern=re.compile(r'/api/admin/feedback(?:/1)?$')
            page.route(feedback_pattern,feedback_response)
            page.evaluate("nav('/admin/feedback')")
            expect(page.locator('.feedback-entry')).to_be_visible()
            page.evaluate("""()=>{window.feedbackPage=document.querySelector('main.admin-feedback-page');window.feedbackRow=document.querySelector('.feedback-entry');window.feedbackButton=window.feedbackRow.querySelector('button');}""")
            page.locator('[data-action="admin-feedback-status"]').click()
            expect(page.locator('.feedback-entry .chip')).to_have_text('Закрыто')
            assert page.evaluate("window.feedbackPage===document.querySelector('main.admin-feedback-page')&&window.feedbackRow===document.querySelector('.feedback-entry')&&window.feedbackButton===window.feedbackRow.querySelector('button')")
            page.unroute(feedback_pattern,feedback_response)
            context.close()
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_hotfix_admin_direct_reload_and_error_report(browser_https,application,monkeypatch,engine):
    import time
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            ctx=browser.new_context(ignore_https_errors=True,viewport={'width':1280,'height':844},reduced_motion='reduce')
            page=ctx.new_page()
            page.goto(browser_https+'/')
            browser_login(page)
            page.route('**/social-ui.js',lambda route:(time.sleep(.7),route.continue_()))
            page.goto(browser_https+'/admin/users',wait_until='domcontentloaded')
            expect(page.locator('main h1')).to_have_text('Пользователи')
            page.reload(wait_until='domcontentloaded')
            expect(page.locator('main h1')).to_have_text('Пользователи')
            page.evaluate("errorView(new ReferenceError('socialAdminUsersPage is not defined'))")
            expect(page.locator('.error-approved-art img')).to_be_visible()
            expect(page.locator('.error-page h1')).to_have_text('Не удалось загрузить интерфейс')
            expect(page.locator('.error-page > p:not([data-incident-result])')).to_have_count(0)
            expect(page.locator('.error-page')).not_to_contain_text('is not defined')
            btn=page.locator('[data-action="report-incident"]')
            expect(btn).to_have_text('Сообщить об ошибке')
            with page.expect_response(lambda r:r.url.endswith('/api/incidents')) as response:
                btn.click()
            assert response.value.status in (200,201)
            expect(btn).to_be_disabled()
            expect(btn).to_have_text('Сообщение отправлено')
            expect(page.locator('[data-incident-result]')).to_contain_text('получила сообщение')
            output=OUTPUT/'hotfix';output.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(output/f'{engine}-error-report.png'))
            page.evaluate("nav('/profile')")
            expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
            page.get_by_role('button',name='Редактировать профиль').click()
            modal=page.locator('.profile-edit-modal')
            expect(modal).to_be_visible()
            assert modal.evaluate("el=>el.offsetWidth>=760")
            assert modal.locator('#modal-form').evaluate("el=>getComputedStyle(el).gridTemplateColumns.split(' ').length===2")
            modal.screenshot(path=str(output/f'{engine}-profile-edit.png'))
            page.keyboard.press('Escape')
            assert page.evaluate("new Set([1,2,3,4].map(santaCardArt)).size===4&&santaCardArt(3)===santaCardArt(3)")
            page.set_viewport_size({'width':390,'height':844})
            link=page.locator('.mobile-navigation-settings .mobile-nav-admin')
            expect(link).to_be_visible()
            link.click()
            expect(page).to_have_url(re.compile('/admin$'))
            expect(page.locator('main h1')).to_be_visible()
            ctx.close()
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_photo_fallback_and_adaptive_santa_layout(browser_https,engine):
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900},ignore_https_errors=True,reduced_motion='reduce')
            page.goto(browser_https+'/')
            expect(page.locator('main h1').first).to_be_visible()
            fallback=page.evaluate("""async()=>{
                const source=document.createElement('canvas');source.width=64;source.height=48;
                source.getContext('2d').fillRect(0,0,64,48);
                const blob=await new Promise(r=>source.toBlob(r,'image/png'));
                const native=HTMLCanvasElement.prototype.toDataURL,bitmap=window.createImageBitmap;
                window.createImageBitmap=()=>Promise.reject(new Error('unavailable'));
                HTMLCanvasElement.prototype.toDataURL=function(type,q){return native.call(this,type==='image/webp'?'image/png':type,q);};
                try{return (await compressToWebp(new File([blob],'photo.png',{type:'image/png'}))).startsWith('data:image/jpeg;base64,');}
                finally{HTMLCanvasElement.prototype.toDataURL=native;window.createImageBitmap=bitmap;}
            }""")
            assert fallback
            page.evaluate("""()=>{modal({title:'Фото',content:'<div class="file-picker"><input type="file" name="image"></div>'});}""")
            expect(page.locator('.localized-file-button')).to_have_text('Выбери файл')
            page.keyboard.press('Escape')
            page.evaluate("""()=>{
                const main=document.querySelector('main');
                main.innerHTML='<div class="santa-detail-layout" style="width:100%"><div><div class="panel" style="height:120px" data-santa-block="participants">Участники</div></div><div><div class="panel" style="height:620px" data-santa-block="event">Событие</div></div></div><section class="panel" id="game-chat" data-santa-block="chat"><input value="черновик"></section>';
                localStorage.setItem('shursh-santa-layout-v1:u:fixture:123456',JSON.stringify({order:['chat','event','participants'],wide:['event']}));
                window.__fixedChatNode=document.querySelector('#game-chat input');
                setupSantaChatLayout();
            }""")
            grid=page.locator('.santa-detail-layout')
            expect(grid.locator(':scope > div')).to_have_count(2)
            expect(grid.locator(':scope > div:first-child > #game-chat')).to_have_count(1)
            assert grid.evaluate("""el=>{const [l,r]=el.children;return Math.abs(l.clientWidth/r.clientWidth-1.35/.85)<.02}""")
            expect(page.locator('[data-board-edit],[data-board-handle],[data-board-width],.santa-board-toolbar,[data-santa-board]')).to_have_count(0)
            chat=page.locator('#game-chat input')
            chat.focus()
            page.set_viewport_size({'width':390,'height':844})
            page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            expect(grid.locator(':scope > div:first-child > #game-chat')).to_have_count(1)
            expect(chat).to_be_focused()
            chat.evaluate("el=>el.blur()")
            expect(page.locator('.santa-detail-layout + #game-chat')).to_have_count(1)
            expect(chat).to_have_value('черновик')
            assert page.evaluate("window.__fixedChatNode===document.querySelector('#game-chat input')")
            for width,height in ((320,568),(390,844),(760,900),(761,900),(1440,900)):
                page.set_viewport_size({'width':width,'height':height})
                page.wait_for_function("([w,h])=>innerWidth===w&&innerHeight===h",arg=[width,height])
                page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                assert grid.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length")==(2 if width>760 else 1)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                assert page.evaluate("window.__fixedChatNode===document.querySelector('#game-chat input')")
            expect(grid.locator(':scope > div:first-child > #game-chat')).to_have_count(1)
            page.evaluate("localStorage.removeItem('shursh-santa-layout-v1:u:fixture:123456')")
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_profile_feedback_and_inline_santa_polish(browser_https,application,engine):
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            page=browser.new_page(ignore_https_errors=True,viewport={'width':390,'height':844})
            page.goto(browser_https+'/')
            browser_login(page)
            from test_cloud import login,call
            secondary=login(application)
            secondary_id=next(s['id'] for s in call(secondary,'GET','/api/profile/me').json['sessions'] if s['current'])
            page.evaluate("nav('/profile',{force:true})")
            expect(page.get_by_role('heading',name='Активные сеансы')).to_be_visible()
            expect(page.get_by_role('heading',name='Приглашённые друзья')).to_have_count(0)
            expect(page.locator('.profile-session-row .chip-green')).to_have_count(1)
            # A refresh must keep the original page, form and session section.
            page.evaluate("""()=>{window.__profileStableSelectors=['#page-view > main','.profile-main-card','.profile-sessions','#notification-settings-form','header .header-bell','header .header-avatar'];
              window.__profileStable=window.__profileStableSelectors.map(s=>document.querySelector(s));}""")
            with page.expect_response(lambda r:r.url.endswith('/api/profile/me') and r.request.method=='GET') as refreshed:
                page.locator('[data-social-action=refresh-sessions]').click()
            assert refreshed.value.ok
            revoke=page.locator('[data-session-id="'+secondary_id+'"]')
            evidence=OUTPUT/'pr44-acceptance';evidence.mkdir(parents=True,exist_ok=True)
            expect(revoke).to_be_visible()
            assert page.evaluate("window.__profileStable.every((n,i)=>n&&n===document.querySelector(window.__profileStableSelectors[i]))")
            page.locator('.profile-sessions').screenshot(path=str(evidence/f'{engine}-sessions.png'),animations='disabled')
            page.once('dialog',lambda dialog:dialog.accept())
            revoke.click()
            expect(revoke).to_have_count(0)
            assert page.evaluate("window.__profileStable.every((n,i)=>n&&n===document.querySelector(window.__profileStableSelectors[i]))")
            assert call(secondary,'GET','/api/me').json['user'] is None
            page.locator('.profile-avatar-edit').click()
            expect(page.locator('.emoji-grid [data-avatar-pick]')).to_have_count(48)
            page.keyboard.press('Escape')
            page.evaluate("contactDeveloperModal()")
            expect(page.locator('[name=reply_email]')).to_be_checked()
            page.locator('label.shursh-checkbox').filter(has=page.locator('[name=reply_email]')).click()
            expect(page.locator('#fld-email')).to_be_hidden()
            expect(page.locator('#fld-email')).to_be_disabled()
            page.locator('label.shursh-checkbox').filter(has=page.locator('[name=reply_email]')).click()
            expect(page.locator('#fld-email')).to_be_visible()
            expect(page.locator('#fld-email')).to_be_enabled()
            expect(page.locator('[name=notify_site]')).to_be_visible()
            assert page.locator('[name=topic] option[value=thanks]').count()==1
            page.keyboard.press('Escape')
            page.evaluate("socialEditProfileModal()")
            expect(page.locator('[data-avatar-pick]')).to_have_count(0)
            expect(page.locator('.profile-edit-modal label[for=fld-name]')).to_have_text('Имя *')
            for name in ('show_last_name','show_patronymic'):
                eye=page.locator('[data-profile-visibility="'+name+'"]')
                expect(eye).to_be_visible()
                before=eye.get_attribute('aria-pressed')
                eye.click()
                expect(eye).to_have_attribute('aria-pressed','false' if before=='true' else 'true')
                assert eye.get_attribute('title')
                eye.click()
                expect(eye).to_have_attribute('aria-pressed',before)
            expect(page.locator('[name=show_full_name]')).to_have_count(0)
            page.keyboard.press('Escape')
            page.evaluate("listModal()")
            expect(page.locator('#wishlist-cover-file')).to_have_count(1)
            page.keyboard.press('Escape')
            page.evaluate("""()=>{const root=document.querySelector('main');root.innerHTML='<div class="santa-date-inline"><input type="date" data-santa-date-input value="2027-02-12"></div>';enhanceCalendars(root);}""")
            page.locator('.santa-date-inline .ui-calendar-trigger').click()
            expect(page.locator('.ui-calendar-popover')).to_be_visible()
            expect(page.locator('.modal-backdrop')).to_have_count(0)
            page.evaluate("""()=>{window.calendarStableSelectors=['.ui-calendar-toolbar','.ui-calendar-toolbar [data-shift="1"]','.ui-calendar-days','.ui-calendar-actions'];
              window.calendarStable=window.calendarStableSelectors.map(s=>document.querySelector(s));}""")
            page.locator('.ui-calendar-toolbar [data-shift="1"]').click()
            expect(page.locator('.ui-calendar-day[data-date="2027-03-13"]')).to_be_visible()
            assert page.evaluate("window.calendarStable.every((n,i)=>n&&n===document.querySelector(window.calendarStableSelectors[i]))")
            page.locator('.ui-calendar-toolbar [data-shift="-1"]').click()
            page.locator('.ui-calendar-day[data-date="2027-02-13"]').click()
            expect(page.locator('[data-santa-date-input]')).to_have_value('2027-02-13')
            eid=page.evaluate("async()=> (await api('/api/santas',{method:'POST',body:{title:'QR regression'}})).id")
            page.evaluate("id=>nav('/santa/'+id,{force:true})",eid)
            evidence=OUTPUT/'pr44-acceptance';evidence.mkdir(parents=True,exist_ok=True)
            for width,height in [(320,780),(1440,900),(390,844)]:
                page.set_viewport_size({'width':width,'height':height})
                assert_invite_branding(page.locator('.santa-share'),evidence/f'{engine}-santa-share-hover-{width}.png')
            page.locator('.santa-share').screenshot(path=str(evidence/f'{engine}-santa-share.png'),animations='disabled')
            url=page.locator('.santa-share [data-action=copy]').get_attribute('data-url')
            page.locator('.santa-share [data-social-action=santa-invite-qr]').click()
            expect(page.locator('.personal-invite-modal #personal-invite-qr')).to_be_visible()
            expect(page.locator('.personal-invite-modal .personal-invite-social')).to_have_count(0)
            expect(page.locator('.personal-invite-modal .modal-fixed-footer')).to_have_count(0)
            import base64,io,zxingcpp
            from PIL import Image
            qr=page.locator('.personal-invite-modal #personal-invite-qr')
            decoded=zxingcpp.read_barcode(Image.open(io.BytesIO(base64.b64decode(qr.get_attribute('src').split(',',1)[1]))))
            assert decoded and decoded.text==url
            page.locator('.personal-invite-modal').screenshot(path=str(evidence/f'{engine}-santa-qr.png'),animations='disabled')
            page.keyboard.press('Escape')
            page.evaluate("""async id=>{const c=document.createElement('canvas');c.width=c.height=32;const ctx=c.getContext('2d');ctx.fillStyle='#ffdf90';ctx.fillRect(0,0,32,32);await api('/api/santas/'+id+'/finish',{method:'POST',body:{image_data:c.toDataURL('image/png')}});nav('/santa/'+id,{force:true});}""",eid)
            photo=page.locator('.santa-memory-wrap')
            expect(photo).to_be_visible()
            page.set_viewport_size({'width':1280,'height':900})
            menu=photo.locator('.santa-memory-menu')
            photo.scroll_into_view_if_needed()
            page.mouse.move(0,0)
            expect(menu).to_have_css('opacity','0')
            photo.hover()
            expect(menu).to_have_css('opacity','1')
            menu.locator('summary').click()
            expect(menu).to_have_attribute('open','')
            photo.screenshot(path=str(evidence/f'{engine}-memory-menu.png'),animations='disabled')
            page.locator('.santa-memory-panel h2').click()
            expect(menu).not_to_have_attribute('open','')
            page.evaluate("id=>api('/api/santas/'+id,{method:'DELETE',body:{}})",eid)
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_dark_theme_account_and_guest(browser_https,application,engine):
    """Use the actual controls, HTTPS cookies and server-backed selection."""
    from test_cloud import IDS
    from cloud import db
    uid=IDS['other@example.test']
    with db.transaction(write=True) as con:
        con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))
    try:
        with sync_playwright() as play:
            with getattr(play,engine).launch(headless=True) as browser:
                phone=engine=='webkit'
                # Isolate normal document navigation from WebKit's pre-existing
                # worker-mediated 404 JSON response (Sec-Fetch-Dest: empty).
                with browser.new_context(ignore_https_errors=True,has_touch=phone,service_workers='block',
                        viewport={'width':390 if phone else 1440,'height':844}) as ctx:
                    page=ctx.new_page()
                    root=page.locator('html')
                    toggle=page.locator('[data-guest-dark]')
                    page.goto(browser_https+'/')
                    expect(toggle).to_have_attribute('aria-pressed','false')
                    page.locator('.cookie-notice button').click()
                    toggle.click()
                    expect(root).to_have_attribute('data-theme','dark')
                    assert 'data-theme="dark"' in page.goto(browser_https+'/missing').text()
                    page.goto(browser_https+'/')
                    expect(toggle).to_have_attribute('aria-pressed','true')
                    browser_login(page,'other@example.test')
                    expect(root).not_to_have_attribute('data-theme','dark')
                    page.locator('.header-avatar').click()
                    page.locator('[data-profile-tab-choice=customization]').click()
                    dark=page.locator('[data-theme-choice=dark]')
                    expect(dark).to_be_visible()
                    dark.focus()
                    dark.press('Enter')
                    expect(dark).to_have_attribute('aria-pressed','true')
                    expect(dark).to_be_focused()
                    expect(root).to_have_css('color-scheme','dark')
                    assert 'data-theme="dark"' in page.reload().text()
                    expect(page.locator('.header-avatar')).to_be_visible()
                    expect(root).to_have_attribute('data-theme','dark')
                    page.locator('header [data-action=logout]').click()
                    expect(toggle).to_have_attribute('aria-pressed','true')
                    toggle.click()
                    browser_login(page,'owner@example.test')
                    expect(root).not_to_have_attribute('data-theme','dark')
                    page.locator('header [data-action=logout]').click()
                    expect(toggle).to_have_attribute('aria-pressed','false')
                    browser_login(page,'other@example.test')
                    expect(root).to_have_attribute('data-theme','dark')
    finally:
        with db.transaction(write=True) as con:
            con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_branded_document_404_and_diagnostic(browser_https,application,monkeypatch,engine):
    from test_cloud import login,call
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    manager=login(application)
    paths={'/missing-page':'Страница не найдена','/santa/invalid':'Игра не найдена','/list/invalid':'Вишлист не найден','/u/!':'Пользователь не найден','/users/invalid':'Пользователь не найден','/join/!':'Приглашение не найдено','/i/!':'Приглашение не найдено','/p/!':'Личная ссылка недействительна','/r/!':'Бронь не найдена','/w/!':'Вишлист не найден','/uploads/no-such-image.webp':'Изображение не найдено'}
    out=OUTPUT/'document-404';out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for enabled in (False,True):
                ctx=browser.new_context(ignore_https_errors=True,java_script_enabled=enabled,viewport={'width':320,'height':780},reduced_motion='reduce')
                try:
                    page=ctx.new_page()
                    for index,(path,heading) in enumerate(paths.items()):
                        response=page.goto(browser_https+path+'?hidden=DO-NOT-REFLECT')
                        assert response.status==404
                        assert 'text/html' in response.headers['content-type']
                        expect(page.locator('h1')).to_have_text(heading)
                        expect(page.locator('.error-approved-art img')).to_be_visible()
                        expect(page.locator('.error-page a[href="/"]')).to_be_visible()
                        assert 'DO-NOT-REFLECT' not in page.content()
                        assert page.locator('h1').count()==1
                        if enabled:
                            page.wait_for_function("document.querySelector('.error-approved-art img').naturalWidth>0")
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                            expect(page.locator('[data-report-404]')).to_be_visible()
                        else:
                            expect(page.locator('[data-report-404]')).to_be_hidden()
                        if index in (0,1,2,5):
                            page.screenshot(path=str(out/f'{engine}-320-{enabled}-{index}.png'),animations='disabled')
                    if enabled:
                        page.set_viewport_size({'width':1440,'height':900})
                        page.goto(browser_https+'/santa/invalid')
                        with page.expect_response(lambda r:r.url.endswith('/api/incidents')) as sent:
                            page.locator('[data-report-404]').click()
                        assert sent.value.status in (200,201)
                        expect(page.locator('[data-report-404]')).to_be_disabled()
                        expect(page.locator('[data-report-status]')).to_contain_text('получила сообщение')
                        page.screenshot(path=str(out/f'{engine}-desktop-reported.png'),animations='disabled')
                        page.locator('.error-page a[href="/"]').click()
                        expect(page.locator('main h1').first).to_be_visible()
                finally:
                    ctx.close()
        finally:
            browser.close()
    items=call(manager,'GET','/api/admin/feedback').json['items']
    assert any('HTTP: 404' in item['message'] and '/santa/*' in item['message'] and 'Версия UI:' in item['message'] and not item['reply_email'] and not item['notify_site'] for item in items)


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_scoped_gift_render_identity_and_mutation_budget(browser_https,application,engine):
    """Real CRUD + DOM references, not only visual equality; no Production data."""
    from test_cloud import login,call
    owner=login(application)
    lid=call(owner,'POST','/api/lists',{'title':'DOM identity wishlist'},201).json['id']
    eid=call(owner,'POST','/api/santas',{'title':'DOM identity Santa'},201).json['id']
    wish_ids=[call(owner,'POST',f'/api/lists/{lid}/wishes',{'title':f'DOM wish {i}'},201).json['id'] for i in range(3)]
    game_ids=[call(owner,'POST',f'/api/santas/{eid}/my-wishes',{'title':f'DOM game gift {i}'},201).json['id'] for i in range(5)]
    report={}
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            ctx=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},reduced_motion='reduce')
            page=ctx.new_page()
            page.goto(browser_https+'/')
            browser_login(page)
            page.wait_for_function("()=>ownerWarmupReady&&!socialUnreadBusy",timeout=15000)
            for mode,id,ids in [('wish',lid,wish_ids),('game',eid,game_ids)]:
                page.evaluate("p=>nav(p)",('/list/' if mode=='wish' else '/santa/')+str(id))
                selector='[data-owner-wishes]' if mode=='wish' else '.my-wishes-list'
                expect(page.locator(selector+' .wish-card')).to_have_count(len(ids))
                if mode=='game':
                    expect(page.locator(selector+' .game-gifts-track')).to_be_visible()
                    page.evaluate("()=>{const t=document.querySelector('.my-wishes-list .game-gifts-track');t.scrollLeft=Math.min(80,t.scrollWidth-t.clientWidth)}")
                    page.wait_for_timeout(150)
                result=page.evaluate("""async({mode,id,ids,selector})=>{
                    const root=document.querySelector(selector);
                    const cards=()=>[...root.querySelectorAll('.wish-card')];
                    const initial=cards(),track=root.querySelector('.game-gifts-track');
                    const control=initial[0].querySelector('.card-hitarea');
                    control.focus({preventScroll:true});
                    const scroll=window.scrollY,x=track?.scrollLeft||0;
                    let records=[];
                    const audit=new MutationObserver(batch=>records.push(...batch));
                    audit.observe(root,{subtree:true,childList:true,attributes:true,characterData:true});
                    const take=()=>{
                        records.push(...audit.takeRecords());
                        const out={records:records.length,added:0,removed:0,cardsAdded:0,cardsRemoved:0};
                        for(const r of records)for(const [nodes,k,ck] of [[r.addedNodes,'added','cardsAdded'],[r.removedNodes,'removed','cardsRemoved']]){
                            for(const n of nodes){out[k]++;if(n.nodeType===1)out[ck]+=(n.matches('.wish-card')?1:0)+n.querySelectorAll('.wish-card').length;}
                        }
                        records=[];return out;
                    };
                    const refresh=()=>mode==='wish'?refreshOwnerWishes(id):refreshGameOwnWishes(activeGameContext);
                    const base=mode==='wish'?'/api/lists/'+id+'/wishes':'/api/santas/'+id+'/my-wishes';
                    const path=i=>mode==='wish'?'/api/wishes/'+i:base+'/'+i;
                    const settle=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                    try{
                        await refresh();await settle();
                        const noop=take();
                        await api(path(ids[0]),{method:'PATCH',body:{title:'DOM edited'}});
                        await refresh();await settle();
                        const edit=take(),editIdentity=initial.every((n,i)=>n===cards()[i]);
                        const editFocus=document.activeElement===control;
                        const editScroll=Math.abs(window.scrollY-scroll)<=1&&(!track||(track===root.querySelector('.game-gifts-track')&&Math.abs(track.scrollLeft-x)<=1));
                        const edited=cards().some(n=>n.querySelector('h3')?.textContent==='DOM edited');
                        const created=await api(base,{method:'POST',body:{title:'DOM added'}});
                        await refresh();await settle();
                        const add=take(),addIdentity=initial.every(n=>cards().includes(n));
                        const countAfterAdd=cards().length;
                        await api(path(created.id),{method:'DELETE'});
                        await refresh();await settle();
                        const del=take(),deleteIdentity=initial.every((n,i)=>n===cards()[i]);
                        return {noop,edit,add,del,editIdentity,editFocus,editScroll,edited,addIdentity,deleteIdentity,countAfterAdd,countAfterDelete:cards().length,trackIdentity:!track||track===root.querySelector('.game-gifts-track')};
                    }finally{audit.disconnect();}
                }""",{'mode':mode,'id':id,'ids':ids,'selector':selector})
                report[mode]=result
                assert result['noop']['records']==0,result
                assert result['editIdentity'] and result['editFocus'] and result['editScroll'] and result['edited'],result
                assert result['edit']['cardsAdded']==result['edit']['cardsRemoved']==0,result
                assert result['edit']['records']>0,result
                assert result['addIdentity'] and result['add']['cardsAdded']==1 and result['add']['cardsRemoved']==0,result
                assert result['countAfterAdd']==len(ids)+1,result
                assert result['deleteIdentity'] and result['del']['cardsAdded']==0 and result['del']['cardsRemoved']==1,result
                assert result['countAfterDelete']==len(ids) and result['trackIdentity'],result
            out=OUTPUT/'render-mutations';out.mkdir(parents=True,exist_ok=True)
            (out/f'{engine}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            ctx.close()
        finally:browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_api_deadline_dedup_and_cancel(browser_https,engine):
    """Measure actual client promises and signals with a deterministic transport."""
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            page=browser.new_context(ignore_https_errors=True).new_page()
            page.goto(browser_https+'/')
            expect(page.locator('main h1').first).to_be_visible()
            report=page.evaluate("""async()=>{
              const original=window.fetch,requests=[];
              const path='/api/test-transport';
              const reply=()=>new Response(JSON.stringify({ok:true}),{status:200});
              window.fetch=(url,options)=>url===path?new Promise(resolve=>requests.push({resolve,signal:options.signal,method:options.method})):original(url,options);
              const outcome=p=>p.then(()=> 'ok',e=>e.name);
              try{
                const first=api(path),second=api(path);
                const dedup=requests.length;
                requests[0].resolve(reply());await Promise.all([first,second]);
                const start=performance.now();
                const timeout=await outcome(api(path,{timeoutMs:80}));
                const elapsed=performance.now()-start,timeoutAborted=requests[1].signal.aborted;
                const caller=new AbortController(),other=new AbortController();
                const p=outcome(api(path,{signal:caller.signal})),q=outcome(api(path,{signal:other.signal}));
                caller.abort();const cancelled=await p;
                const independent=!requests[3].signal.aborted;
                requests[3].resolve(reply());const sibling=await q;
                const write=await outcome(api(path,{method:'POST',body:{a:1},timeoutMs:80}));
                const writes=requests.filter(r=>r.method==='POST').length;
                const body=outcome(api(path,{timeoutMs:80}));
                const bodyRequest=requests.at(-1);
                bodyRequest.resolve({ok:true,status:200,headers:new Headers(),json:()=>new Promise(()=>{})});
                const bodyTimeout=await body;
                const bodyAborted=bodyRequest.signal.aborted;
                const before=requests.length,stale=outcome(api(path));
                clearOwnerDataCache();const session=await stale;
                const sessionAborted=requests[before].signal.aborted;
                const recovery=api(path);requests.at(-1).resolve(reply());await recovery;
                return {dedup,timeout,elapsed,timeoutAborted,cancelled,independent,sibling,write,writes,bodyTimeout,bodyAborted,session,sessionAborted,pending:apiReadPending.size,controllers:apiReadControllers.size};
              }finally{window.fetch=original;}
            }""")
            assert report['dedup']==1,report
            assert report['timeout']=='TimeoutError' and 60<=report['elapsed']<1500 and report['timeoutAborted'],report
            assert report['cancelled']=='AbortError' and report['independent'] and report['sibling']=='ok',report
            assert report['write']=='TimeoutError' and report['writes']==1,report
            assert report['bodyTimeout']=='TimeoutError' and report['bodyAborted'],report
            assert report['session']=='AbortError' and report['sessionAborted'],report
            assert report['pending']==report['controllers']==0,report
            out=OUTPUT/'api-lifecycle';out.mkdir(parents=True,exist_ok=True)
            (out/f'{engine}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        finally:browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_pwa_manifest_install_help_and_mobile_spacing(browser_http,engine):
    out=OUTPUT/'pwa-mobile';out.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((320,568),(390,844),(430,932),(568,320),(760,844),(761,844),(1440,900)):
                ctx=browser.new_context(viewport={'width':width,'height':height},
                    has_touch=width<=760,reduced_motion='reduce')
                try:
                    page=ctx.new_page()
                    page.goto(browser_http+'/')
                    expect(page.locator('main h1').first).to_be_visible()
                    expect(page.locator('link[rel=manifest]')).to_have_attribute('href','/manifest.webmanifest')
                    manifest=page.request.get(browser_http+'/manifest.webmanifest').json()
                    assert manifest['display']=='standalone' and manifest['scope']=='/' and manifest['start_url']=='/'
                    assert {i['sizes'] for i in manifest['icons']}=={'192x192','512x512'}
                    if width==390:
                        assert page.evaluate("""async()=>{
                          for(const size of [180,192,512]){
                            const image=new Image();image.src='/pwa-'+size+'.png';
                            await image.decode();
                            if(image.naturalWidth!==size||image.naturalHeight!==size)return false;
                          }
                          return true;
                        }""")
                    metrics=page.evaluate("""()=>{
                      const box=e=>{const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,width:r.width,height:r.height}};
                      return {viewport:innerWidth,documentWidth:document.documentElement.scrollWidth,
                        main:box(document.querySelector('main')),cookie:box(document.querySelector('.cookie-notice')),
                        sections:[...document.querySelectorAll('main .section')].map(e=>({height:box(e).height,
                          paddingTop:parseFloat(getComputedStyle(e).paddingTop),paddingBottom:parseFloat(getComputedStyle(e).paddingBottom)}))};
                    }""")
                    assert metrics['documentWidth']<=width+2,metrics
                    assert all(s['paddingTop']<=100 and s['paddingBottom']<=100 for s in metrics['sections']),metrics
                    records.append({'width':width,'height':height,**metrics})
                    page.screenshot(path=str(out/f'{engine}-{width}x{height}-landing.png'),animations='disabled')
                    if width==390:
                        expect(page.locator('[data-pwa-install]')).to_be_visible()
                        page.locator('.cookie-notice button').click()
                        # A real native install prompt is browser/OS controlled.
                        # Test the fallback guide on engines without that prompt.
                        if engine=='webkit':
                            page.locator('[data-pwa-install]').click()
                            expect(page.locator('.modal')).to_contain_text('На экран Домой')
                            expect(page.locator('.modal')).to_contain_text('Android')
                            page.keyboard.press('Escape')
                finally:ctx.close()
        finally:browser.close()
    (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')


@pytest.mark.browser
def test_pwa_network_only_offline_fallback_and_reconnect(application):
    """Stop the real local listener: page-level offline emulation may not affect
    a service worker's own network context. Exercise the actual authenticated
    navigation and a physical transport failure, not a mocked worker response.
    """
    import threading
    from werkzeug.serving import make_server, WSGIRequestHandler

    class PrivateHandler(WSGIRequestHandler):
        def log_request(self, code='-', size='-'):
            pass

    server=thread=None
    def start(port=0):
        nonlocal server,thread
        server=make_server('127.0.0.1',port,application,threaded=True,request_handler=PrivateHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        return server.server_port

    def stop():
        nonlocal server,thread
        if server is not None:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
            server=thread=None

    port=start()
    origin=f'http://localhost:{port}'
    try:
        with sync_playwright() as play:
            browser=play.chromium.launch(headless=True)
            ctx=browser.new_context(service_workers='allow',viewport={'width':390,'height':844})
            try:
                page=ctx.new_page()
                page.goto(origin+'/')
                page.wait_for_function("()=>!!navigator.serviceWorker.controller",timeout=15000)
                browser_login(page)
                page.wait_for_function("()=>!!navigator.serviceWorker.controller",timeout=15000)
                online=page.goto(origin+'/profile')
                assert online.status==200 and online.from_service_worker
                assert online.headers['cache-control']=='no-store'
                expect(page.locator('main h1').first).to_contain_text('Мой профиль')
                assert page.evaluate("async()=>{const r=await fetch('/api/me');return r.ok&&r.headers.get('cache-control')==='no-store'&&!!(await r.json()).user}")
                assert page.evaluate("async()=> (await caches.keys()).length===0")
                stop()
                response=page.goto(origin+'/profile?offline-check=1',wait_until='domcontentloaded')
                assert response.status==503 and response.from_service_worker
                expect(page.locator('h1')).to_have_text('Похоже, нет подключения')
                assert page.locator('#app').count()==0
                assert response.headers['cache-control']=='no-store'
                assert page.evaluate("async()=> (await caches.keys()).length===0")
                start(port)
                response=page.reload(wait_until='domcontentloaded')
                assert response.status==200 and response.from_service_worker
                expect(page.locator('main h1').first).to_contain_text('Мой профиль')
                assert page.evaluate("async()=>{const r=await fetch('/api/me');return r.ok&&!!(await r.json()).user}")
                assert page.evaluate("async()=> (await caches.keys()).length===0")
                out=OUTPUT/'pwa-mobile';out.mkdir(parents=True,exist_ok=True)
                (out/'offline-reconnect.json').write_text(json.dumps({'authenticated':True,'worker_navigation':True,'offline_status':503,'reconnect_status':200,'cache_storage_entries':0,'network_failure':'listener_stopped'},indent=2),encoding='utf-8')
            finally:ctx.close();browser.close()
    finally:stop()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_personal_mobile_navigation_modes_drag_rotation_and_storage(browser_https,engine):
    out=OUTPUT/'personal-mobile-navigation';out.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        ctx=browser.new_context(viewport={'width':390,'height':844},has_touch=True,
                                ignore_https_errors=True,reduced_motion='reduce')
        errors=[]
        try:
            page=ctx.new_page()
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(browser_https+'/')
            browser_login(page)
            root=page.locator('#mobile-nav')
            expect(root).to_be_visible()
            expect(root.locator('.mobile-nav-bar a')).to_have_count(5)
            root.locator('[data-nav="/profile"]').click()
            expect(page.locator('.mobile-navigation-settings')).to_be_visible()
            for mode in ('panel','island','radial'):
                page.locator('[data-nav-mode="'+mode+'"]').click()
                expect(root).to_have_attribute('data-mode',mode)
                assert page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1')).mode")==mode
                for width,height in ((320,568),(390,844),(430,932),(568,320),(760,844),(761,844),(1440,900)):
                    page.set_viewport_size({'width':width,'height':height})
                    if width>760:
                        expect(root).to_be_hidden()
                        # Existing desktop header collapses on scroll. Assert its
                        # expanded state rather than treating that as a new bug.
                        page.evaluate("scrollTo({top:0,behavior:'instant'})")
                        page.wait_for_function("()=>!document.querySelector('.site-header').classList.contains('is-condensed')")
                        expect(page.locator('header .nav')).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                        continue
                    expect(root).to_be_visible()
                    expect(page.locator('header .nav')).to_be_hidden()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                    if mode=='radial':
                        handle=root.locator('.mobile-nav-handle')
                        expect(handle).to_be_visible()
                        handle.evaluate("e=>e.blur()")
                        page.wait_for_function("()=>Number(getComputedStyle(document.querySelector('.mobile-nav-handle')).opacity)<=.3")
                        assert float(handle.evaluate("e=>getComputedStyle(e).opacity"))<=.3
                        handle.click()
                        expect(handle).to_have_attribute('aria-expanded','true')
                        visible=root.locator('.mobile-nav-arc a[tabindex="0"]')
                        assert visible.count()>=3
                        # Sample after the browser has painted the opened arc.
                        # Bounds remain strict; include hit-testing of each item.
                        page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                        for b in visible.all():
                            box=b.bounding_box()
                            assert box['x']>=-1 and box['x']+box['width']<=width+1 and box['y']>=-1 and box['y']+box['height']<=height+1,box
                            assert box['width']>=44 and box['height']>=44
                            assert b.evaluate("""e=>{const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}"""),box
                        page.screenshot(path=str(out/f'{engine}-radial-open-{width}x{height}.png'),animations='disabled')
                        page.keyboard.press('Escape')
                        expect(handle).to_have_attribute('aria-expanded','false')
                    else:
                        bar=root.locator('.mobile-nav-bar')
                        assert bar.locator('a').count()==5
                        for a in bar.locator('a').all():
                            box=a.bounding_box();assert box['width']>=43.9 and box['height']>=43.9,box
                        cookie=page.locator('.cookie-notice')
                        if cookie.is_visible():
                            cb,nb=cookie.bounding_box(),bar.bounding_box()
                            assert cb['y']+cb['height']<=nb['y']+1,(cb,nb)
                        page.evaluate("notice('Проверка нижних слоёв')")
                        toast=page.locator('#toast-root .toast')
                        expect(toast).to_be_visible()
                        tb,nb=toast.bounding_box(),bar.bounding_box()
                        assert tb['y']+tb['height']<=nb['y']+1,(tb,nb)
                        if cookie.is_visible():
                            cb=cookie.bounding_box()
                            assert tb['y']+tb['height']<=cb['y']+1,(tb,cb)
                    records.append({'mode':mode,'width':width,'height':height})
                    page.screenshot(path=str(out/f'{engine}-{mode}-{width}x{height}.png'),animations='disabled')
            page.evaluate("""()=>{window.__resizeEdgePointer=[];
              const record=e=>window.__resizeEdgePointer.push({type:e.type,pointerType:e.pointerType,
                handle:!!e.target.closest?.('.mobile-nav-handle'),x:e.clientX,y:e.clientY});
              for(const type of ['pointerdown','pointerup','pointercancel'])document.addEventListener(type,record,{capture:true});
            }""")
            page.set_viewport_size({'width':390,'height':844})
            handle=root.locator('.mobile-nav-handle')
            expect(handle).to_be_visible()
            b=handle.bounding_box();assert b is not None
            x=b['x']+b['width']/2;y=b['y']+b['height']/2
            page.mouse.move(x,y);page.mouse.down();page.mouse.move(22,340,steps=12);page.mouse.up()
            resize_events=page.evaluate('window.__resizeEdgePointer')
            assert resize_events and resize_events[0]['type']=='pointerdown' and resize_events[0]['handle'] and resize_events[0]['pointerType']=='mouse',resize_events
            assert resize_events[-1]['type']=='pointerup' and not any(e['type']=='pointercancel' for e in resize_events),resize_events
            expect(root).to_have_attribute('data-side','left')
            saved=page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1'))")
            assert saved['side']=='left' and 0<=saved['ratio']<=1
            page.reload()
            expect(page.locator('.mobile-navigation-settings')).to_be_visible()
            expect(root).to_have_attribute('data-mode','radial')
            expect(root).to_have_attribute('data-side','left')
            assert page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1'))")==saved
            handle.click()
            expect(handle).to_have_attribute('aria-expanded','true')
            center=root.locator('.mobile-nav-spin span')
            before=center.inner_text()
            page.keyboard.press('ArrowDown')
            assert center.inner_text()!=before
            for _ in range(4):page.keyboard.press('ArrowDown')
            expect(center).to_have_text(before)
            # Follow an actual arc from its centre item, not an arbitrary
            # vertical drag at an endpoint (which can be almost radial).
            import math
            names=['Главная','Вишлисты','Тайный Санта','Друзья','Профиль']
            def arc_points(direction):
                target=root.locator('.mobile-nav-arc a[aria-label="'+center.inner_text()+'"]')
                b=target.bounding_box();h=handle.bounding_box()
                cx=h['x']+h['width']/2;cy=h['y']+h['height']/2
                x=b['x']+b['width']/2;y=b['y']+b['height']/2
                radius=abs(x-cx);side=1 if x>cx else -1
                assert radius>=44,(b,h)
                points=[(x,y)]
                for i in range(1,13):
                    angle=math.radians(direction*70*i/12)
                    points.append((cx+side*radius*math.cos(angle),cy+radius*math.sin(angle)))
                return points
            def rotate_mouse(direction,expire_toast=False):
                before=names.index(center.inner_text())
                points=arc_points(direction)
                page.mouse.move(*points[0]);page.mouse.down()
                for index,point in enumerate(points[1:],1):
                    page.mouse.move(*point)
                    if expire_toast and index==4:
                        # Wait for the real 4.5-second notice lifetime while
                        # keeping the pointer pressed. No mocked geometry.
                        anchor=handle.bounding_box()
                        expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=6500)
                        page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                        assert handle.bounding_box()==anchor,(anchor,handle.bounding_box())
                page.mouse.up()
                expect(center).to_have_text(names[(before-2*direction)%5])
                expect(handle).to_have_attribute('aria-expanded','true')
                expect(page).to_have_url(re.compile('/profile$'))
            rotate_mouse(1)
            rotate_mouse(-1)
            page.keyboard.press('Escape')
            page.evaluate("notice('Проверка геометрии при исчезновении уведомления')")
            expect(page.locator('#toast-root .toast')).to_be_visible()
            handle.click();expect(handle).to_have_attribute('aria-expanded','true')
            page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
            rotate_mouse(1,expire_toast=True)
            rotate_mouse(-1)
            expect(page).to_have_url(re.compile('/profile$'))
            expect(handle).to_have_attribute('aria-expanded','true')
            page.keyboard.press('Escape')
            # Native route state remains shared with the existing header/router.
            handle.click()
            # On the short arc a target can be offscreen until rotated.
            friends=root.locator('.mobile-nav-arc [data-nav="/friends"]')
            expect(friends).to_be_visible()
            friends.click()
            expect(page).to_have_url(re.compile('/friends$'))
            search=page.locator('#social-search-form input[name=q]')
            search.click();expect(root).to_be_hidden()
            page.set_viewport_size({'width':390,'height':544});expect(root).to_be_hidden()
            search.blur();expect(root).to_be_visible()
            page.set_viewport_size({'width':390,'height':844})
            page.evaluate("contactDeveloperModal()");expect(root).to_be_hidden()
            page.keyboard.press('Escape');expect(root).to_be_visible()
            page.evaluate("nav('/profile')");expect(page.locator('.mobile-navigation-settings')).to_be_visible()
            page.locator('[data-nav-reset]').click()
            expect(root).to_have_attribute('data-side','right')
            assert page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1')).ratio")==.72
            if engine=='chromium':
                # Genuine browser touch input, not a synthetic click.
                client=ctx.new_cdp_session(page)
                b=handle.bounding_box();x=b['x']+b['width']/2;y=b['y']+b['height']/2
                client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                for i in range(1,9):
                    client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x+(24-x)*i/8,'y':y+(400-y)*i/8}]})
                client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                expect(root).to_have_attribute('data-side','left')
                expect(page.locator('.cookie-notice')).to_be_visible()
                handle.tap();expect(handle).to_have_attribute('aria-expanded','true')
                expect(page.locator('.cookie-notice')).to_be_hidden()
                for direction in (1,-1):
                    before=names.index(center.inner_text());points=arc_points(direction)
                    x,y=points[0]
                    client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                    for x,y in points[1:]:
                        client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':y}]})
                    client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    expect(center).to_have_text(names[(before-2*direction)%5])
                    expect(handle).to_have_attribute('aria-expanded','true')
                expect(handle).to_have_attribute('aria-expanded','true')
                expect(page).to_have_url(re.compile('/profile$'))
                expect(page.locator('#toast-root .toast')).to_have_count(0)
                # Deterministically sample the real Escape handler in its own
                # task, then again after the browser paints the restored cookie.
                # A deferred edge layout makes the immediately read hit point
                # stale. No sleeps, retries or widened tolerances.
                closed=handle.evaluate("""async el=>{
                  const point=()=>{const r=el.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}};
                  document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
                  const immediate=point();
                  await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                  const painted=point();
                  return {immediate,painted,hit:el.contains(document.elementFromPoint(immediate.x,immediate.y))};
                }""")
                expect(handle).to_have_attribute('aria-expanded','false')
                expect(page.locator('.cookie-notice')).to_be_visible()
                assert abs(closed['immediate']['x']-closed['painted']['x'])<=.5,closed
                assert abs(closed['immediate']['y']-closed['painted']['y'])<=.5,closed
                assert closed['hit'],closed
                x,y=closed['immediate']['x'],closed['immediate']['y']
                page.evaluate("""()=>{window.__edgePointer=[];
                  const record=e=>window.__edgePointer.push({type:e.type,pointerType:e.pointerType,
                    handle:!!e.target.closest?.('.mobile-nav-handle'),x:e.clientX,y:e.clientY});
                  for(const type of ['pointerdown','pointerup','pointercancel'])document.addEventListener(type,record,{capture:true});
                }""")
                client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                for i in range(1,9):
                    client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x+(366-x)*i/8,'y':y+(300-y)*i/8}]})
                client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                events=page.evaluate("window.__edgePointer")
                assert events and events[0]['type']=='pointerdown' and events[0]['handle'] and events[0]['pointerType']=='touch',events
                assert events[-1]['type']=='pointerup' and not any(e['type']=='pointercancel' for e in events),events
                assert root.get_attribute('data-side')=='right',(closed,events)
                saved=page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1'))")
                assert saved['side']=='right' and 0<=saved['ratio']<=1
                client.detach()
                page.reload()
                expect(root).to_have_attribute('data-side','right')
                assert page.evaluate("JSON.parse(localStorage.getItem('shursh-mobile-navigation-v1'))")==saved
            # Keep all existing gesture assertions and cover the additional
            # surface, the mirrored clockwise direction, and the touch guard.
            mini=page.locator('.mobile-nav-mini.mode-island')
            assert mini.evaluate("""e=>{const s=getComputedStyle(e,'::before');return s.content!=='none'&&s.borderRadius==='8px'&&s.position==='absolute'}""")
            page.evaluate("""()=>{window.__navTouchStarts=[];document.addEventListener('touchstart',e=>window.__navTouchStarts.push({handle:!!e.target.closest('.mobile-nav-handle'),prevented:e.defaultPrevented}));}""")
            client=ctx.new_cdp_session(page) if engine=='chromium' else None
            try:
                def vertical_drag(x,y,dy):
                    if client:
                        client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
                        for i in range(1,13):
                            client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':y+dy*i/12}]})
                        client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    else:
                        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,y+dy,steps=12);page.mouse.up()
                for side in ('left','right'):
                    page.locator('[data-nav-side="'+side+'"]').click()
                    expect(root).to_have_attribute('data-side',side)
                    handle.tap();expect(handle).to_have_attribute('aria-expanded','true')
                    assert page.evaluate("window.__navTouchStarts.some(e=>e.handle&&e.prevented)")
                    x=360 if side=='left' else 30
                    assert page.evaluate("x=>!!document.elementFromPoint(x,400).closest('.mobile-nav-shade')",x)
                    pitch=126*35*math.pi/180
                    for direction in (-1,1):
                        before=names.index(center.inner_text())
                        vertical_drag(x,400,direction*pitch*2)
                        expect(center).to_have_text(names[(before+direction*(1 if side=='left' else -1)*2)%5])
                        expect(handle).to_have_attribute('aria-expanded','true')
                        expect(page).to_have_url(re.compile('/profile$'))
                    b=handle.bounding_box();before=names.index(center.inner_text())
                    vertical_drag(b['x']+b['width']/2,b['y']+b['height']/2,-pitch)
                    expect(center).to_have_text(names[(before+(-1 if side=='left' else 1))%5])
                    expect(handle).to_have_attribute('aria-expanded','true')
                    page.touchscreen.tap(x,400)
                    expect(handle).to_have_attribute('aria-expanded','false')
                    expect(page).to_have_url(re.compile('/profile$'))
                page.evaluate("window.__navTouchStarts=[]")
                page.locator('.mobile-navigation-settings h2').tap()
                assert page.evaluate("window.__navTouchStarts.some(e=>!e.handle&&!e.prevented)")
            finally:
                if client:client.detach()
            # Keep the handle stable across the actual scroll-to-top threshold.
            # Exercise both sides, with and without a live toast, while preserving
            # the saved preference and real hit-testing.
            viewport=page.locator('#page-view')
            previous_min=viewport.evaluate('e=>e.style.minHeight')
            viewport.evaluate("e=>e.style.minHeight='2400px'")
            def assert_scroll_stability():
                saved=page.evaluate("localStorage.getItem('shursh-mobile-navigation-v1')")
                points=[]
                for y in (439,440,441,500,441,440,439):
                    page.evaluate('y=>scrollTo({top:y,behavior:"instant"})',y)
                    page.wait_for_function("visible=>document.querySelector('.scroll-to-top').classList.contains('is-visible')===visible",arg=y>440)
                    sample=handle.evaluate("""async e=>{
                      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                      const a=e.getBoundingClientRect(),b=document.querySelector('.scroll-to-top'),c=b.getBoundingClientRect();
                      const x=a.x+a.width/2,y=a.y+a.height/2;
                      return {scroll:scrollY,y,hit:e.contains(document.elementFromPoint(x,y)),overlap:b.classList.contains('is-visible')&&a.right>c.left&&a.left<c.right&&a.bottom>c.top&&a.top<c.bottom};
                    }""")
                    assert abs(sample['scroll']-y)<=1 and sample['hit'] and not sample['overlap'],sample
                    points.append(sample['y'])
                assert max(points)-min(points)<=.5,points
                assert page.evaluate("localStorage.getItem('shursh-mobile-navigation-v1')")==saved
            try:
                for side in ('left','right'):
                    page.locator('[data-nav-side="'+side+'"]').click()
                    expect(root).to_have_attribute('data-side',side)
                    expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=6500)
                    assert_scroll_stability()
                    page.evaluate("notice('Проверка прокрутки')")
                    expect(page.locator('#toast-root .toast')).to_be_visible()
                    assert_scroll_stability()
                    expect(page.locator('#toast-root .toast')).to_have_count(0,timeout=6500)
            finally:
                viewport.evaluate('(e,value)=>e.style.minHeight=value',previous_min)
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
            assert not errors,errors
        finally:ctx.close();browser.close()
    (out/f'{engine}-metrics.json').write_text(json.dumps(records,indent=2),encoding='utf-8')

def diagnose_winter_canvas_reload(play,engine,browser_https,out):
    """Failure-only comparison, never a substitute for the original UI test."""
    source=Path('public/app.js').read_text(encoding='utf-8')
    source=source[source.index('function avatarHatState('):source.index('// Theme permission and selection')]
    teardown='old.canvas.width=0;old.canvas.height=0;old.canvas.remove();'
    assert source.count(teardown)==1 and source.count('if(winterSnow)return;')==1
    variants={'original':source,
        'detach_then_shrink':source.replace(teardown,'old.canvas.remove();old.canvas.width=1;old.canvas.height=1;'),
        'without_canvas':source.replace('if(winterSnow)return;','return;')}
    report=[]
    path=out/f'{engine}-canvas-reload-diagnostic.json'
    probe_url=browser_https+'/__winter_canvas_probe__'
    browser=getattr(play,engine).launch(headless=True)
    try:
        for variant,code in variants.items():
            row={'variant':variant,'completed_cycles':0,'crashes':0,'stage':'setup'}
            ctx=None
            try:
                ctx=browser.new_context(ignore_https_errors=True,viewport={'width':320,'height':568},
                    has_touch=True,reduced_motion='no-preference',service_workers='block')
                page=ctx.new_page()
                def crashed(_):
                    row['crashes']+=1
                page.on('crash',crashed)
                html='<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><style>#winter-snow{position:fixed;inset:0;width:100%;height:100%;pointer-events:none}</style><body></body><script>'+code+'</script>'
                ctx.route(probe_url,lambda route:route.fulfill(content_type='text/html',body=html))
                page.goto(probe_url,timeout=8000)
                for _ in range(5):
                    row['stage']='start'
                    page.evaluate("document.documentElement.setAttribute('data-christmas','');syncWinterSnow()")
                    if variant!='without_canvas':
                        page.wait_for_function('winterSnow?.last>0',timeout=3000)
                    row['stage']='stop'
                    page.evaluate("document.documentElement.removeAttribute('data-christmas');syncWinterSnow()")
                    assert page.evaluate("winterSnow===null&&!document.querySelector('#winter-snow')")
                    row['stage']='reload'
                    page.reload(timeout=8000)
                    row['completed_cycles']+=1
                row['stage']='complete'
            except Exception as error:
                row['error_type']=type(error).__name__
                row['page_crashed']='Page crashed' in str(error)
            finally:
                report.append(row)
                path.write_text(json.dumps(report,indent=2),encoding='utf-8')
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception:
                        row['close_error']=True
                path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    finally:
        browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_christmas_mode_preference_and_layout(browser_https,application,engine,monkeypatch,capsys):
    """Both seasonal acceptance paths are mandatory, even if one fails."""
    if engine=='webkit':
        monkeypatch.setenv('DEBUG','pw:browser')
    errors=[]
    for season in ('winter','wonderland'):
        try:
            run_christmas_mode_preference_and_layout(browser_https,application,engine,monkeypatch,capsys,season=season)
        except Exception as error:
            error.add_note('season='+season)
            errors.append(error)
            if engine=='webkit' and 'Page crashed' in str(error):
                out=OUTPUT/'christmas-mode'
                if season=='wonderland':out=out/'wonderland'
                results=[]
                for variant in ('blur_before_reload','detach_before_zero','no_snow_raster'):
                    row={'variant':variant,'status':'running'}
                    results.append(row)
                    report=out/'webkit-full-app-reload-diagnostic.json'
                    report.write_text(json.dumps(results,indent=2),encoding='utf-8')
                    try:
                        run_christmas_mode_preference_and_layout(browser_https,application,engine,monkeypatch,capsys,
                                                                diagnostic_variant=variant,season=season)
                        row['status']='reloaded'
                    except Exception as probe_error:
                        row.update(status='failed',error_type=type(probe_error).__name__,
                                   page_crashed='Page crashed' in str(probe_error))
                    finally:
                        report.write_text(json.dumps(results,indent=2),encoding='utf-8')
    if errors:
        raise ExceptionGroup('Seasonal acceptance failed',errors)


def audit_wonderland_paint(page,out,stem):
    """Compare actual same-document geometry with the original CSS, not fixtures."""
    script=Path(__file__).with_name('wonderland-audit.js').read_text(encoding='utf-8')
    # Move off controls after the original screenshot; do not compare a
    # transient :hover/:active transform with the settled layout.
    page.mouse.move(1,1)
    result=page.evaluate(script)
    (out/f'{stem}-wonderland-ab.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    # Keep every report before the strict final gate. Diagnostic runs that
    # intentionally exit early must still fail immediately on a bad A/B.
    failures=validate_wonderland_ab(result)
    if failures and 'diagnostic' in out.parts:
        raise AssertionError((stem,failures,result))
    return result


def validate_wonderland_ab(result):
    failures=[]
    if not all(result.get(key) is True for key in ('clockGuard','stableBefore','sameNodes','sameScroll','sameFocus')):
        failures.append('unstable-clock-or-dom-focus-scroll')
    if result['failures'] or result['maxDelta']>.25:
        failures.append('geometry-or-style')
    if result['wonderland']:
        if not result['decoded'] or not all(row['width']>0 and row['height']>0 for row in result['decoded']):
            failures.append('image-decode')
    elif result['decoded']:
        failures.append('non-wonderland-theme-image')
    return failures


def audit_seasonal_contrast(page,out,stem,root='body'):
    """Archive real computed foreground/background bounds and explicit review gaps."""
    script=Path(__file__).with_name('contrast-audit.js').read_text(encoding='utf-8')
    rows=page.evaluate(script,root)
    assert rows,(stem,root)
    (out/f'{stem}-contrast-audit.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    audit_wonderland_paint(page,out,stem)
    return rows


def audit_winter_admin(browser,browser_https,owner,owner_id,engine,monkeypatch,out,season='winter'):
    """Use a real authenticated admin with server-selected winter theme."""
    from test_cloud import call
    path=f'/api/admin/users/{owner_id}/themes'
    original=call(owner,'GET',path).json['theme']
    ctx=None
    try:
        active=original
        if season not in active['available']:
            active=call(owner,'PATCH',path,{'theme':season,'enabled':True,'revision':active['revision']}).json['theme']
        if active['active']!=season:
            active=call(owner,'PATCH','/api/profile/theme',{'theme':season,'revision':active['revision']}).json['theme']
        assert active['active']==season
        with monkeypatch.context() as settings:
            settings.setenv('SHURSH_SUPPORT_MANAGED','1')
            ctx=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':900},
                                    service_workers='block',reduced_motion='reduce')
            page=ctx.new_page()
            page.goto(browser_https+'/')
            browser_login(page)
            expect(page.locator('html')).to_have_attribute('data-christmas','')
            cookie=page.locator('.cookie-notice button')
            if cookie.is_visible():cookie.click()
            routes=(('/admin','Центр управления'),('/admin/users','Пользователи'),
                    ('/admin/feedback','Обращения пользователей'),('/admin/audit','Журнал событий'),
                    ('/admin/support','Поддержка проекта'))
            failures=[]
            for width,height in ((320,568),(390,844),(1440,900)):
                page.set_viewport_size({'width':width,'height':height})
                for route,title in routes:
                    page.evaluate('route=>nav(route)',route)
                    expect(page.locator('main h1')).to_have_text(title)
                    expect(page.locator('html')).to_have_attribute('data-christmas','')
                    stem=f"{engine}-{width}-admin-{route.rsplit('/',1)[-1]}"
                    page.evaluate('()=>document.fonts.ready')
                    page.screenshot(path=str(out/f'{stem}.png'),full_page=True,animations='disabled',timeout=15000)
                    rows=audit_seasonal_contrast(page,out,stem,'body')
                    required=page.locator('main .page-hero :is(h1,h2,p,.section-label),main .admin-section-back .text-link,footer .pwa-install:visible')
                    assert required.count()>=2,(route,width)
                    pairs=required.evaluate_all("""els=>{
                        const lum=c=>c.match(/[\\d.]+/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
                        const colors=getComputedStyle(document.body).backgroundImage.match(/rgba?\\([^)]*\\)/g)||[];
                        const bases=colors.filter(c=>!c.startsWith('rgba(')).concat(getComputedStyle(document.body).backgroundColor);
                        return els.map(el=>{
                            const s=getComputedStyle(el),hero=el.closest('.page-hero'),a=lum(s.color);
                            return {label:el.textContent.trim(),color:s.color,
                                heroImage:hero?getComputedStyle(hero).backgroundImage:null,
                                heroColor:hero?getComputedStyle(hero).backgroundColor:null,
                                bodyColors:bases,ratio:Math.min(...bases.map(c=>{const b=lum(c);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);})),
                                minimum:parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.667&&parseInt(s.fontWeight)>=700)?3:4.5};
                        });
                    }""")
                    (out/f'{stem}-required-contrast.json').write_text(json.dumps(pairs,ensure_ascii=False,indent=2),encoding='utf-8')
                    for pair in pairs:
                        assert pair['heroImage'] in (None,'none') and pair['heroColor'] in (None,'rgba(0, 0, 0, 0)'),(route,width,pair)
                        assert pair['ratio']>=pair['minimum'],(route,width,pair)
                    # Explicitly require the previously missing elements to
                    # appear in the report, not merely in a screenshot.
                    assert any(row['tag']=='H1' and row['label']==title for row in rows),(route,width)
                    assert not [row for row in rows if row['status']=='fail' and ('Все разделы' in row['label'] or row['tag']=='H1')],(route,width,rows)
                    geometry=page.evaluate("""()=>{
                        const vw=innerWidth,root=document.documentElement;
                        const outside=[];
                        for(const el of document.querySelectorAll('body *')){
                            const r=el.getBoundingClientRect();
                            if(!r.width||!r.height||r.right<=vw+2&&r.left>=-2)continue;
                            let clipped=false;
                            for(let p=el.parentElement;p&&p!==document.body;p=p.parentElement){
                                const s=getComputedStyle(p),b=p.getBoundingClientRect();
                                if(/hidden|clip|auto|scroll/.test(s.overflowX)&&b.left>=-2&&b.right<=vw+2){clipped=true;break;}
                            }
                            if(!clipped)outside.push({tag:el.tagName,cls:el.className.toString().slice(0,160),
                                text:el.textContent.trim().slice(0,60),left:r.left,right:r.right,width:r.width,
                                position:getComputedStyle(el).position,overflow:getComputedStyle(el).overflowX});
                        }
                        const table=document.querySelector('.admin-users-table-scroll');
                        return {width:vw,scrollWidth:root.scrollWidth,bodyWidth:document.body.scrollWidth,
                            outside:outside.slice(0,60),table:table?{client:table.clientWidth,scroll:table.scrollWidth,overflow:getComputedStyle(table).overflowX}:null};
                    }""")
                    (out/f'{stem}-geometry.json').write_text(json.dumps(geometry,ensure_ascii=False,indent=2),encoding='utf-8')
                    if geometry['scrollWidth']>width+2:
                        failures.append({'route':route,'width':width,'geometry':geometry})
                    if route=='/admin/users' and width<761:
                        assert geometry['table'] and geometry['table']['scroll']>geometry['table']['client'] and geometry['table']['overflow']=='auto',geometry
                        scroller=page.locator('.admin-users-table-scroll')
                        assert scroller.evaluate("el=>{el.scrollLeft=el.scrollWidth;const ok=el.scrollLeft>0;el.scrollLeft=0;return ok;}"),geometry
                page.evaluate("nav('/admin/users')")
                expect(page.locator('main h1')).to_have_text('Пользователи')
                theme=page.locator('[data-user-theme]').first
                expect(theme).to_be_visible()
                theme.click()
                expect(page.locator('.modal')).to_be_visible()
                stem=f'{engine}-{width}-admin-theme-modal'
                page.locator('.modal').screenshot(path=str(out/f'{stem}.png'),animations='disabled')
                audit_seasonal_contrast(page,out,stem,'#modal-root .modal')
                page.keyboard.press('Escape')
                expect(page.locator('.modal')).to_have_count(0)
            # Finish collecting every admin page before failing the existing
            # strict no-overflow condition. No failing layout is accepted.
            assert not failures,failures
    finally:
        if ctx is not None:ctx.close()
        state=call(owner,'GET',path).json['theme']
        if season not in original['available'] and season in state['available']:
            state=call(owner,'PATCH',path,{'theme':season,'enabled':False,'revision':state['revision']}).json['theme']
        if original['active']!=state['active']:
            call(owner,'PATCH','/api/profile/theme',{'theme':original['active'],'revision':state['revision']})


def run_christmas_mode_preference_and_layout(browser_https,application,engine,monkeypatch,capsys,diagnostic_variant=None,season='winter'):
    """Server-owned access, account preference and the seasonal rendering hooks."""
    from test_cloud import login,call,IDS
    from cloud import db
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    owner=login(application)
    member=login(application,'other@example.test')
    uid=str(IDS['other@example.test'])
    path=f'/api/admin/users/{uid}/themes'
    eid=call(member,'POST','/api/santas',{'title':'Winter UI fixture'},201).json['id']
    lid=call(member,'POST','/api/lists',{'title':'Зимние желания','occasion':'Новый год'},201).json['id']
    call(member,'POST',f'/api/lists/{lid}/wishes',{'title':'Подарок к празднику'},201)
    png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAU0lEQVR4nGP8/uY6Ay0BE01NH7Vg1AKqABbilb441A5nS9hVEqlr6AfRQMTBHPd0rEp9qhUIqknZORNNZOgH0agFoxaMWjBqwWCwgHG06Tj8LQAA5BoN6M6BEwYAAAAASUVORK5CYII='
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Winter photo','image_data':png},201)
    call(member,'POST',f'/api/santas/{eid}/my-wishes',{'title':'Winter wish'},201)
    out=OUTPUT/'christmas-mode'
    if season=='wonderland':out=out/'wonderland'
    permission_field='theme_enabled' if season=='winter' else 'wonderland_enabled'
    grant_label='Зимняя доступна' if season=='winter' else 'Wonderland доступна'
    if diagnostic_variant:
        out=out/'diagnostic'/diagnostic_variant
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    original=call(member,'GET','/api/profile/me').json['profile']
    owner_original=call(owner,'GET','/api/profile/me').json['profile']
    def reset_disposable_viewport_quota():
        # Independent device scenarios share the same loopback IP in CI.
        # Keep production throttling active throughout each scenario.
        # Never execute cleanup against a hosted or differently named database.
        import os
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
        dsn=os.environ['SHURSH_DATABASE_URL']
        cfg=conninfo_to_dict(dsn)
        assert cfg.get('host') in ('localhost','127.0.0.1') and cfg.get('dbname')=='shursh_ci'
        with psycopg.connect(dsn) as con:
            con.execute('DELETE FROM public.app_rate_limits')

    call(member,'PATCH','/api/profile/me',{'hat_color':'red','hat_position':'left','hat_enabled':False})
    call(owner,'PATCH','/api/profile/me',{'hat_color':'green','hat_position':'right','hat_enabled':True})
    owner_id=str(IDS['owner@example.test'])
    friend_list=call(owner,'POST','/api/lists',{'title':'Winter friend wishlist','visibility':'link'},201).json['id']
    with db.transaction(write=True) as con:
        old_friend=con.execute('SELECT * FROM friendships WHERE user_low=? AND user_high=?',(owner_id,uid)).fetchone()
        old_friend=dict(old_friend) if old_friend else None
        con.execute("""INSERT INTO friendships(user_low,user_high,requested_by,status)
            VALUES(?,?,?,'accepted') ON CONFLICT(user_low,user_high) DO UPDATE SET status='accepted'""",(owner_id,uid,owner_id))
        con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            try:
                if not diagnostic_variant:
                    reset_disposable_viewport_quota()
                    audit_winter_admin(browser,browser_https,owner,owner_id,engine,monkeypatch,out,season=season)
                    reset_disposable_viewport_quota()
                admin_ctx=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':900},service_workers='block',reduced_motion='reduce')
                manager=admin_ctx.new_page()
                manager.goto(browser_https+'/')
                browser_login(manager)
                manager.evaluate("nav('/admin/users')")
                grant=manager.locator('[data-user-theme="'+uid+'"]')
                expect(grant).to_have_text('Базовые')
                grant.click()
                expect(manager.locator('.modal')).to_be_visible()
                manager.locator('label.shursh-checkbox').filter(has=manager.locator('[name='+permission_field+']')).click()
                manager.locator('.modal button[type=submit]').click()
                expect(grant).to_have_text(grant_label)
                manager.screenshot(path=str(out/f'{engine}-admin-themes.png'),animations='disabled')
                viewports=((320,568),) if diagnostic_variant else ((320,568),(390,844),(1440,900))
                for width,height in viewports:
                    reset_disposable_viewport_quota()
                    call(member,'PATCH','/api/profile/me',{'hat_color':'red','hat_position':'left','hat_enabled':False})
                    call(owner,'PATCH','/api/profile/me',{'hat_color':'green','hat_position':'right','hat_enabled':True})
                    ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':height},
                        has_touch=width<=390,reduced_motion='no-preference',service_workers='block')
                    try:
                        if diagnostic_variant in ('detach_before_zero','no_snow_raster'):
                            # Intercept only this diagnostic browser's local JS response.
                            # The normal test and repository application source are unchanged.
                            source=Path('public/app.js').read_text(encoding='utf-8')
                            if diagnostic_variant=='detach_before_zero':
                                before='old.canvas.width=0;old.canvas.height=0;old.canvas.remove();'
                                after='old.canvas.remove();old.canvas.width=0;old.canvas.height=0;'
                            else:
                                before='for(const f of state.particles)drawWinterFlake(ctx,f);'
                                after='/* diagnostic only: skip rasterizing snow, retain lifecycle */'
                            assert source.count(before)==1
                            modified=source.replace(before,after)
                            def serve_probe_script(route):
                                response=route.fetch()
                                assert response.ok
                                route.fulfill(response=response,body=modified)
                            ctx.route(re.compile(r'/app\.js(?:\?|$)'),serve_probe_script)
                        page=ctx.new_page()
                        errors=[]
                        crash_trace=[]
                        page.on('crash',lambda _:crash_trace.append('crash'))
                        def stage(label):
                            with capsys.disabled():
                                print(f'WINTER_ACCEPTANCE {engine}/{width}/{diagnostic_variant or "acceptance"}: {label}',flush=True)
                            if diagnostic_variant:
                                (out/'stage.json').write_text(json.dumps({'stage':label,'crashes':crash_trace}),encoding='utf-8')
                        page.on('pageerror',lambda err:errors.append(str(err)))
                        seasonal_requests=[]
                        page.on('request',lambda req:seasonal_requests.append(req.url) if '/art/crayon/winter-' in req.url or '/art/wonderland/' in req.url else None)
                        page.goto(browser_https+'/')
                        expect(page.locator('.hero-copy h1')).to_be_visible()
                        assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                        expect(page.locator('[data-theme-choice]')).to_have_count(0)
                        page.locator('.cookie-notice button').click()
                        page.evaluate("()=>Promise.race([document.fonts.ready,new Promise((_,reject)=>setTimeout(()=>reject(new Error('font readiness timeout')),8000))])")
                        assert not seasonal_requests,seasonal_requests
                        audit_wonderland_paint(page,out,f'{engine}-{width}-base-landing')
                        assert not seasonal_requests,seasonal_requests
                        page.screenshot(path=str(out/f'{engine}-{width}-base-landing.png'),animations='disabled')
                        # Every device starts with the account choice, not localStorage.
                        state=call(owner,'GET',path).json['theme']
                        if state['active']!=season:
                            call(member,'PATCH','/api/profile/theme',{'theme':season,'revision':state['revision']})
                        browser_login(page,'other@example.test')
                        expect(page.locator('html')).to_have_attribute('data-christmas','')
                        assert page.evaluate("()=>document.documentElement.hasAttribute('data-wonderland')")== (season=='wonderland')
                        composition={}
                        def absent_decor(selector):
                            return page.locator(selector).first.evaluate("""el=>{
                                const banned=/winter-(?:garland|fir|berries|icicles|snowdrift|lantern|stocking)/;
                                const nodes=[el,...el.querySelectorAll('*')].filter(n=>n.getClientRects().length);
                                return nodes.every(n=>[null,'::before','::after'].every(p=>{
                                    const s=getComputedStyle(n,p);
                                    return !banned.test(s.backgroundImage)&&s.animationName!=='shursh-winter-snow';
                                }));
                            }""")
                        def check_snow():
                            canvas=page.locator('#winter-snow')
                            expect(canvas).to_have_count(1)
                            page.wait_for_function("()=>winterSnow?.last>0",timeout=5000)
                            assert canvas.evaluate("""el=>{
                                const r=el.getBoundingClientRect(),s=getComputedStyle(el),particles=winterSnow.particles;
                                return s.position==='fixed'&&s.pointerEvents==='none'&&r.x===0&&r.y===0&&
                                  Math.abs(r.width-document.documentElement.clientWidth)<=1&&Math.abs(r.height-innerHeight)<=1&&
                                  el.width*el.height<=2400000&&particles.length<=73&&
                                  new Set(particles.map(f=>f.layer)).size===7&&
                                  new Set(particles.map(f=>JSON.stringify(f.lines))).size===particles.length;
                            }""")
                        def check_hat(locator,color='red',position='left',enabled=None,geometry=None):
                            if enabled is None: enabled=position!='none'
                            expect(locator).to_have_attribute('data-hat-color',color)
                            expect(locator).to_have_attribute('data-hat-position',position)
                            expect(locator).to_have_attribute('data-hat-enabled',str(enabled).lower())
                            assert locator.evaluate("""(el,arg)=>{
                                const style=getComputedStyle(el,'::after'),r=el.getBoundingClientRect();
                                if(!arg.enabled)return style.content==='none'||style.content==='normal';
                                const x=parseFloat(style.left),y=parseFloat(style.top),w=parseFloat(style.width),h=parseFloat(style.height);
                                const expected=arg.geometry||{x:({left:0,center:21,right:42})[arg.position],y:-18,angle:({left:-15,center:0,right:15})[arg.position]};
                                const matrix=new DOMMatrix(style.transform==='none'?'matrix(1,0,0,1,0,0)':style.transform);
                                const actual=Math.atan2(matrix.b,matrix.a)*180/Math.PI;
                                return style.backgroundImage.includes('winter-hat-'+el.dataset.hatColor+'.webp')&&
                                  style.pointerEvents==='none'&&Math.abs(w/r.width-.58)<.05&&Math.abs(h/r.height-.58)<.05&&
                                  Math.abs(x/r.width-expected.x/100)<.06&&Math.abs(y/r.height-expected.y/100)<.06&&
                                  Math.abs(Math.sin((actual-expected.angle)*Math.PI/360))<.035;
                            }""",{'position':position,'enabled':enabled,'geometry':geometry})
                        def capture(name,selector):
                            expect(page.locator(selector).first).to_be_visible()
                            page.evaluate("()=>Promise.race([document.fonts.ready,new Promise((_,reject)=>setTimeout(()=>reject(new Error('font readiness timeout')),8000))])")
                            page.evaluate("""async()=>{
                                const root=document.querySelector('#page-view');
                                const urls=new Set();
                                for(const el of [root,...root.querySelectorAll('*')]){
                                    if(!el.getClientRects().length)continue;
                                    for(const pseudo of [null,'::before','::after']){
                                        const bg=getComputedStyle(el,pseudo).backgroundImage;
                                        for(const m of bg.matchAll(/url\(["']?([^"')]+)["']?\)/g)){
                                            if(m[1].includes('/art/crayon/winter-')||m[1].includes('/art/wonderland/'))urls.add(m[1]);
                                        }
                                    }
                                }
                                await Promise.race([Promise.all([...urls].map(async url=>{const img=new Image();img.src=url;await img.decode()})),new Promise((_,reject)=>setTimeout(()=>reject(new Error('winter background decode timeout')),8000))]);
                            }""")
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                            assert absent_decor('#page-view'),name
                            check_snow()
                            if name in ('wishlists','friends','santas','santa-game','profile'):
                                heading=page.locator({'profile':'.social-page-heading','santa-game':'.santa-game-hero'}.get(name,'.page-hero')).first
                                composition[name]=heading.evaluate("el=>getComputedStyle(el).backgroundImage")
                            if name in ('dashboard','dashboard-reload','winter-landing-fixture'):
                                art=page.locator('.hero-stage' if name=='winter-landing-fixture' else '.dashboard-welcome-art')
                                assert art.evaluate("""(el,arg)=>{
                                    const s=getComputedStyle(el,'::before');
                                    const mask=s.maskImage||s.webkitMaskImage||'none';
                                    if(arg.season==='winter')return mask!=='none'&&s.backgroundImage.includes('winter-')&&!s.backgroundImage.includes('/art/wonderland/');
                                    return s.backgroundImage.includes('/art/wonderland/shurshik-gift.webp')&&
                                      (arg.landing?mask!=='none':mask==='none')&&s.backgroundSize==='contain';
                                }""",{'landing':name=='winter-landing-fixture','season':season}),name
                                if name!='winter-landing-fixture':
                                    assert art.evaluate("el=>getComputedStyle(el).backgroundImage==='none'")
                            page.evaluate("scrollTo({top:0,behavior:'instant'})")
                            page.screenshot(path=str(out/f'{engine}-{width}-{name}.png'),animations='disabled',timeout=15000)
                            audit_seasonal_contrast(page,out,f'{engine}-{width}-{name}')
                            if name in ('wishlists','wishlist-detail','santas'):
                                selectors={'wishlists':'.wishlist-view-tabs button,.wishlist-filters button',
                                           'wishlist-detail':'.detail-actions .note,.detail-actions .btn-soft:not(:disabled)',
                                           'santas':'.santa-state-tabs button'}[name]
                                fixed=page.locator(selectors).evaluate_all("""els=>els.map(el=>{
                                    const s=getComputedStyle(el),selected=el.matches('[aria-selected=true],[aria-pressed=true]');
                                    return {text:el.textContent.trim(),color:s.color,background:s.backgroundColor,selected,
                                      soft:el.matches('.btn-soft'),note:el.matches('.note')};
                                })""")
                                assert fixed,(name,selectors)
                                for row in fixed:
                                    expected='rgb(35, 59, 44)' if row['selected'] or row['soft'] else 'rgb(241, 231, 204)' if row['note'] else 'rgb(255, 245, 223)'
                                    assert row['color']==expected,(name,row)
                                    if row['soft']:assert row['background']=='rgb(255, 245, 223)',row
                                (out/f'{engine}-{width}-{name}-contrast-fixed.json').write_text(json.dumps(fixed,ensure_ascii=False,indent=2),encoding='utf-8')
                            stage('captured '+name)
                        capture('dashboard','.dashboard-welcome')
                        check_hat(page.locator('.header-avatar'),enabled=False)
                        snow_toggle=page.locator('[data-winter-snow-toggle]')
                        expect(snow_toggle).to_be_visible()
                        expect(snow_toggle).to_have_attribute('aria-pressed','true')
                        assert snow_toggle.evaluate("el=>el.nextElementSibling.classList.contains('header-bell') && getComputedStyle(el).borderTopWidth==='0px'")
                        page.evaluate('window.__offSnow=winterSnow')
                        snow_toggle.click()
                        expect(snow_toggle).to_have_attribute('aria-pressed','false')
                        expect(page.locator('#winter-snow')).to_have_count(0)
                        assert page.evaluate("winterSnow===null&&window.__offSnow.particles.length===0&&window.__offSnow.canvas.width===0&&document.documentElement.hasAttribute('data-christmas')")
                        page.evaluate('delete window.__offSnow')
                        page.reload()
                        expect(snow_toggle).to_have_attribute('aria-pressed','false')
                        expect(page.locator('#winter-snow')).to_have_count(0)
                        snow_toggle.click()
                        check_snow()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                        # Measure real page rendering separately from isolated particle tests.
                        snow_metrics=page.evaluate("""()=>new Promise(resolve=>{
                            const start=performance.now(),gaps=[];let last=winterSnow.last,raf=0,frames=0;
                            function step(now){
                                raf++;
                                const s=winterSnow;
                                if(!s){resolve({stopped:true});return;}
                                if(s.last!==last){gaps.push(s.last-last);last=s.last;frames++;}
                                if(now-start<1200){requestAnimationFrame(step);return;}
                                const p=s.particles,ms=now-start,ordered=gaps.sort((a,b)=>a-b);
                                resolve({duration_ms:ms,raf_fps:raf*1000/ms,snow_fps:frames*1000/ms,
                                    p95_gap_ms:ordered[Math.max(0,Math.ceil(ordered.length*.95)-1)]??null,
                                    particles:p.length,layers:new Set(p.map(f=>f.layer)).size,
                                    unique_geometry:new Set(p.map(f=>JSON.stringify(f.lines))).size,
                                    unique_speed:new Set(p.map(f=>f.speed)).size,
                                    canvas_pixels:s.canvas.width*s.canvas.height,
                                    rgba_single_buffer_bytes:s.canvas.width*s.canvas.height*4,
                                    js_heap_used_bytes:performance.memory?.usedJSHeapSize??null});
                            }
                            requestAnimationFrame(step);
                        })""")
                        (out/f'{engine}-{width}-snow-runtime.json').write_text(json.dumps(snow_metrics,indent=2),encoding='utf-8')
                        assert not snow_metrics.get('stopped') and snow_metrics['snow_fps']>0,snow_metrics
                        assert snow_metrics['layers']==7 and snow_metrics['unique_geometry']==snow_metrics['unique_speed']==snow_metrics['particles'],snow_metrics
                        assert snow_metrics['canvas_pixels']<=2400000,snow_metrics
                        page.evaluate('window.__snowCanvas=document.querySelector("#winter-snow")')
                        # The public landing remains base by design. Render its real
                        # component with the already-authorized test account solely
                        # to capture a seasonal visual fixture, not a public route.
                        page.evaluate("home()")
                        capture('winter-landing-fixture','.hero-copy h1')
                        assert page.evaluate('window.__snowCanvas===document.querySelector("#winter-snow")')
                        page.reload()
                        capture('dashboard-reload','.dashboard-welcome')
                        page.evaluate("nav('/lists')")
                        capture('wishlists','.wishlists-page .page-hero')
                        page.locator('[data-wishlist-view=friends]').click()
                        stack=page.locator('.friend-stack-heading[href="/users/'+owner_id+'"] .friend-stack-avatar')
                        check_hat(stack,'green','right')
                        page.screenshot(path=str(out/f'{engine}-{width}-friend-wishlists.png'),animations='disabled')
                        page.locator('[data-wishlist-view=mine]').click()
                        page.evaluate("p=>nav(p)",'/list/'+str(lid))
                        capture('wishlist-detail','.detail-top')
                        page.evaluate("nav('/friends')")
                        capture('friends','#social-search-form')
                        check_hat(page.locator('.social-person[data-person-id="'+owner_id+'"] .winter-avatar'),'green','right')
                        page.evaluate("p=>nav(p)",'/users/'+owner_id)
                        expect(page.locator('.profile-main-card .profile-emoji')).to_be_visible()
                        check_hat(page.locator('.profile-main-card .profile-emoji'),'green','right')
                        page.screenshot(path=str(out/f'{engine}-{width}-friend-profile.png'),animations='disabled')
                        call(owner,'PATCH','/api/profile/me',{'hat_enabled':False})
                        page.reload()
                        check_hat(page.locator('.profile-main-card .profile-emoji'),'green','right',False)
                        assert page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                        call(owner,'PATCH','/api/profile/me',{'hat_enabled':True})
                        page.evaluate("nav('/santas')")
                        capture('santas','.page-hero:has(>.santa-actions-row)')
                        page.evaluate("p=>nav(p)",'/santa/'+str(eid))
                        capture('santa-game','.santa-game-hero')
                        landscape=page.locator('.santa-game-hero .santa-hero-landscape')
                        assert landscape.evaluate("el=>getComputedStyle(el).overflow==='hidden'")
                        check_hat(page.locator('.person-row .winter-avatar').first,enabled=False)
                        assert page.locator('.santa-game-hero').evaluate("""el=>{
                            const r=el.getBoundingClientRect(),s=el.querySelector('.santa-status-glass'),d=el.querySelector('.santa-game-info p');
                            const a=s.getBoundingClientRect(),b=d.getBoundingClientRect();
                            return a.top>=b.bottom-1&&a.bottom<=r.bottom+1&&getComputedStyle(s).backdropFilter.includes('blur');
                        }""")
                        page.evaluate("window.__expiredSnow=winterSnow")
                        page.emulate_media(reduced_motion='reduce')
                        expect(page.locator('#winter-snow')).to_have_count(0)
                        assert page.evaluate("winterSnow===null&&window.__expiredSnow.particles.length===0&&window.__expiredSnow.canvas.width===0")
                        page.evaluate("delete window.__expiredSnow")
                        page.emulate_media(reduced_motion='no-preference')
                        expect(page.locator('#winter-snow')).to_have_count(1)
                        check_snow()
                        page.evaluate("nav('/profile')")
                        expect(page.locator('.profile-main-card .profile-emoji')).to_be_visible()
                        check_hat(page.locator('.profile-main-card .profile-emoji'),enabled=False)
                        page.evaluate("/* Diagnostic only; no application state or event propagation changes. */\n() => {\n  window.__ci661ProfileTrace?.stop();\n  const rows = [], limit = 160;\n  const selector = '[data-profile-tab-choice],#profile-pane-profile,#profile-pane-customization,[data-theme-settings]';\n  let originalRoot = document.querySelector('#page-view > main[data-profile-view]');\n  let originalButton = originalRoot?.querySelector('[data-profile-tab-choice=customization]');\n  const describe = el => {\n    if (!(el instanceof Element)) return null;\n    return {tag: el.tagName, id: el.id || null, cls: typeof el.className === 'string' ? el.className.slice(0,100) : null,\n      tab: el.getAttribute('data-profile-tab-choice'), connected: el.isConnected};\n  };\n  const describeState = el => {\n    if (!el) return null;\n    const r=el.getBoundingClientRect(), s=getComputedStyle(el);\n    return {...describe(el), hidden:el.hidden, hiddenAncestor:describe(el.closest('[hidden]')),\n      display:s.display, visibility:s.visibility, pointerEvents:s.pointerEvents,\n      rect:[r.x,r.y,r.width,r.height].map(v=>Math.round(v*10)/10), selected:el.getAttribute('aria-selected')};\n  };\n  const snapshot = () => {\n    const root=document.querySelector('#page-view > main[data-profile-view]');\n    const tab=root?.querySelector('[data-profile-tab-choice=customization]');\n    const theme=typeof currentUser!=='undefined'?currentUser?.theme:null;\n    return {profileRoute:location.pathname==='/profile', sameRoot:root===originalRoot,\n      sameButton:tab===originalButton, originalButtonConnected:!!originalButton?.isConnected,\n      activeTab:typeof profileCustomizationTab==='undefined'?null:profileCustomizationTab,\n      renderToken:typeof lastRenderToken==='undefined'?null:lastRenderToken,\n      sessionEpoch:typeof ownerSessionEpoch==='undefined'?null:ownerSessionEpoch,\n      renderedTab:typeof renderedOwnerTab==='undefined'?null:renderedOwnerTab,\n      theme:theme?{winterGranted:theme.available?.includes('winter')===true,active:theme.active,revision:theme.revision}:null,\n      christmas:document.documentElement.hasAttribute('data-christmas'),\n      tab:describeState(tab), pane:describeState(root?.querySelector('#profile-pane-customization')),\n      themePanel:describeState(root?.querySelector('[data-theme-settings]')),\n      profilePane:describeState(root?.querySelector('#profile-pane-profile'))};\n  };\n  const push=(kind,detail={})=>{ if(rows.length===limit) rows.shift();rows.push({kind,t:Math.round(performance.now()),...detail}); };\n  const events=['pointerdown','pointerup','pointercancel','mousedown','mouseup','click','keydown'];\n  const listener=phase=>e=>{\n    const target=e.target instanceof Element?e.target:null;\n    const point=typeof e.clientX==='number' ? [e.clientX,e.clientY]:null;\n    const hit=point?document.elementFromPoint(...point):null;\n    push('event',{phase,type:e.type,target:describe(target),tab:describe(target?.closest('[data-profile-tab-choice]')),\n      hit:describe(hit),trusted:e.isTrusted,defaultPrevented:e.defaultPrevented,\n      ...(point?{point}:{}),state:snapshot()});\n  };\n  const capture=listener('capture'),bubble=listener('bubble');\n  for(const name of events){document.addEventListener(name,capture,true);document.addEventListener(name,bubble,false);}\n  const observer=new MutationObserver(records=>{\n    const relevant=records.filter(r=>{\n      const target=r.target instanceof Element?r.target:r.target.parentElement;\n      if(r.type==='attributes')return target?.matches(selector)||target===document.documentElement;\n      return [...r.addedNodes,...r.removedNodes].some(n=>n instanceof Element&&(n.matches(selector)||n.querySelector(selector)));\n    });\n    if(relevant.length)push('mutation',{records:relevant.slice(0,15).map(r=>({type:r.type,attribute:r.attributeName,target:describe(r.target),old:r.type==='attributes'?r.oldValue:null})),state:snapshot()});\n  });\n  observer.observe(document.documentElement,{subtree:true,childList:true,attributes:true,attributeOldValue:true,attributeFilter:['hidden','aria-selected','data-christmas']});\n  let requests=null;\n  try {\n    requests=new PerformanceObserver(list=>{for(const r of list.getEntries()){\n      const u=new URL(r.name,location.href);\n      if(u.origin===location.origin&&['/api/profile/me','/api/me','/api/notifications'].includes(u.pathname))\n        push('api',{path:u.pathname,start:Math.round(r.startTime),duration:Math.round(r.duration),state:snapshot()});\n    }});\n    requests.observe({entryTypes:['resource']});\n  } catch(_) { requests=null; }\n  window.__ci661ProfileTrace={snapshot,rows,stop(){observer.disconnect();requests?.disconnect();for(const name of events){document.removeEventListener(name,capture,true);document.removeEventListener(name,bubble,false);}}};\n  push('before',{state:snapshot()});\n}\n")
                        try:
                            page.locator('[data-profile-tab-choice=customization]').click()
                            panel=page.locator('[data-theme-settings]')
                            expect(panel).to_be_visible()
                            expect(page.locator('#profile-pane-profile')).to_be_hidden()
                        finally:
                            try:
                                trace=page.evaluate("()=>({final:window.__ci661ProfileTrace.snapshot(),events:window.__ci661ProfileTrace.rows})")
                                (out/f'{engine}-{width}-profile-tab-trace.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding='utf-8')
                                page.screenshot(path=str(out/f'{engine}-{width}-profile-tab-trace.png'),animations='disabled',timeout=15000)
                            except Exception as diagnostic_error:
                                print("CI661 trace unavailable:",type(diagnostic_error).__name__,flush=True)
                            finally:
                                try:page.evaluate("()=>window.__ci661ProfileTrace?.stop()")
                                except Exception:pass
                        enable=page.locator('[data-hat-enable]')
                        expect(enable).to_have_attribute('aria-pressed','false')
                        enable.click()
                        expect(enable).to_have_attribute('aria-pressed','true')
                        check_hat(page.locator('.header-avatar'))
                        # Every explicit choice is saved to the server and reflected
                        # by both the large profile avatar and the small header.
                        color=page.locator('[data-hat-field=hat_color][data-hat-choice=cream]')
                        color.click()
                        expect(color).to_have_attribute('aria-pressed','true')
                        for position in ('center','right','none','left'):
                            choice=page.locator('[data-hat-field=hat_position][data-hat-choice='+position+']')
                            choice.click()
                            expect(choice).to_have_attribute('aria-pressed','true')
                            check_hat(page.locator('.header-avatar'),'cream',position)
                            check_hat(page.locator('.profile-main-card .profile-emoji'),'cream',position)
                            check_hat(page.locator('.customization-preview'),'cream',position)
                        persisted=call(member,'GET','/api/profile/me').json['profile']
                        assert persisted['hat_color']=='cream' and persisted['hat_position']=='left' and persisted['hat_enabled']
                        # Actual mouse drag, angular drag and a cancelled touch-pointer gesture.
                        drag=page.locator('[data-hat-gesture=move]')
                        # Center the whole editor, not just the moving handle: the latter can
                        # be technically in the viewport but under fixed mobile navigation.
                        drag.evaluate("el=>el.closest('[data-hat-stage]').scrollIntoView({block:'center',behavior:'instant'})")
                        page.wait_for_function("""()=>{
                            const el=document.querySelector('[data-hat-gesture=move]'),r=el.getBoundingClientRect();
                            return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                        }""",timeout=5000)
                        page.evaluate("""()=>{
                            window.__hatPointerTrace=[];
                            for(const type of ['pointerdown','pointermove','pointerup','pointercancel','lostpointercapture']){
                                document.addEventListener(type,e=>{
                                    if(window.__hatPointerTrace.length<100)window.__hatPointerTrace.push({type,x:e.clientX,y:e.clientY,
                                        target:e.target.closest?.('[data-hat-gesture]')?.dataset.hatGesture||e.target.tagName,
                                        pending:!!profileHatPending,gesture:!!profileHatGesture});
                                },true);
                            }
                        }""")
                        box=drag.bounding_box()
                        stage_box=page.locator('[data-hat-stage]').bounding_box()
                        page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
                        page.mouse.down()
                        page.mouse.move(box['x']+box['width']/2+stage_box['width']*.24,box['y']+box['height']/2+stage_box['height']*.10,steps=6)
                        page.mouse.up()
                        try:
                            page.wait_for_function("()=>currentUser.hat_transform?.x>=20 && !profileHatPending",timeout=5000)
                        except Exception:
                            evidence=page.evaluate("()=>({trace:window.__hatPointerTrace,transform:currentUser.hat_transform,status:document.querySelector('[data-hat-status]')?.textContent})")
                            (out/f'{engine}-{width}-hat-drag-failure.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
                            page.screenshot(path=str(out/f'{engine}-{width}-hat-drag-failure.png'),animations='disabled')
                            raise
                        (out/f'{engine}-{width}-hat-drag.json').write_text(json.dumps(page.evaluate("window.__hatPointerTrace"),indent=2),encoding='utf-8')
                        moved=call(member,'GET','/api/profile/me').json['profile']['hat_transform']
                        assert abs(moved['x']-24)<=2 and abs(moved['y']+8)<=2,moved
                        rotate=page.locator('[data-hat-gesture=rotate]')
                        rotate.evaluate("el=>el.closest('[data-hat-stage]').scrollIntoView({block:'center',behavior:'instant'})")
                        page.wait_for_function("""()=>{
                            const el=document.querySelector('[data-hat-gesture=rotate]'),r=el.getBoundingClientRect();
                            return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                        }""",timeout=5000)
                        rb=rotate.bounding_box()
                        sb=page.locator('[data-hat-stage]').bounding_box()
                        cx=sb['x']+(moved['x']+29)*sb['width']/100
                        cy=sb['y']+(moved['y']+29)*sb['height']/100
                        page.mouse.move(rb['x']+rb['width']/2,rb['y']+rb['height']/2)
                        page.mouse.down()
                        page.mouse.move(cx+sb['width']*.29,cy,steps=6)
                        page.mouse.up()
                        page.wait_for_function("()=>currentUser.hat_transform?.angle>45 && !profileHatPending")
                        custom=call(member,'GET','/api/profile/me').json['profile']['hat_transform']
                        assert abs(custom['angle']-75)<=5,custom
                        check_hat(page.locator('.header-avatar'),'cream','left',True,custom)
                        check_hat(page.locator('.customization-preview'),'cream','left',True,custom)
                        page.evaluate("""()=>{
                            const el=document.querySelector('[data-hat-gesture=move]'),r=el.getBoundingClientRect();
                            const opts={bubbles:true,cancelable:true,pointerId:91,pointerType:'touch',button:0,clientX:r.x+r.width/2,clientY:r.y+r.height/2};
                            el.dispatchEvent(new PointerEvent('pointerdown',opts));
                            el.dispatchEvent(new PointerEvent('pointermove',{...opts,clientX:opts.clientX+10}));
                            el.dispatchEvent(new PointerEvent('pointercancel',opts));
                        }""")
                        assert call(member,'GET','/api/profile/me').json['profile']['hat_transform']==custom
                        page.reload()
                        expect(page.locator('.profile-main-card .profile-emoji')).to_be_visible()
                        check_hat(page.locator('.header-avatar'),'cream','left',True,custom)
                        page.locator('[data-profile-tab-choice=customization]').click()
                        check_hat(page.locator('.customization-preview'),'cream','left',True,custom)
                        page.locator('#profile-pane-customization').screenshot(path=str(out/f'{engine}-{width}-full-customization-editor.png'),animations='disabled')
                        enable.click()
                        expect(enable).to_have_attribute('aria-pressed','false')
                        check_hat(page.locator('.header-avatar'),'cream','left',False)
                        assert call(member,'GET','/api/profile/me').json['profile']['hat_transform']==custom
                        enable.click()
                        expect(enable).to_have_attribute('aria-pressed','true')
                        check_hat(page.locator('.header-avatar'),'cream','left',True,custom)
                        choice=page.locator('[data-hat-field=hat_position][data-hat-choice=left]')
                        choice.click()
                        expect(choice).to_have_attribute('aria-pressed','true')
                        assert call(member,'GET','/api/profile/me').json['profile']['hat_transform'] is None
                        page.reload()
                        expect(page.locator('.profile-main-card .profile-emoji')).to_be_visible()
                        check_hat(page.locator('.header-avatar'),'cream','left')
                        check_hat(page.locator('.profile-main-card .profile-emoji'),'cream','left')
                        page.locator('[data-profile-tab-choice=customization]').click()
                        expect(color).to_have_attribute('aria-pressed','true')
                        page.screenshot(path=str(out/f'{engine}-{width}-customization.png'),animations='disabled')
                        page.locator('[data-hat-field=hat_color][data-hat-choice=red]').click()
                        expect(page.locator('[data-hat-field=hat_color][data-hat-choice=red]')).to_have_attribute('aria-pressed','true')
                        winter=panel.locator('[data-theme-choice='+season+']')
                        normal=panel.locator('[data-theme-choice=base]')
                        expect(winter).to_have_attribute('aria-pressed','true')
                        check_snow()
                        assert absent_decor('.social-page-heading')
                        page.locator('[data-profile-tab-choice=profile]').click()
                        edit=page.locator('[data-social-action=edit-profile]')
                        page.evaluate("""()=>{
                            window.__winterEditTrace=[];
                            const note=e=>{if(window.__winterEditTrace.length<24)window.__winterEditTrace.push({type:e.type,target:e.target.closest?.('[data-social-action]')?.dataset.socialAction||e.target.tagName,scroll:scrollY});};
                            for(const type of ['pointerdown','pointerup','click'])document.addEventListener(type,note,true);
                        }""")
                        edit.click()
                        try:
                            expect(page.locator('.modal')).to_be_visible()
                        except AssertionError:
                            page.screenshot(path=str(out/f'{engine}-{width}-profile-modal-failure.png'),animations='disabled')
                            diagnostic=edit.evaluate("""el=>{const r=el.getBoundingClientRect();return {trace:window.__winterEditTrace,scroll:scrollY,rect:[r.x,r.y,r.width,r.height],hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.outerHTML.slice(0,300),toast:document.querySelector('#toast-root')?.textContent,disabled:el.disabled}}""")
                            print('WINTER_PROFILE_MODAL_FAILURE',diagnostic,'pageErrors',errors,flush=True)
                            raise
                        check_snow()
                        assert absent_decor('#modal-root .modal')
                        assert page.locator('.modal-fixed-header').evaluate("el=>getComputedStyle(el).boxShadow==='none'")
                        assert page.locator('.modal-fixed-footer').evaluate("el=>getComputedStyle(el).boxShadow==='none'")
                        assert page.locator('.modal').evaluate("el=>getComputedStyle(el).transform==='none'")
                        page.screenshot(path=str(out/f'{engine}-{width}-profile-modal.png'),animations='disabled')
                        audit_wonderland_paint(page,out,f'{engine}-{width}-profile-modal')
                        page.keyboard.press('Escape')
                        expect(page.locator('.modal')).to_have_count(0)
                        capture('profile','.social-page-heading')
                        # A gradient-to-solid background transition previously exposed
                        # white text on a transparent background. Keep an opaque base
                        # and check the actual button in both engines and every viewport.
                        contrast_button=page.locator('.profile-main-card [data-social-action=edit-profile]')
                        contrast_button.scroll_into_view_if_needed()
                        def contrast_state():
                            return contrast_button.evaluate("""el=>{
                                const s=getComputedStyle(el);
                                return {color:s.color,bg:s.backgroundColor,image:s.backgroundImage,
                                    transition:s.transitionProperty,opacity:s.opacity};
                            }""")
                        samples=[]
                        page.mouse.move(1,1)
                        for _ in range(3):
                            samples.append(contrast_state())
                        bounds=contrast_button.bounding_box()
                        page.mouse.move(bounds['x']+bounds['width']/2,bounds['y']+bounds['height']/2)
                        for _ in range(8):
                            samples.append(contrast_state())
                            page.wait_for_timeout(15)
                        page.mouse.move(1,1)
                        for _ in range(8):
                            samples.append(contrast_state())
                            page.wait_for_timeout(15)
                        contrast_button.focus()
                        samples.append(contrast_state())
                        contrast_button.evaluate('el=>el.blur()')
                        (out/f'{engine}-{width}-button-contrast.json').write_text(json.dumps(samples,indent=2),encoding='utf-8')
                        for sample in samples:
                            assert sample['color']=='rgb(255, 255, 255)' and sample['opacity']=='1',sample
                            assert sample['bg'] in ('rgb(134, 39, 56)','rgb(121, 38, 55)'),sample
                            assert 'background' not in sample['transition'] and 'all' not in sample['transition'],sample
                        page.evaluate("scrollTo({top:0,behavior:'instant'})")

                        assert len(composition)==5 and len(set(composition.values()))==5,composition
                        page.locator('[data-profile-tab-choice=customization]').click()
                        page.screenshot(path=str(out/f'{engine}-{width}-settings.png'),animations='disabled')
                        panel.screenshot(path=str(out/f'{engine}-{width}-theme-controls.png'),animations='disabled')
                        stage('profile controls captured; select base')
                        normal.focus()
                        page.keyboard.press('Space')
                        expect(normal).to_have_attribute('aria-pressed','true')
                        assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                        expect(page.locator('#winter-snow')).to_have_count(0)
                        if diagnostic_variant=='blur_before_reload':
                            page.evaluate('document.activeElement?.blur()')
                        snapshot=page.evaluate("""()=>({scroll:scrollY,focus:document.activeElement?.tagName,
                            active_theme:currentUser?.theme?.active,canvas_removed:winterSnow===null,
                            dom_nodes:document.querySelectorAll('*').length,
                            viewport:[innerWidth,innerHeight],visibility:document.visibilityState,
                            heap_bytes:performance.memory?.usedJSHeapSize??null})""")
                        snapshot['server_theme']=call(owner,'GET',path).json['theme']['active']
                        (out/f'{engine}-{width}-before-base-reload.json').write_text(json.dumps(snapshot,indent=2),encoding='utf-8')
                        stage('reload after base theme')
                        try:
                            page.reload()
                        except Exception:
                            (out/f'{engine}-{width}-reload-crash.json').write_text(json.dumps({'crashes':crash_trace}),encoding='utf-8')
                            raise
                        expect(page.locator('.profile-main-card')).to_be_visible()
                        page.locator('[data-profile-tab-choice=customization]').click()
                        expect(normal).to_have_attribute('aria-pressed','true')
                        expect(panel).to_be_visible()
                        audit_wonderland_paint(page,out,f'{engine}-{width}-base-profile')
                        stage('base preference persisted; open game')
                        if diagnostic_variant:
                            return
                        if season=='wonderland':
                            state=call(owner,'GET',path).json['theme']
                            assert state['available']==['base','dark','wonderland'] and state['active']=='base'
                            state=call(owner,'PATCH',path,{'theme':'winter','enabled':True,'revision':state['revision']}).json['theme']
                            assert state['available']==['base','dark','winter','wonderland'] and state['active']=='base'
                            page.evaluate("()=>api('/api/me',{timeoutMs:9000})")
                            legacy=panel.locator('[data-theme-choice=winter]')
                            expect(legacy).to_be_visible()
                            expect(winter).to_be_visible()
                            expect(normal).to_have_attribute('aria-pressed','true')
                            expect(page.locator('#winter-snow')).to_have_count(0)
                            audit_wonderland_paint(page,out,f'{engine}-{width}-all-themes-base')
                            page.screenshot(path=str(out/f'{engine}-{width}-three-theme-choices.png'),animations='disabled')
                            legacy.click()
                            expect(legacy).to_have_attribute('aria-pressed','true')
                            expect(page.locator('html')).to_have_attribute('data-christmas','')
                            assert not page.evaluate("document.documentElement.hasAttribute('data-wonderland')")
                            check_snow()
                            page.evaluate('window.__sharedSeasonSnow=winterSnow')
                            audit_wonderland_paint(page,out,f'{engine}-{width}-all-themes-winter')
                            winter.click()
                            expect(winter).to_have_attribute('aria-pressed','true')
                            expect(page.locator('html')).to_have_attribute('data-wonderland','')
                            check_snow()
                            assert page.evaluate('window.__sharedSeasonSnow===winterSnow')
                            audit_wonderland_paint(page,out,f'{engine}-{width}-all-themes-wonderland')
                            assert call(member,'GET','/api/me').json['user']['theme']['active']=='wonderland'
                            normal.click()
                            expect(normal).to_have_attribute('aria-pressed','true')
                            expect(page.locator('#winter-snow')).to_have_count(0)
                            assert not page.evaluate("document.documentElement.hasAttribute('data-wonderland')")
                            state=call(owner,'GET',path).json['theme']
                            state=call(owner,'PATCH',path,{'theme':'winter','enabled':False,'revision':state['revision']}).json['theme']
                            assert state['available']==['base','dark','wonderland'] and state['active']=='base'
                            page.evaluate("()=>api('/api/me',{timeoutMs:9000})")
                            expect(legacy).to_be_hidden()
                        page.evaluate("p=>nav(p)",'/santa/'+str(eid))
                        cards=page.locator('.my-wishes-list .game-gift-card')
                        expect(cards).to_have_count(2)
                        photo=page.locator('.my-wishes-list .wish-image>img')
                        expect(photo).to_have_count(1)
                        # WebKit may defer a lazy image below the fold. Make it visible
                        # before decoding, and never let evaluate wait forever on a promise.
                        stage('scroll lazy photo into view')
                        photo.scroll_into_view_if_needed(timeout=8000)
                        page.wait_for_function("""()=>{
                            const img=document.querySelector('.my-wishes-list .wish-image>img');
                            return img&&img.complete&&img.naturalWidth===32&&img.naturalHeight===32;
                        }""",timeout=8000)
                        photo.evaluate("img=>Promise.race([img.decode(),new Promise((_,reject)=>setTimeout(()=>reject(new Error('photo decode timeout')),8000))])")
                        assert photo.evaluate("img=>img.naturalWidth===32&&img.naturalHeight===32")
                        stage('gift photo decoded')
                        expect(page.locator('.my-wishes-list .game-gift-placeholder')).to_have_count(1)
                        stage('switch theme while preserving card identity')
                        result=page.evaluate("""async season=>{
                          const root=document.querySelector('.my-wishes-list'),track=root.querySelector('.game-gifts-track');
                          const nodes=[...root.querySelectorAll('.game-gift-card,.game-gift-primary,.wish-image,.wish-image>img')];
                          const avatar=document.querySelector('.header-avatar'),emoji=avatar.textContent;
                          const picture=root.querySelector('.wish-image>img'),src=picture.getAttribute('src');
                          const control=root.querySelector('.game-gift-primary');control.focus({preventScroll:true});
                          const bounds=()=>[...root.querySelectorAll('.game-gift-card')].map(e=>[e.offsetWidth,e.offsetHeight]);
                          const before=JSON.stringify(bounds()),scroll=scrollY,x=track.scrollLeft;
                          const placeholder=root.querySelector('.game-gift-placeholder').closest('.wish-image');
                          const initialBackground=getComputedStyle(placeholder).backgroundImage;
                          const observer=new MutationObserver(()=>{});
                          observer.observe(root,{childList:true,subtree:true});
                          await api('/api/profile/theme',{method:'PATCH',body:{theme:season,revision:currentUser.theme.revision}});
                          const themed=getComputedStyle(placeholder).backgroundImage;
                          const photoBadge=getComputedStyle(picture.parentElement,'::after').backgroundImage;
                          const hat=getComputedStyle(avatar,'::after');
                          const result={identity:nodes.every(n=>n.isConnected),focus:document.activeElement===control,
                            geometry:before===JSON.stringify(bounds()),scroll:Math.abs(scrollY-scroll)<=1&&track.scrollLeft===x,
                            mutations:observer.takeRecords().length,emoji:avatar.textContent===emoji,photo:picture.getAttribute('src')===src,
                            no_stocking:!themed.includes('winter-stocking-')&&!photoBadge.includes('winter-stocking-'),hat:hat.backgroundImage.includes('winter-hat-')&&hat.pointerEvents==='none',
                            overflow:document.documentElement.scrollWidth-innerWidth};
                          observer.disconnect();return result;
                        }""",season)
                        stage('theme switch geometry measured')
                        assert all(result[k] for k in ('identity','focus','geometry','scroll','emoji','photo','no_stocking','hat')),result
                        assert result['mutations']==0 and result['overflow']<=2,result
                        page.locator('.my-wishes-list').screenshot(path=str(out/f'{engine}-{width}-gifts-without-decor.png'),animations='disabled')
                        cards.first.locator('.game-gift-primary').click()
                        expect(page.locator('.modal')).to_be_visible()
                        check_snow()
                        assert absent_decor('#modal-root .modal')
                        page.screenshot(path=str(out/f'{engine}-{width}-gift-modal.png'),animations='disabled')
                        audit_wonderland_paint(page,out,f'{engine}-{width}-gift-modal')
                        page.keyboard.press('Escape')
                        expect(page.locator('.modal')).to_have_count(0)
                        check_snow()
                        if width==1440:
                            # Same browser context: switch from a themed user to
                            # an ungranted account, then back while access is valid.
                            old_theme=page.evaluate("()=>({id:currentUser.id,revision:currentUser.theme.revision,active:currentUser.theme.active})")
                            page.locator('header [data-action="logout"]').click()
                            expect(page.locator('header [data-open="login"]')).to_be_visible()
                            expect(page).to_have_url(browser_https+'/')
                            expect(page.locator('#modal-root .modal-backdrop')).to_have_count(0)
                            assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                            browser_login(page,'owner@example.test')
                            page.evaluate("nav('/profile')")
                            expect(page.locator('[data-profile-tab-choice=customization]')).to_be_visible()
                            page.locator('[data-profile-tab-choice=customization]').click()
                            expect(panel).to_be_visible()
                            expect(panel.locator('[data-theme-choice]:visible')).to_have_count(2)
                            expect(panel.locator('[data-theme-choice=dark]')).to_be_visible()
                            expect(panel.locator('[data-theme-choice=base]')).to_have_attribute('aria-pressed','true')
                            expect(page.locator('#winter-snow')).to_have_count(0)
                            assert page.evaluate("currentUser.theme.available.join(',')==='base,dark' && currentUser.theme.active==='base'")
                            # A foreign viewer header and the previous identity
                            # must both be ignored, even with a larger revision.
                            page.evaluate("""old=>{
                              const response=new Response('',{headers:{
                                'X-Shursh-Viewer':old.id,'X-Shursh-Theme':(old.revision+100)+':'+old.active+':'+(old.active==='wonderland'?2:1)}});
                              applyAccountThemeHeader(response,currentUser.id);
                              applyAccountThemeHeader(response,old.id);
                            }""",old_theme)
                            assert page.evaluate("!document.documentElement.hasAttribute('data-christmas') && currentUser.theme.active==='base'")
                            expect(page.locator('[data-profile-tab-choice=customization]')).to_be_visible()
                            page.locator('[data-profile-tab-choice=customization]').click()
                            expect(panel).to_be_visible()
                            expect(panel.locator('[data-theme-choice]:visible')).to_have_count(2)
                            expect(panel.locator('[data-theme-choice=dark]')).to_be_visible()
                            expect(panel.locator('[data-theme-choice=base]')).to_have_attribute('aria-pressed','true')
                            expect(page.locator('#winter-snow')).to_have_count(0)
                            # Exercise the actual race deterministically: the server has
                            # revoked the session, while the browser has not yet delivered
                            # the successful POST response to api(). A concurrent cached
                            # owner read must not strand logout on the protected profile.
                            page.evaluate("""()=>{
                              const nativeFetch=window.fetch;
                              window.__logoutRace=[];
                              window.fetch=async (url,options)=>{
                                const response=await nativeFetch.call(window,url,options);
                                if(url==='/api/profile/me')window.__logoutRace.push('profile:'+response.status);
                                if(url==='/api/logout'&&options?.method==='POST'){
                                  window.__logoutRace.push('logout:'+response.status);
                                  if(response.ok){
                                    dropOwnerRead('/api/profile/me');
                                    try{await api('/api/profile/me');window.__logoutRace.push('unexpected-success');}
                                    catch(error){window.__logoutRace.push(error.name);}
                                  }
                                }
                                return response;
                              };
                              window.__restoreLogoutFetch=()=>{window.fetch=nativeFetch;};
                            }""")
                            page.locator('header [data-action="logout"]').click()
                            expect(page).to_have_url(browser_https+'/')
                            expect(page.locator('header [data-open="login"]')).to_be_visible()
                            expect(page.locator('#modal-root .modal-backdrop')).to_have_count(0)
                            race=page.evaluate("window.__logoutRace")
                            assert 'logout:200' in race and 'profile:401' in race and 'AbortError' in race and 'unexpected-success' not in race,race
                            page.evaluate("window.__restoreLogoutFetch()")
                            browser_login(page,'other@example.test')
                            expect(page.locator('html')).to_have_attribute('data-christmas','')
                            assert page.evaluate("()=>currentUser.theme.active")==season
                            assert page.evaluate("()=>document.documentElement.hasAttribute('data-wonderland')")== (season=='wonderland')
                            page.evaluate("p=>nav(p)",'/santa/'+str(eid))
                            expect(cards).to_have_count(2)
                            result['account_switch']='passed'
                            grant.click()
                            expect(manager.locator('.modal')).to_be_visible()
                            manager.locator('label.shursh-checkbox').filter(has=manager.locator('[name='+permission_field+']')).click()
                            manager.locator('.modal button[type=submit]').click()
                            expect(grant).to_have_text('Базовые')
                            page.evaluate("()=>api('/api/me',{timeoutMs:9000})")
                            assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                            # A late response cannot restore a revoked theme.
                            page.evaluate("""season=>applyAccountThemeHeader(new Response('',{headers:{
                              'X-Shursh-Viewer':currentUser.id,'X-Shursh-Theme':(currentUser.theme.revision-1)+':'+season+':'+(season==='wonderland'?2:1)}}),currentUser.id)""",season)
                            assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                            page.evaluate("nav('/profile')")
                            expect(page.locator('[data-profile-tab-choice=customization]')).to_be_visible()
                            page.locator('[data-profile-tab-choice=customization]').click()
                            expect(panel).to_be_visible()
                            expect(panel.locator('[data-theme-choice]:visible')).to_have_count(2)
                            expect(panel.locator('[data-theme-choice=dark]')).to_be_visible()
                            expect(panel.locator('[data-theme-choice=base]')).to_have_attribute('aria-pressed','true')
                            expect(page.locator('#winter-snow')).to_have_count(0)
                        records.append({'width':width,'composition_palettes':len(set(composition.values())),
                                        'old_decor_absent':True,'modal_decor_absent':True,'snow_layers':7,**result})
                        assert not any(re.search(r'winter-(?:garland|fir|berries|icicles|snowdrift|lantern|stocking)',u) for u in seasonal_requests),seasonal_requests
                        if season=='winter':assert not any('/art/wonderland/' in u for u in seasonal_requests),seasonal_requests
                        assert not errors,errors
                    finally:ctx.close()
            finally:browser.close()
    finally:
        reset_disposable_viewport_quota()
        call(member,'PATCH','/api/profile/me',{k:original[k] for k in ('hat_color','hat_position','hat_enabled','hat_transform')})
        call(owner,'PATCH','/api/profile/me',{k:owner_original[k] for k in ('hat_color','hat_position','hat_enabled','hat_transform')})
        call(owner,'DELETE',f'/api/lists/{friend_list}',{})
        with db.transaction(write=True) as con:
            con.execute('DELETE FROM friendships WHERE user_low=? AND user_high=?',(owner_id,uid))
            if old_friend:
                con.execute("""INSERT INTO friendships(user_low,user_high,requested_by,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,?)""",tuple(old_friend[k] for k in ('user_low','user_high','requested_by','status','created_at','updated_at')))
            con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))
    (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    if not diagnostic_variant:
        # A generated report with measurable failures is not a successful
        # contrast check. Preserve all artifacts before the final assertion.
        files=sorted(out.glob(f'{engine}-*-contrast-audit.json'))
        assert len(files)==45,(engine,len(files))
        failures=[]
        reviews=[]
        for file in files:
            for row in json.loads(file.read_text(encoding='utf-8')):
                if row['status']=='fail':failures.append({'file':file.name,**row})
                if row['status']=='review':reviews.append({'file':file.name,**row})
        (out/f'{engine}-contrast-summary.json').write_text(json.dumps({
            'reports':len(files),'failures':failures,'requires_visual_review':reviews
        },ensure_ascii=False,indent=2),encoding='utf-8')
        ab_files=sorted(out.glob(f'{engine}-*-wonderland-ab.json'))
        ab_failures=[]
        # 45 seasonal contrast captures plus four independent A/B captures
        # (base landing, base profile, profile modal, gift modal) per viewport.
        expected_ab=66 if season=='wonderland' else 57
        if len(ab_files)!=expected_ab:
            ab_failures.append({'inventory':len(ab_files),'expected':expected_ab})
        for file in ab_files:
            result=json.loads(file.read_text(encoding='utf-8'))
            defects=validate_wonderland_ab(result)
            if defects:ab_failures.append({'file':file.name,'defects':defects,'result':result})
        (out/f'{engine}-wonderland-ab-summary.json').write_text(json.dumps({
            'reports':len(ab_files),'failures':ab_failures
        },ensure_ascii=False,indent=2),encoding='utf-8')
        assert not failures and not ab_failures,{'contrast':failures,'wonderland_ab':ab_failures}



@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_mobile_footer_feedback_clear_of_scroll_top(browser_https,engine):
    """Use actual footer, navigation and feedback modal, never submit feedback.
    navigator.standalone is simulated; native OS installation is outside CI.
    """
    out=OUTPUT/'mobile-footer-scroll-top';out.mkdir(parents=True,exist_ok=True)
    records=[]
    def scroll_to_stable_end(page):
        # Viewport changes and late layout can invalidate the first scroll target.
        # Reissue the setup scroll only when document/viewport geometry changes.
        # Require the original <=2px end condition on consecutive stable frames.
        result=page.evaluate("""async()=>{
          if(document.fonts?.ready)await document.fonts.ready;
          let previous='',stable=0,attempted='';
          const deadline=performance.now()+4000;
          let sample;
          while(performance.now()<deadline){
            const root=document.documentElement;
            const geometry=[root.scrollHeight,innerHeight,innerWidth].join(':');
            if(geometry!==attempted){
              scrollTo({top:root.scrollHeight,behavior:'instant'});
              attempted=geometry;
            }
            await new Promise(r=>requestAnimationFrame(r));
            const height=root.scrollHeight,viewport=innerHeight,y=scrollY;
            const key=[height,viewport,innerWidth,y].join(':');
            sample={height,viewport,y,remaining:height-viewport-y};
            if(Math.abs(sample.remaining)<=2&&key===previous)stable++;
            else stable=0;
            if(stable>=3)return {...sample,settled:true};
            previous=key;
          }
          return {...sample,settled:false};
        }""")
        assert result['settled'] and abs(result['remaining'])<=2,result
        return result

    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for standalone in (False,True):
                for mode in ('panel','island','radial'):
                    ctx=browser.new_context(viewport={'width':390,'height':844},
                        has_touch=True,is_mobile=True,ignore_https_errors=True,reduced_motion='reduce')
                    try:
                        ctx.add_init_script(
                            "Object.defineProperty(navigator,'standalone',{get:()=>"+json.dumps(standalone)+"});"
                            "localStorage.setItem('shursh-mobile-navigation-v1',"+json.dumps(json.dumps({'mode':mode,'side':'right','ratio':.72})) + ");"
                            "localStorage.setItem('shursh-cookie-notice-v1','yes');")
                        page=ctx.new_page()
                        errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        page.goto(browser_https+'/')
                        browser_login(page)
                        root=page.locator('#mobile-nav')
                        expect(root).to_be_visible()
                        expect(root).to_have_attribute('data-mode',mode)
                        feedback=page.locator('.footer-developer')
                        arrow=page.locator('#scroll-to-top')
                        install=page.locator('[data-pwa-install]')
                        if standalone:expect(install).to_be_hidden()
                        else:expect(install).to_be_visible()
                        # A short account may not otherwise exceed the actual
                        # 440px visibility threshold. Preserve real footer CSS.
                        page.locator('#page-view').evaluate("e=>e.style.minHeight='1800px'")
                        for width,height in ((320,568),(375,667),(390,844),(430,932),(760,844)):
                            page.set_viewport_size({'width':width,'height':height})
                            expect(root).to_be_visible()
                            scroll_to_stable_end(page)
                            expect(arrow).to_have_class(re.compile(r'\bis-visible\b'))
                            page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                            report=page.evaluate("""()=>{
                              const arrow=document.querySelector('#scroll-to-top');
                              const feedback=document.querySelector('.footer-developer');
                              const nav=document.querySelector('#mobile-nav');
                              const a=arrow.getBoundingClientRect(),b=feedback.getBoundingClientRect();
                              const n=nav.querySelector('.mobile-nav-handle,.mobile-nav-bar').getBoundingClientRect();
                              const overlaps=(x,y)=>x.left<y.right&&x.right>y.left&&x.top<y.bottom&&x.bottom>y.top;
                              const hit=(e,r)=>e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                              return {gap:b.top-a.bottom,feedbackOverlap:overlaps(a,b),navOverlap:overlaps(a,n),
                                feedbackHit:hit(feedback,b),arrowHit:hit(arrow,a),
                                overflow:document.documentElement.scrollWidth-innerWidth,
                                atEnd:Math.abs(document.documentElement.scrollHeight-innerHeight-scrollY)<=2,
                                scrollHeight:document.documentElement.scrollHeight,innerHeight,scrollY,
                                remaining:document.documentElement.scrollHeight-innerHeight-scrollY};
                            }""")
                            assert report['atEnd'] and report['gap']>=4 and not report['feedbackOverlap'],(engine,width,height,mode,standalone,report)
                            assert not report['navOverlap'] and report['feedbackHit'] and report['arrowHit'],report
                            assert report['overflow']<=1,report
                            if width==390:
                                page.screenshot(path=str(out/f'{engine}-{mode}-{standalone}.png'),animations='disabled')
                            feedback.click()
                            expect(page.locator('.modal')).to_contain_text('Написать разработчику')
                            page.keyboard.press('Escape')
                            expect(page.locator('.modal')).to_have_count(0)
                            expect(root).to_be_visible()
                            scroll_to_stable_end(page)
                            expect(arrow).to_have_class(re.compile(r'\bis-visible\b'))
                            arrow.click()
                            page.wait_for_function("scrollY<=1")
                            records.append({'width':width,'mode':mode,'standalone_simulated':standalone,**report})
                        assert not errors,errors
                    finally:ctx.close()
        finally:browser.close()
    (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_compact_landscape_overlay_lanes(browser_https,engine):
    """Real app, real controls; substitute Safe Area env values only in test CSSOM."""
    out=OUTPUT/'compact-landscape-overlays';out.mkdir(parents=True,exist_ok=True)
    records=[]
    messages=('Ссылка скопирована!',
              'Сервис временно недоступен. Попробуй ещё раз немного позже. Если ошибка повторится, напиши разработчику и расскажи, что произошло.')
    compact='(max-width:760px) and (max-height:480px) and (orientation:landscape)'

    def settle(page):
        page.evaluate("""async()=>{
          if(document.fonts?.ready)await document.fonts.ready;
          const toast=document.querySelector('#toast-root>.toast');
          if(toast)await Promise.all(toast.getAnimations().map(a=>a.finished.catch(()=>{})));
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))));
        }""")

    def safe_area(page,values):
        # Do not fake the root padding alone: every consumer of env() must
        # see the same simulated insets, including the production JS bounds.
        changed=page.evaluate(r"""values=>{
          for(const [style,value] of window.__compactInsetOriginals||[])style.cssText=value;
          const saved=[];
          function walk(rules){for(const rule of rules){
            if(rule.style){const style=rule.style,value=style.cssText;
              // Pending-substitution shorthands expose empty longhands in CSSOM.
              // Replacing declaration text also covers padding/inset shorthands.
              const next=value.replace(/env\(\s*safe-area-inset-(top|right|bottom|left)(?:\s*,[^)]*)?\)/g,
                (_,side)=>values[side]+'px');
              if(next!==value){saved.push([style,value]);style.cssText=next;}
            }
            if(rule.cssRules)walk(rule.cssRules);
          }}
          for(const sheet of document.styleSheets)walk(sheet.cssRules);
          window.__compactInsetOriginals=saved;
          updateCookieNoticeHeight();window.shurshNavigation.sync();
          return saved.length;
        }""",values)
        assert changed>0
        settle(page)
        padding=page.locator('#mobile-nav').evaluate("e=>['top','right','bottom','left'].map(s=>parseFloat(getComputedStyle(e).getPropertyValue('padding-'+s)))")
        assert padding==[values[s] for s in ('top','right','bottom','left')],padding

    def report(page):
        return page.evaluate("""()=>{
          const selectors={header:'.site-header',arrow:'.scroll-to-top.is-visible',
            toast:'#toast-root:not(:empty)',cookie:'.cookie-notice',bar:'#mobile-nav .mobile-nav-bar',
            handle:'#mobile-nav .mobile-nav-handle',spin:'#mobile-nav .mobile-nav-spin'};
          const boxes={},targets=[];
          const box=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}};
          const visible=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
          for(const [key,selector] of Object.entries(selectors)){
            const el=document.querySelector(selector);if(visible(el))boxes[key]=box(el);
          }
          for(const e of document.querySelectorAll('.scroll-to-top.is-visible,.cookie-notice button,.mobile-nav-bar a,.mobile-nav-handle,.mobile-nav-arc a[tabindex="0"],.mobile-nav-spin button')){
            if(!visible(e))continue;const r=box(e);
            targets.push({...r,label:e.getAttribute('aria-label')||e.textContent.trim(),
              hit:e.contains(document.elementFromPoint(r.x+r.w/2,r.y+r.h/2))});
          }
          const overlaps=(a,b)=>a&&b&&Math.min(a.right,b.right)-Math.max(a.x,b.x)>.5&&Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y)>.5;
          const open=document.documentElement.classList.contains('mobile-nav-open');
          const pairs=open?[['toast','handle'],['toast','spin']]:[
            ['header','arrow'],['header','toast'],['header','handle'],['arrow','toast'],
            ['arrow','cookie'],['arrow','bar'],['arrow','handle'],['toast','cookie'],
            ['toast','bar'],['toast','handle'],['cookie','bar'],['cookie','handle']];
          const collisions=pairs.filter(([a,b])=>overlaps(boxes[a],boxes[b])).map(x=>x.join('/'));
          if(open)for(const t of targets)if(overlaps(boxes.toast,t))collisions.push('toast/'+t.label);
          const toast=document.querySelector('#toast-root>.toast');
          return {boxes,targets,collisions,open,width:innerWidth,height:innerHeight,
            overflow:document.documentElement.scrollWidth-innerWidth,
            contentClipped:!!toast&&(toast.scrollHeight>toast.clientHeight+1||toast.scrollWidth>toast.clientWidth+1),
            scrollY};
        }""")

    def gate(page,tag,values,has_toast):
        settle(page);data=report(page);data.update(tag=tag,insets=values)
        assert data['overflow']<=1 and not data['collisions'] and not data['contentClipped'],data
        assert ('toast' in data['boxes'])==has_toast,data
        for k,r in data['boxes'].items():
            if k=='header':continue
            assert r['x']>=-1 and r['y']>=-1 and r['right']<=data['width']+1 and r['bottom']<=data['height']+1,(k,data)
        if has_toast:
            r=data['boxes']['toast']
            assert r['x']>=values['left']-1 and r['right']<=data['width']-values['right']+1,data
            assert r['y']>=values['top']-1 and r['bottom']<=data['height']-values['bottom']+1,data
        assert data['targets'] and all(t['hit'] for t in data['targets']),data
        records.append(data)
        return data

    def portrait_snapshot(page):
        # Disable only the two appended compact media blocks in the live
        # stylesheet. Compare identical real DOM/scroll/toast state, not screenshots.
        settle(page)
        before=report(page)
        count=page.evaluate("""()=>{
          const rules=[...document.styleSheets].flatMap(s=>Array.from(s.cssRules)).filter(r=>r.media&&
            (r.cssText.includes('--compact-overlay-top:')||r.cssText.includes('html.mobile-nav-active.mobile-nav-open body #toast-root:not(:empty)')));
          window.__compactPortraitRules=rules.map(r=>[r,r.media.mediaText]);
          for(const r of rules)r.media.mediaText='not all';
          return rules.length;
        }""")
        assert count==2,count
        try:
            settle(page);after=report(page)
            assert before==after,(before,after)
        finally:
            page.evaluate("()=>{for(const [r,m] of window.__compactPortraitRules)r.media.mediaText=m;delete window.__compactPortraitRules;}")
        records.append({'tag':'portrait-equivalence','width':before['width'],'height':before['height'],'boxes':before['boxes']})

    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for mode,side,ratio in (('panel','right',.72),('island','right',.72),('radial','left',0),('radial','right',1)):
                ctx=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True,
                    ignore_https_errors=True,reduced_motion='reduce')
                try:
                    ctx.add_init_script("localStorage.setItem('shursh-mobile-navigation-v1',"+
                        json.dumps(json.dumps({'mode':mode,'side':side,'ratio':ratio}))+ ");")
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                    page.goto(browser_https+'/');browser_login(page)
                    root=page.locator('#mobile-nav');cookie=page.locator('.cookie-notice');arrow=page.locator('#scroll-to-top')
                    handle=root.locator('.mobile-nav-handle')
                    expect(root).to_be_visible();expect(root).to_have_attribute('data-mode',mode);expect(cookie).to_be_visible()
                    page.locator('#page-view').evaluate("e=>e.style.minHeight='1800px'")
                    for width,height in ((390,844),(320,568)):
                        page.set_viewport_size({'width':width,'height':height})
                        assert not page.evaluate('(q)=>matchMedia(q).matches',compact)
                        page.evaluate("scrollTo({top:700,behavior:'instant'})");expect(arrow).to_have_class(re.compile(r'\bis-visible\b'))
                        page.evaluate('(msg)=>notice(msg)',messages[0]);portrait_snapshot(page);page.evaluate('clearNotice()')
                    for width,height in ((480,320),(568,320),(667,375),(760,360)):
                        page.set_viewport_size({'width':width,'height':height})
                        assert page.evaluate('(q)=>matchMedia(q).matches',compact)
                        for values in ({'top':0,'right':0,'bottom':0,'left':0},{'top':0,'right':44,'bottom':34,'left':44}):
                            tag=f'{mode}-{side}-{width}x{height}-safe{values["bottom"]}'
                            safe_area(page,values);page.evaluate("scrollTo({top:700,behavior:'instant'})")
                            expect(arrow).to_have_class(re.compile(r'\bis-visible\b'))
                            base=gate(page,tag+'-empty',values,False)
                            for msg in messages:
                                page.evaluate('(msg)=>notice(msg)',msg);expect(page.locator('#toast-root>.toast')).to_have_text(msg)
                                current=gate(page,tag+'-toast',values,True)
                                if mode=='radial':assert abs(base['boxes']['handle']['y']-current['boxes']['handle']['y'])<=1,(base,current)
                                page.evaluate('clearNotice()');end=gate(page,tag+'-cleared',values,False)
                                if mode=='radial':assert abs(base['boxes']['handle']['y']-end['boxes']['handle']['y'])<=1,(base,end)
                            if mode=='radial':
                                expect(handle).to_be_visible();handle.click();expect(handle).to_have_attribute('aria-expanded','true')
                                expect(arrow).to_be_hidden();expect(cookie).to_be_hidden()
                                visible=root.locator('.mobile-nav-arc a[tabindex="0"]')
                                assert visible.count()>=3
                                gate(page,tag+'-open-empty',values,False)
                                page.evaluate('(msg)=>notice(msg)',messages[1]);expect(page.locator('#toast-root>.toast')).to_have_text(messages[1])
                                gate(page,tag+'-open-toast',values,True)
                                spin=root.locator('.mobile-nav-spin span');before=spin.inner_text()
                                root.locator('.mobile-nav-spin [data-mobile-spin="1"]').click();expect(spin).not_to_have_text(before)
                                gate(page,tag+'-open-rotated',values,True)
                                if width==480 and values['bottom']==34:
                                    page.screenshot(path=str(out/f'{engine}-{mode}-{side}-open-safe.png'),animations='disabled')
                                page.evaluate('clearNotice()');gate(page,tag+'-open-cleared',values,False)
                                page.keyboard.press('Escape');expect(handle).to_have_attribute('aria-expanded','false');expect(cookie).to_be_visible()
                                gate(page,tag+'-closed',values,False)
                    arrow.click();page.wait_for_function('scrollY<=1')
                    cookie.locator('button').click();expect(cookie).to_have_count(0)
                    assert not errors,errors
                finally:ctx.close()
        finally:browser.close()
    (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
@pytest.mark.parametrize('url', ['https://vtb.paymo.ru/collect-money/qr/?transaction=11111111-2222-4333-8444-555555555555', 'https://www.sberbank.ru/ru/choise_bank?requisiteNumber=79990000000&bankCode=100000000000'], ids=['paymo','sber'])
def test_voluntary_support_responsive_and_qr(browser_https,application,engine,monkeypatch,url):
    """Real shell and shared modal; synthetic PAYMO UUID, no bank navigation."""
    from io import BytesIO
    from PIL import Image
    import zxingcpp
    from test_cloud import login,call,IDS

    monkeypatch.setenv('SHURSH_SUPPORT_URL',url)
    monkeypatch.setenv('SHURSH_SUPPORT_ENABLED','0')
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    manager=login(application)
    member=login(application,'other@example.test')
    path='/api/admin/users/'+str(IDS['other@example.test'])+'/themes'
    prior=call(manager,'GET',path).json['theme']
    state=prior
    if 'winter' not in state['available']:
        state=call(manager,'PATCH',path,{'theme':'winter','enabled':True,'revision':state['revision']}).json['theme']
    if state['active']!='winter':
        state=call(member,'PATCH','/api/profile/theme',{'theme':'winter','revision':state['revision']}).json['theme']
    sizes=((1440,900),(1024,768),(768,1024),(760,600),(761,600),(760,600),(761,460),(761,461),(430,932),(390,844),(360,640),(320,568),(844,390))
    out=OUTPUT/'voluntary-support'/('sber' if 'sberbank.ru' in url else 'paymo');out.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            try:
                for theme in ('base','winter'):
                    context=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':900},
                        reduced_motion='reduce',service_workers='block',device_scale_factor=1)
                    external=[]
                    errors=[]
                    def guard(route):
                        if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1'):
                            external.append(urlsplit(route.request.url).hostname)
                            route.abort()
                        else:
                            route.continue_()
                    context.route('**/*',guard)
                    try:
                        page=context.new_page()
                        page.on('pageerror',lambda err:errors.append(str(err)))
                        if theme=='base':
                            page.goto(browser_https+'/')
                            expect(page.locator('.hero-copy h1')).to_be_visible()
                            expect(page.locator('[data-action="support-project"]')).to_have_count(0)
                            assert url not in page.content()
                        monkeypatch.setenv('SHURSH_SUPPORT_ENABLED','1')
                        page.goto(browser_https+'/')
                        expect(page.locator('.hero-copy h1')).to_be_visible()
                        cookie=page.locator('.cookie-notice button')
                        if cookie.is_visible():cookie.click()
                        if theme=='winter':
                            browser_login(page,'other@example.test')
                            expect(page.locator('html')).to_have_attribute('data-christmas','')
                            page.evaluate("nav('/profile')")
                            expect(page.locator('.profile-support')).to_be_visible()
                            expect(page.locator('.profile-support h2')).to_have_text('сделать доброе дело')
                            trigger=page.locator('.profile-support [data-action="support-project"]')
                        else:
                            assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                            trigger=page.locator('.footer-support')
                        trigger.scroll_into_view_if_needed()
                        trigger.click()
                        dialog=page.locator('.support-modal')
                        expect(dialog).to_be_visible()
                        expect(dialog).to_have_attribute('aria-label','сделать доброе дело')
                        expect(dialog.locator('.support-bank-link')).to_have_attribute('href',url)
                        expect(dialog.locator('.support-bank-link')).to_have_attribute('rel','noopener noreferrer')
                        assert 'Через Сбер или Т-Банк' not in dialog.inner_text()
                        assert not dialog.locator('input').count()
                        expect(dialog.locator('.support-qr-hint')).to_have_text('или нажми кнопку')
                        expect(dialog.locator('.support-hint-arrow')).to_be_visible()
                        expect(dialog.locator('.support-hint-arrow')).to_have_attribute('aria-hidden','true')
                        expect(dialog.locator('.modal-close')).to_be_focused()
                        page.keyboard.press('Shift+Tab')
                        expect(dialog.locator('.support-bank-link')).to_be_focused()
                        page.keyboard.press('Tab')
                        expect(dialog.locator('.modal-close')).to_be_focused()
                        page.evaluate("document.fonts.ready")
                        for width,height in sizes:
                            page.set_viewport_size({'width':width,'height':height})
                            # Resize is asynchronous in the browser. Wait for the viewport and
                            # media queries, not for the asserted arrow size (which must stay strict).
                            page.wait_for_function("""([w,h])=>innerWidth===w&&innerHeight===h
                                &&matchMedia('(max-width:760px)').matches===(w<=760)
                                &&matchMedia('(min-width:761px) and (min-height:461px)').matches===(w>=761&&h>=461)""",arg=[width,height])
                            page.evaluate("""async()=>{
                                await Promise.all([...document.querySelectorAll('.support-modal img')].map(i=>i.decode()));
                                await document.fonts.ready;
                                await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                            }""")
                            layout=dialog.evaluate("""d=>{
                                const r=e=>{const b=e.getBoundingClientRect();return [b.x,b.y,b.right,b.bottom,b.width,b.height]};
                                const q=s=>d.querySelector(s), b=q('.modal-scroll-area');
                                b.scrollTop=0;
                                const br=r(b),visible=e=>{const x=r(e);return [Math.max(x[0],br[0]),Math.max(x[1],br[1]),Math.min(x[2],br[2]),Math.min(x[3],br[3])]};
                                return {d:r(d),h:r(q('.modal-fixed-header')),b:br,f:r(q('.modal-fixed-footer')),
                                visibleContent:[...d.querySelectorAll('.support-qr-frame,.support-qr-label,.support-qr-hint>span,.support-copy h3,.support-copy p,.support-mascot')].map(visible),
                                footerPadding:parseFloat(getComputedStyle(q('.support-footer-grid')).paddingTop),
                                c:r(q('.support-bank-link')),overflow:b.scrollWidth-b.clientWidth,
                                cols:getComputedStyle(q('.support-grid')).gridTemplateColumns.split(' ').length,
                                qr:q('.support-qr-frame img').naturalWidth,mascot:q('.support-mascot').naturalWidth,
                                hint:r(q('.support-qr-hint')),arrow:r(q(matchMedia('(max-width:760px)').matches?'.support-mobile-arrow':'.support-hint-arrow')),label:r(q('.support-qr-label')),
                                foot:r(q('.support-foot-left')),qrbox:r(q('.support-qr-frame')),
                                arrowCount:[...d.querySelectorAll('.support-hint-arrow,.support-mobile-arrow')].filter(e=>e.getClientRects().length).length,
                                pointer:getComputedStyle(q(matchMedia('(max-width:760px)').matches?'.support-mobile-arrow':'.support-hint-arrow')).pointerEvents,
                                viewport:[innerWidth,innerHeight],mobile:matchMedia('(max-width:760px)').matches,
                                desktop:matchMedia('(min-width:761px) and (min-height:461px)').matches,
                                down:matchMedia('(max-width:760px)').matches?getComputedStyle(q('.support-mobile-down')).display!=='none':getComputedStyle(q('.support-arrow-down')).display!=='none',
                                diagonal:getComputedStyle(q('.support-mobile-diagonal')).display!=='none'};
                            }""")
                            assert layout['overflow']<=1 and layout['d'][0]>=-1 and layout['d'][2]<=width+1,layout
                            assert layout['d'][1]>=-1 and layout['d'][3]<=height+1,layout
                            assert layout['h'][3]<=layout['b'][1]+1 and layout['b'][3]<=layout['f'][1]+1,layout
                            assert layout['c'][5]>=44 and layout['c'][3]<=layout['d'][3]+1,layout
                            assert layout['cols']==(1 if width<=359 else 2) and layout['qr']==588 and layout['mascot']==1448,layout
                            assert layout['label'][3]<=layout['hint'][1]+1 and layout['arrow'][4]>0 and layout['arrow'][5]>0,layout
                            assert layout['pointer']=='none' and layout['arrowCount']==1,layout
                            if width<=760:
                                a,c,f,foot=layout['arrow'],layout['c'],layout['f'],layout['foot']
                                assert a[3]<=c[1]+1,layout
                                if layout['cols']==2:
                                    assert layout['diagonal'] and not layout['down'],layout
                                    assert 0<=c[0]-a[2]<=2 and 2<=c[1]-a[3]<=4,layout
                                    assert f[1]-a[1]<=51 and a[3]>f[1],layout
                                    if height>460:
                                        assert layout['footerPadding']==0,layout
                                else:
                                    assert layout['down'] and not layout['diagonal'],layout
                                    assert f[1]<=a[1]+1 and c[1]-a[3]<=4,layout
                                    assert c[0]<=a[0] and a[2]<=c[2],layout
                                    assert abs((a[0]+a[2])-(c[0]+c[2]))<=2,layout
                                for box in (foot,c,*layout['visibleContent']):
                                    assert min(a[2],box[2])-max(a[0],box[0])<=1 or min(a[3],box[3])-max(a[1],box[1])<=1,layout
                            else:
                                assert not layout['down'],layout
                            assert layout['viewport']==[width,height],layout
                            assert layout['mobile']==(width<=760) and layout['desktop']==(width>=761 and height>=461),layout
                            if width>=761 and height>=461:
                                assert layout['arrow'][4:]==[64,42],layout
                            elif width<=760:
                                assert layout['arrow'][4:]==([48,48] if layout['cols']==2 else [37,26]),layout
                            else:
                                assert layout['arrow'][4:]==[52,34],layout
                            assert layout['arrow'][0]>=layout['d'][0] and layout['arrow'][2]<=layout['d'][2]+1,layout
                            frame=dialog.locator('.support-qr-frame')
                            frame.scroll_into_view_if_needed()
                            with Image.open(BytesIO(frame.screenshot(animations='disabled'))) as image:
                                assert any(code.text==url for code in zxingcpp.read_barcodes(image)),(engine,theme,width,height)
                            if width in (1440,430,390,360,320):
                                page.screenshot(path=str(out/f'{engine}-{theme}-{width}.png'),animations='disabled')
                        page.set_viewport_size({'width':390,'height':844})
                        page.evaluate("""()=>{window.__supportHref=null;document.querySelector('.support-bank-link').addEventListener('click',e=>{e.preventDefault();window.__supportHref=e.currentTarget.href},{once:true});}""")
                        dialog.locator('.support-bank-link').click()
                        assert page.evaluate('window.__supportHref')==url
                        page.keyboard.press('Escape')
                        expect(dialog).to_have_count(0)
                        expect(trigger).to_be_focused()
                        if theme=='winter':
                            for route,selector in (('/',' .dashboard-welcome'),('/lists','.wishlists-page'),('/santas','.santa-actions-row'),('/friends','.social-page')):
                                page.evaluate("p=>nav(p)",route)
                                expect(page.locator(selector.strip()).first).to_be_visible()
                                expect(page.locator('html')).to_have_attribute('data-christmas','')
                                footer=page.locator('.footer-support')
                                footer.scroll_into_view_if_needed()
                                footer.click()
                                expect(dialog).to_be_visible()
                                expect(dialog.locator('.support-mascot')).to_be_visible()
                                dialog.locator('.modal-close').click()
                                expect(dialog).to_have_count(0)
                        assert not external and not errors,(external,errors)
                    finally:
                        context.close()
            finally:
                browser.close()
    finally:
        now=call(manager,'GET',path).json['theme']
        if 'winter' not in prior['available'] and 'winter' in now['available']:
            call(manager,'PATCH',path,{'theme':'winter','enabled':False,'revision':now['revision']})
        elif now['active']!=prior['active']:
            call(member,'PATCH','/api/profile/theme',{'theme':prior['active'],'revision':now['revision']})


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_managed_support_admin_preview_save_and_disable(browser_https,application,engine,monkeypatch):
    from cloud import db
    from io import BytesIO
    from base64 import b64decode
    from PIL import Image
    import zxingcpp
    monkeypatch.setenv('SHURSH_SUPPORT_MANAGED','1')
    monkeypatch.setenv('SHURSH_SUPPORT_ENABLED','0')
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    url='https://donate.example.org/pay?ref='+'0123456789abcdef'*9
    with db.transaction(write=True) as con:
        con.execute('DELETE FROM site_support_settings')
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844},reduced_motion='reduce',service_workers='block',device_scale_factor=1)
            external=[]
            def guard(route):
                if urlsplit(route.request.url).hostname not in ('localhost','127.0.0.1'):
                    external.append(urlsplit(route.request.url).hostname)
                    route.abort()
                else:
                    route.continue_()
            context.route('**/*',guard)
            try:
                page=context.new_page()
                page.goto(browser_https+'/')
                expect(page.locator('.hero-copy h1')).to_be_visible()
                expect(page.locator('.footer-support')).to_be_hidden()
                cookie=page.locator('.cookie-notice button')
                if cookie.is_visible():cookie.click()
                browser_login(page,'owner@example.test')
                page.evaluate("nav('/admin')")
                entry=page.locator('.admin-hub-support')
                expect(entry).to_be_visible()
                entry.click()
                form=page.locator('#admin-support-form')
                expect(form).to_be_visible()
                form.locator('[name=provider]').fill('Example')
                form.locator('[name=url]').fill(url)
                form.locator('[data-support-preview]').click()
                img=form.locator('[data-support-preview-result] img')
                def check_preview(expected,tag,*,user_revealed=False):
                    expect(img).to_be_visible()
                    expect(form.locator('[data-support-preview]')).to_be_enabled()
                    # Automatic initialization and viewport resize do not
                    # steal scroll. Explicit preview clicks must reveal the QR
                    # without any test-driven scrolling or hiding overlays.
                    if not user_revealed:
                        img.evaluate("e=>e.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'})")
                    img.evaluate("async e=>{await e.decode();await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}")
                    assert img.evaluate("""e=>{
                      const r=e.getBoundingClientRect(),h=document.querySelector('.site-header')?.getBoundingClientRect();
                      const v=window.visualViewport,top=Math.max(h?.bottom||0,v?.offsetTop||0);
                      return r.top>=top-1&&r.bottom<=(v?.offsetTop||0)+(v?.height||innerHeight)+1&&
                        [r.left+2,r.right-2].every(x=>[r.top+2,r.bottom-2].every(y=>document.elementFromPoint(x,y)===e));
                    }"""),(engine,tag,'QR must be visible and unobstructed')
                    src=img.get_attribute('src')
                    assert src.startswith('data:image/png;base64,')
                    raw=b64decode(src.split(',',1)[1],validate=True)
                    with Image.open(BytesIO(raw)) as image:
                        assert any(code.text==expected for code in zxingcpp.read_barcodes(image)),(engine,tag,'source PNG')
                        assert image.width==image.height and image.width%12==0
                        modules=image.width//12
                    geometry=img.evaluate("""e=>({width:e.clientWidth,height:e.clientHeight,natural:e.naturalWidth,css:getComputedStyle(e).imageRendering})""")
                    assert geometry['natural']==modules*12 and geometry['width']==geometry['height'] and geometry['width']%modules==0 and geometry['width']>=3*modules,(engine,tag,geometry,modules)
                    out=OUTPUT/'managed-support';out.mkdir(parents=True,exist_ok=True)
                    rendered=img.screenshot(path=str(out/f'{engine}-preview-{tag}.png'),animations='disabled')
                    with Image.open(BytesIO(rendered)) as image:
                        assert any(code.text==expected for code in zxingcpp.read_barcodes(image)),(engine,tag,'rendered PNG',geometry)
                    return src
                check_preview(url,'initial-390',user_revealed=True)
                form.locator('[name=enabled]').check(force=True)
                form.locator('label.shursh-checkbox:has(> input[name="confirmed_public"])').locator('.shursh-checkbox-mark').click()
                expect(form.locator('[name=confirmed_public]')).to_be_checked()
                form.locator('[name=current_password]').fill('valid-password')
                form.locator('[type=submit]').click()
                footer=page.locator('.footer-support')
                expect(footer).to_be_visible()
                page.evaluate("nav('/profile')")
                trigger=page.locator('.profile-support [data-action="support-project"]')
                expect(trigger).to_be_visible()
                trigger.scroll_into_view_if_needed()
                expect(page.locator('.profile-support h2')).to_have_text('сделать доброе дело')
                # Hold the real public config request; a later modal must not be overwritten.
                page.evaluate("""()=>{
                    window.__supportOriginalFetch=window.fetch.bind(window);
                    window.fetch=(input,init)=>input==='/api/support/config'&&window.__holdSupport?
                        new Promise(resolve=>{window.__releaseSupport=()=>resolve(window.__supportOriginalFetch(input,init))}):
                        window.__supportOriginalFetch(input,init);
                    window.__holdSupport=true;
                }""")
                trigger.click()
                page.wait_for_function("typeof window.__releaseSupport==='function'")
                page.evaluate("modal({title:'Контрольный диалог',content:'<p>Проверка</p>'})")
                control=page.get_by_role('dialog',name='Контрольный диалог')
                expect(control).to_be_visible()
                page.evaluate("""async()=>{
                    const pending=supportConfigPending;
                    window.__holdSupport=false;
                    window.__releaseSupport();
                    await pending;
                    await new Promise(requestAnimationFrame);
                    window.fetch=window.__supportOriginalFetch;
                }""")
                expect(control).to_be_visible()
                expect(page.locator('.support-modal')).to_have_count(0)
                control.locator('.modal-close').click()
                expect(control).to_have_count(0)
                # Out-of-order public reads must join the latest result, not return old data.
                result=page.evaluate("""async()=>{
                    const original=window.fetch;
                    const responders=[];
                    window.fetch=(input,init)=>input==='/api/support/config'?
                        new Promise(resolve=>responders.push(resolve)):original(input,init);
                    const current=supportConfig;
                    try{
                        const first=refreshSupportConfig({force:true}),second=refreshSupportConfig({force:true});
                        let done=false;
                        void first.then(()=>{done=true});
                        const stale={enabled:true,url:'https://stale.example.org/pay',qr:current.qr,modules:current.modules};
                        responders[0](new Response(JSON.stringify(stale),{status:200}));
                        await new Promise(resolve=>setTimeout(resolve,30));
                        const premature=done;
                        responders[1](new Response(JSON.stringify({enabled:true,...current}),{status:200}));
                        const [a,b]=await Promise.all([first,second]);
                        return {premature,first:a.url,second:b.url,current:supportConfig.url};
                    }finally{window.fetch=original;}
                }""")
                assert result=={'premature':False,'first':url,'second':url,'current':url},result
                trigger.click()
                dialog=page.locator('.support-modal')
                expect(dialog).to_be_visible()
                expect(dialog).to_have_attribute('aria-label','сделать доброе дело')
                expect(dialog.locator('.support-bank-link')).to_have_attribute('href',url)
                frame=dialog.locator('.support-qr-frame')
                frame.scroll_into_view_if_needed()
                page.evaluate("()=>document.querySelector('.support-qr-frame img').decode()")
                with Image.open(BytesIO(frame.screenshot(animations='disabled'))) as image:
                    assert any(code.text==url for code in zxingcpp.read_barcodes(image))
                out=OUTPUT/'managed-support';out.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(out/f'{engine}-dense-mobile.png'),animations='disabled')
                dialog.locator('.modal-close').click()
                expect(dialog).to_have_count(0)
                page.evaluate("nav('/admin/support')")
                expect(form.locator('[name=enabled]')).to_be_checked()
                separate_qr='https://qr.example.org/another'
                previous_src=check_preview(url,'before-edit')
                form.locator('[name=qr_url]').fill(separate_qr)
                expect(img).to_have_count(0)
                form.locator('[name=copy_title]').fill('Помочь проекту')
                form.locator('[name=copy_heading]').fill('Новый заголовок')
                form.locator('[name=copy_description]').fill('Текст <b>без HTML</b>')
                form.locator('[name=copy_button]').fill('Перевести')
                expect(form.locator('[data-support-button-label]')).to_have_text('Перевести')
                form.locator('[name=copy_qr_label]').fill('Новый QR')
                expect(form.locator('[name=copy_qr_hint]')).to_have_value('или нажми кнопку')
                form.locator('[name=copy_qr_hint]').fill('')
                expect(form.locator('.support-qr-hint')).to_be_hidden()
                form.locator('[name=copy_qr_hint]').fill('Или выбери кнопку')
                expect(form.locator('.support-qr-hint')).to_have_text('Или выбери кнопку')
                form.locator('[name=copy_sum_note]').fill('Новое примечание')
                form.locator('[name=copy_footer]').fill('Спасибо!')
                expect(form.locator('[data-support-preview]')).to_be_enabled()
                form.locator('[data-support-preview]').click()
                assert check_preview(separate_qr,'changed-390',user_revealed=True)!=previous_src
                for width,height in ((1440,900),(390,844),(320,568)):
                    page.set_viewport_size({'width':width,'height':height})
                    page.wait_for_function("([w,h])=>innerWidth===w&&innerHeight===h",arg=[width,height])
                    check_preview(separate_qr,f'changed-{width}')
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
                    cols=form.locator('.admin-support-layout').evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length")
                    assert cols==(2 if width>600 else 1)
                    page.screenshot(path=str(out/f'{engine}-editor-{width}.png'),animations='disabled')
                form.locator('label.shursh-checkbox:has(> input[name="confirmed_public"])').locator('.shursh-checkbox-mark').click()
                expect(form.locator('[name=confirmed_public]')).to_be_checked()
                form.locator('[name=current_password]').fill('valid-password')
                form.locator('[type=submit]').click()
                expect(form.locator('[name=current_password]')).to_have_value('')
                footer.scroll_into_view_if_needed()
                footer.click()
                expect(dialog).to_have_attribute('aria-label','Помочь проекту')
                expect(dialog.locator('.support-copy h3')).to_have_text('Новый заголовок')
                expect(dialog.locator('.support-copy p').first).to_have_text('Текст <b>без HTML</b>')
                expect(dialog.locator('.support-copy b')).to_have_count(0)
                expect(dialog.locator('.support-bank-link')).to_have_text('Перевести')
                expect(dialog.locator('.support-bank-link')).to_have_attribute('href',url)
                expect(dialog.locator('.support-qr-label')).to_have_text('Новый QR')
                expect(dialog.locator('.support-qr-hint')).to_have_text('Или выбери кнопку')
                expect(dialog.locator('.support-mobile-arrow')).to_be_visible()
                expect(dialog.locator('.support-hint-arrow')).to_be_hidden()
                expect(dialog.locator('.support-foot-left')).to_have_text('Спасибо!')
                page.evaluate("()=>document.querySelector('.support-qr-frame img').decode()")
                with Image.open(BytesIO(dialog.locator('.support-qr-frame').screenshot(animations='disabled'))) as image:
                    assert any(code.text==separate_qr for code in zxingcpp.read_barcodes(image))
                dialog.locator('.modal-close').click()
                expect(dialog).to_have_count(0)
                page.reload()
                expect(form.locator('[name=qr_url]')).to_have_value(separate_qr)
                expect(form.locator('[name=copy_button]')).to_have_value('Перевести')
                expect(form.locator('[name=copy_qr_hint]')).to_have_value('Или выбери кнопку')
                expect(form.locator('[name=enabled]')).to_be_checked()
                enabled_label=form.locator('label.shursh-checkbox:has(> input[name="enabled"])')
                enabled_label.locator('.shursh-checkbox-mark').click()
                expect(form.locator('[name=enabled]')).not_to_be_checked()
                confirmed_label=form.locator('label.shursh-checkbox:has(> input[name="confirmed_public"])')
                confirmed_label.locator('.shursh-checkbox-mark').click()
                expect(form.locator('[name=confirmed_public]')).to_be_checked()
                page.screenshot(path=str(out/f'{engine}-disable-checkbox.png'),animations='disabled')
                form.locator('[name=current_password]').fill('valid-password')
                form.locator('[type=submit]').click()
                expect(footer).to_be_hidden()
                assert not external,external
            finally:
                context.close()
                browser.close()
    finally:
        with db.transaction(write=True) as con:
            con.execute('DELETE FROM site_support_settings')


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_santa_game_progress_real_app_polling_and_themes(browser_https,application,engine,monkeypatch):
    """Real game renderer, auth cookies, PATCH and scheduled roster polling."""
    from test_cloud import call,login,IDS
    from cloud import db
    from uuid import uuid4
    monkeypatch.setenv('SHURSH_ADMIN_EMAILS','owner@example.test')
    owner=login(application)
    member=login(application,'other@example.test')
    uid=IDS['owner@example.test']
    theme_path=f'/api/admin/users/{uid}/themes'
    with db.transaction(write=True) as con:
        con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))
    eid=call(owner,'POST','/api/santas',{'title':'Прогресс '+uuid4().hex[:8]},201).json['id']
    base=f'/api/santas/{eid}'
    member_base=f'/api/member/{eid}'
    key=call(owner,'GET',base).json['event']['invite_key']
    call(member,'POST',f'/api/invites/{key}/join',{'name':'Участник'},201)
    call(owner,'POST',base+'/participants',{'name':'Гость'},201)
    call(owner,'POST',base+'/draw',{})
    call(owner,'PATCH',theme_path,{'theme':'winter','enabled':True,'revision':0})
    call(owner,'PATCH','/api/profile/theme',{'theme':'base','revision':1})
    out=OUTPUT/'santa-game-progress';out.mkdir(parents=True,exist_ok=True)
    records=[]
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            ctx=browser.new_context(viewport={'width':1440,'height':900},
                ignore_https_errors=True,service_workers='block',reduced_motion='reduce')
            try:
                page=ctx.new_page()
                page.set_default_timeout(15000)
                errors=[];requests=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('request',lambda r:requests.append((r.method,urlsplit(r.url).path)))
                page.goto(browser_https+'/')
                browser_login(page)
                cookie=page.locator('.cookie-notice button')
                if cookie.is_visible():cookie.click()
                page.goto(browser_https+f'/santa/{eid}')
                card=page.locator('[data-santa-progress]')
                expect(card).to_be_visible()
                expect(card.locator('.sp-steps>li')).to_have_count(4)
                expect(card.locator('[data-render-key="progress-wishes"] strong')).to_have_text('Указали предпочтения')
                expect(card).to_have_attribute('data-layout','grid')
                expect(card.locator('img,.sp-mascot,[data-render-key="progress-joined"]')).to_have_count(0)
                assert all(x.endswith('/3') for x in card.locator('.sp-count').all_inner_texts())
                def choose_layout(value):
                    page.locator('.santa-game-menu summary').click()
                    page.locator('[data-action="santa-progress-settings"]').click()
                    dialog=page.get_by_role('dialog',name='Настройки отображения')
                    expect(dialog).to_be_visible()
                    dialog.locator(f'input[name=progress_layout][value={value}]').check()
                    dialog.get_by_role('button',name='Сохранить').click()
                    expect(card).to_have_attribute('data-layout',value)
                    expect(dialog).to_have_count(0)
                choose_layout('list')
                expect(card.locator('.sp-track')).to_have_count(4)
                sent=page.locator('[data-santa-progress-action="sent"]')
                received=page.locator('[data-santa-progress-action="received"]')
                expect(sent).to_have_attribute('aria-disabled','true')
                expect(received).to_have_attribute('aria-disabled','false')
                expect(sent).to_have_attribute('aria-pressed','false')
                page.locator('[data-action="reveal"]').click()
                expect(sent).to_have_attribute('aria-disabled','false')
                expect(card.locator('[data-render-key="progress-revealed"] .sp-track')).to_have_attribute('aria-valuenow','1')
                page.evaluate("""()=>{
                  window.__progressRefs={main:document.querySelector('#page-view>main'),
                    card:document.querySelector('[data-santa-progress]'),
                    heroImg:document.querySelector('.santa-hero-art img'),
                    step:document.querySelector('[data-render-key="progress-wishes"]'),
                    roster:document.querySelector('[data-santa-roster]'),
                    controls:document.querySelector('[data-santa-progress-controls]'),
                    sent:document.querySelector('[data-santa-progress-action=sent]'),
                    chat:document.querySelector('#game-chat-input')};
                }""")
                patch_count=sum(m=='PATCH' and p==base+'/progress' for m,p in requests)
                detail_count=sum(m=='GET' and p==base for m,p in requests)
                sent.focus()
                sent.press('Space')
                expect(sent).to_have_attribute('aria-pressed','true')
                expect(sent).to_have_attribute('aria-disabled','false')
                expect(card.locator('[data-render-key="progress-sent"] .sp-track')).to_have_attribute('aria-valuenow','1')
                assert page.evaluate('document.activeElement===window.__progressRefs.sent')
                sent.click()
                expect(sent).to_have_attribute('aria-pressed','false')
                expect(sent).to_have_attribute('aria-disabled','false')
                expect(card.locator('[data-render-key="progress-sent"] .sp-track')).to_have_attribute('aria-valuenow','0')
                assert sum(m=='PATCH' and p==base+'/progress' for m,p in requests)==patch_count+2
                assert sum(m=='GET' and p==base for m,p in requests)==detail_count
                chat=page.locator('#game-chat-input')
                chat.fill('Черновик не должен исчезнуть')
                chat.focus()
                page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                before_scroll=page.evaluate('scrollY')
                poll_count=sum(m=='GET' and p==base+'/roster' for m,p in requests)
                # Same roster signature, changed aggregate. Wait for the real
                # scheduler, not a manually called refresh or a mocked response.
                changed=call(member,'PATCH',member_base+'/progress',{'field':'received','value':True,'revision':0}).json
                assert changed['progress']['received']==1 and changed['progress']['sent']==0
                expect(card.locator('[data-render-key="progress-received"] .sp-track')).to_have_attribute('aria-valuenow','1',timeout=70000)
                assert sum(m=='GET' and p==base+'/roster' for m,p in requests)>poll_count
                assert page.evaluate("""()=>{const r=window.__progressRefs;
                  return r.main===document.querySelector('#page-view>main')&&r.card===document.querySelector('[data-santa-progress]')&&
                    r.heroImg===document.querySelector('.santa-hero-art img')&&r.step===document.querySelector('[data-render-key="progress-wishes"]')&&
                    r.roster===document.querySelector('[data-santa-roster]')&&document.querySelector('[data-santa-progress]').dataset.layout==='list'&&
                    r.controls===document.querySelector('[data-santa-progress-controls]')&&r.sent===document.querySelector('[data-santa-progress-action=sent]')&&
                    r.chat===document.querySelector('#game-chat-input')&&document.activeElement===r.chat;
                }""")
                expect(chat).to_have_value('Черновик не должен исчезнуть')
                assert abs(page.evaluate('scrollY')-before_scroll)<=2
                expect(received).to_have_attribute('aria-pressed','false')
                expect(received).to_have_attribute('aria-disabled','false')
                # Snapshot original app geometry under both account-owned themes.
                for theme in ('base','winter'):
                    if theme=='winter':
                        reply=page.evaluate("""async()=>await api('/api/profile/theme',{method:'PATCH',body:{theme:'winter',revision:2}})""")
                        assert reply['theme']['active']=='winter'
                        expect(page.locator('html')).to_have_attribute('data-christmas','')
                    else:
                        assert not page.evaluate("document.documentElement.hasAttribute('data-christmas')")
                    for layout in ('grid','list'):
                        choose_layout(layout)
                        for width,height in ((320,568),(390,844),(650,844),(651,844),(768,1024),(900,900),(901,900),(1024,900),(1440,900)):
                            page.set_viewport_size({'width':width,'height':height})
                            page.evaluate("""async()=>{
                              await document.fonts.ready;
                              await document.querySelector('.santa-hero-art img').decode();
                              await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                            }""")
                            data=card.evaluate("""el=>{
                              const b=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}};
                              const steps=[...el.querySelectorAll('.sp-steps > .sp-step')],lane=steps.map(b),box=b(el);
                              const intersects=(a,c)=>Math.min(a.right,c.right)-Math.max(a.x,c.x)>1&&Math.min(a.bottom,c.bottom)-Math.max(a.y,c.y)>1;
                              const overlap=lane.some((a,i)=>lane.some((c,j)=>i!==j&&intersects(a,c)));
                              const columns=new Set(lane.map(r=>Math.round(r.x))).size;
                              const brokenWords=[],leafOverlaps=[],clipped=[];
                              for(const step of steps){
                                const text=step.querySelector('strong').firstChild;
                                for(const match of text.textContent.matchAll(/\S+/g)){
                                  const range=document.createRange();range.setStart(text,match.index);range.setEnd(text,match.index+match[0].length);
                                  if(new Set([...range.getClientRects()].map(r=>Math.round(r.top))).size>1)brokenWords.push(match[0]);
                                }
                                const leaves=[...step.querySelectorAll('.sp-step-icon,strong,.sp-count,.sp-track,.sp-percent')].map(b);
                                if(leaves.some((r,i)=>leaves.some((s,j)=>i!==j&&intersects(r,s))))leafOverlaps.push(step.dataset.renderKey);
                                const bounds=b(step);
                                if(step.scrollWidth>step.clientWidth+1||leaves.some(r=>r.x<bounds.x-1||r.right>bounds.right+1||r.bottom>bounds.bottom+1))clipped.push(step.dataset.renderKey);
                              }
                              const isolated=steps.length===4&&!el.querySelector('img,.sp-mascot,.steps,.step,.mascot,.summary,.step-content,.step-icon,.step-head,.step-sub,.track,.percent,.count,.done,.unknown');
                              const wordPolicy=steps.every(step=>{const s=getComputedStyle(step.querySelector('strong'));return s.overflowWrap==='normal'&&s.wordBreak==='normal'&&s.hyphens==='none'});
                              return {width:innerWidth,height:innerHeight,card:box,overlap,columns,isolated,wordPolicy,brokenWords,leafOverlaps,clipped,
                                overflow:document.documentElement.scrollWidth-innerWidth,rows:lane,
                                controls:[...document.querySelectorAll('[data-santa-progress-action]')].map(b)};
                            }""")
                            assert not data['overlap'] and data['overflow']<=2,data
                            assert data['columns']==(1 if layout=='list' else 2 if width<=900 else 4),data
                            assert data['isolated'] and data['wordPolicy'] and not data['brokenWords'],data
                            assert len(data['rows'])==4 and not data['clipped'] and not data['leafOverlaps'],data
                            if layout=='grid' and width<=650:
                                a,b,c,d=data['rows']
                                assert abs(a['y']-b['y'])<=1 and abs(c['y']-d['y'])<=1,data
                                assert abs(a['x']-c['x'])<=1 and abs(b['x']-d['x'])<=1,data
                                assert a['right']<=b['x']+1 and a['bottom']<=c['y']+1,data
                                assert max(r['h'] for r in data['rows'])-min(r['h'] for r in data['rows'])<=1,data
                            assert all(r['h']>=44 for r in data['controls']),data
                            card.screenshot(path=str(out/f'{engine}-{theme}-{layout}-{width}.png'),animations='disabled')
                            if width==320:
                                reachability={}
                                for name,selector in (('first-step','.sp-step:first-child'),('last-step','.sp-step:last-child')):
                                    target=card.locator(selector)
                                    probe=target.evaluate("""async el=>{
                                      const header=document.querySelector('.site-header');
                                      const settle=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                                      for(let i=0;i<5;i++){
                                        const y=el.getBoundingClientRect().top+scrollY-header.getBoundingClientRect().bottom-12;
                                        window.scrollTo({top:Math.max(0,y),behavior:'instant'});await settle();
                                      }
                                      const r=el.getBoundingClientRect(),h=header.getBoundingClientRect();
                                      const hit=document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2);
                                      return {headerBottom:h.bottom,top:r.top,bottom:r.bottom,
                                        headerFixed:['fixed','sticky'].includes(getComputedStyle(header).position)&&Math.abs(h.top)<=1&&h.bottom>0,
                                        reachable:r.top>=h.bottom-1&&r.bottom<=innerHeight+1&&el.contains(hit)};
                                    }""")
                                    assert probe['headerFixed'] and probe['reachable'],(engine,theme,layout,name,probe)
                                    reachability[name]=probe
                                    page.screenshot(path=str(out/f'{engine}-{theme}-{layout}-{width}-header-{name}.png'),animations='disabled')
                                data['headerReachability']=reachability
                            records.append({'theme':theme,'layout':layout,**data})
                assert page.evaluate("""()=>{
                  const s=activeGameContext;
                  return readSantaProgressLayout(s)==='list'&&
                    readSantaProgressLayout({...s,event:{...s.event,id:'different-game'}})==='grid'&&
                    readSantaProgressLayout({...s,currentUserId:'different-account'})==='grid'&&
                    readSantaProgressLayout({...s,memberView:true,memberId:999999})==='grid'&&
                    !saveSantaProgressLayout(s,'invalid');
                }""")
                page.set_viewport_size({'width':390,'height':844})
                def mobile_columns(expected):
                    assert card.evaluate("""el=>new Set([...el.querySelectorAll('.sp-steps > .sp-step')].map(e=>Math.round(e.getBoundingClientRect().x))).size""")==expected
                page.reload()
                expect(card).to_have_attribute('data-layout','list')
                expect(card.locator('.sp-steps>li')).to_have_count(4)
                mobile_columns(1)
                choose_layout('grid')
                mobile_columns(2)
                page.reload()
                expect(card).to_have_attribute('data-layout','grid')
                mobile_columns(2)
                choose_layout('list')
                mobile_columns(1)
                choose_layout('grid')
                mobile_columns(2)
                assert not errors,errors
                assert sum(m=='PATCH' and p==base+'/progress' for m,p in requests)==patch_count+2
            finally:
                ctx.close()
                browser.close()
        (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        call(owner,'DELETE',base,{})
        with db.transaction(write=True) as con:
            con.execute('DELETE FROM user_theme_preferences WHERE user_id=?',(uid,))

@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_santa_fixed_layout_and_all_viewers(browser_https,application,engine):
    """Real owner/member/guest routes, fallback recovery and fixed responsive layout."""
    from test_cloud import call,login
    from uuid import uuid4
    owner=login(application)
    member=login(application,'other@example.test')
    eid=call(owner,'POST','/api/santas',{'title':'Board '+uuid4().hex[:8]},201).json['id']
    base=f'/api/santas/{eid}'
    key=call(owner,'GET',base).json['event']['invite_key']
    call(member,'POST',f'/api/invites/{key}/join',{'name':'Участник'},201)
    token=call(owner,'POST',base+'/participants',{'name':'Гость'},201).json['participant_token']
    call(member,'PATCH',f'/api/member/{eid}/preferences',{'wanted':'','unwanted':'Сладкое'})
    out=OUTPUT/'santa-board';out.mkdir(parents=True,exist_ok=True)
    records=[]
    viewer_states={}
    avatars=[call(c,'GET','/api/profile/me').json['profile']['avatar_emoji'] for c in (owner,member)]+['👤']
    def expected_columns(role,status):
        right=['event']
        if role=='owner' and status=='open':right.append('exclusions')
        if status!='open':right.append('memory')
        right.append('recipient')
        if role=='guest':right.append('link')
        return [['participants','wishes'],right]
    def columns(grid):
        return grid.evaluate("""el=>[...el.children].map(c=>[...c.children].filter(n=>n.dataset.santaBlock&&n.dataset.santaBlock!=='chat').map(n=>n.dataset.santaBlock))""")
    def check_structure(page,grid,role,status):
        expect(grid.locator(':scope > div')).to_have_count(2)
        assert columns(grid)==expected_columns(role,status),(role,status,columns(grid))
        expect(page.locator('[data-santa-board],[data-board-edit],[data-board-handle],[data-board-width],.santa-board-toolbar,.santa-board-card-tools')).to_have_count(0)
        expect(page.locator('[data-santa-progress]')).to_have_count(1)
        expect(grid.locator('[data-santa-progress]')).to_have_count(0)
        expect(grid.locator('[data-santa-roster] .emoji-avatar')).to_have_text(avatars)
        assert grid.evaluate("""el=>el.previousElementSibling.matches('[data-santa-progress-controls]')&&el.previousElementSibling.previousElementSibling.matches('[data-santa-progress]')""")
        expect(page.locator('#game-chat')).to_have_count(1)
        assert grid.evaluate("""el=>{const chat=document.querySelector('#game-chat');return chat.parentElement===el.firstElementChild||chat===el.nextElementSibling}""")
    def measure(page,grid,width,height,role,phase):
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_function("([w,h])=>innerWidth===w&&innerHeight===h",arg=[width,height])
        page.evaluate("async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}")
        geometry=grid.evaluate("""el=>{
          const [left,right]=el.children;
          const panels=[...el.querySelectorAll(':scope > div > [data-santa-block]')];
          const chat=document.querySelector('#game-chat');if(!panels.includes(chat))panels.push(chat);
          panels.push(document.querySelector('[data-santa-progress]'));
          const r=panels.map(n=>n.getBoundingClientRect()),l=left.getBoundingClientRect(),rr=right.getBoundingClientRect();
          return {overflow:document.documentElement.scrollWidth-innerWidth,
            overlap:r.some((a,i)=>r.some((b,j)=>i!==j&&Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)),
            columns:getComputedStyle(el).gridTemplateColumns.split(' ').length,
            ratio:l.width/rr.width,left:[l.x,l.y,l.right,l.bottom],right:[rr.x,rr.y,rr.right,rr.bottom]};
        }""")
        assert geometry['overflow']<=2 and not geometry['overlap'],(role,phase,width,geometry)
        assert geometry['columns']==(1 if width<=760 else 2),geometry
        if width>760:
            assert abs(geometry['ratio']-1.35/.85)<.02,geometry
            assert abs(geometry['left'][1]-geometry['right'][1])<=1,geometry
        else:
            assert geometry['left'][3]<=geometry['right'][1]+1,geometry
        check_structure(page,grid,role,phase)
        hero=page.locator('.santa-game-hero')
        status=hero.locator('.santa-status-glass')
        expect(status).to_have_text({'open':'Приём открыт','drawn':'Игра началась','finished':'Игра завершена'}[phase])
        expect(hero.locator('.section-label')).to_have_count(0)
        assert hero.evaluate("""el=>{
          const p=el.getBoundingClientRect(),info=el.querySelector('.santa-game-info'),
                art=el.querySelector('.santa-hero-art').getBoundingClientRect(),
                r=info.getBoundingClientRect(),t=info.querySelector('h1').getBoundingClientRect(),
                d=info.querySelector('p').getBoundingClientRect(),
                s=info.querySelector('.santa-status-glass').getBoundingClientRect();
          return r.left>=art.right-1&&r.right<=p.right+1&&t.bottom<=d.top+1&&d.bottom<=s.top+1&&s.bottom<=p.bottom+1;
        }"""),(role,phase,width)
        menu=hero.locator('.santa-game-menu')
        if role=='owner':
            expect(menu).to_have_count(1)
            expect(menu.locator('[data-action="delete-santa"]')).to_be_hidden()
            menu.locator('summary').click()
            expect(menu.locator('[data-action="delete-santa"]')).to_be_visible()
            expect(menu.locator('[data-action="edit-santa-identity"]')).to_be_visible()
            expect(menu.locator('[data-action="finish-santa"]')).to_have_count(0 if phase=='finished' else 1)
            assert menu.locator('.santa-game-popover').evaluate("""e=>{
              const r=e.getBoundingClientRect();
              return r.left>=0&&r.right<=innerWidth+1&&[...e.querySelectorAll('button')].every(b=>b.getBoundingClientRect().height>=44);
            }""")
            page.keyboard.press('Escape')
            expect(menu).not_to_have_attribute('open','')
        else:
            expect(menu).to_have_count(1)
            menu.locator('summary').click()
            expect(menu.locator('[data-action="santa-progress-settings"]')).to_be_visible()
            expect(menu.locator('[data-action="delete-santa"],[data-action="finish-santa"],[data-action="edit-santa-identity"]')).to_have_count(0)
            page.keyboard.press('Escape')
            expect(menu).not_to_have_attribute('open','')
        records.append({'role':role,'phase':phase,'width':width,**geometry})
    try:
        with sync_playwright() as play:
            browser=getattr(play,engine).launch(headless=True)
            try:
                for role,email,route in (
                    ('owner','owner@example.test',f'/santa/{eid}'),
                    ('member','other@example.test',f'/santa/{eid}'),
                    ('guest',None,f'/p/{token}')):
                    ctx=browser.new_context(viewport={'width':1440,'height':900},
                        ignore_https_errors=True,service_workers='block',reduced_motion='reduce')
                    try:
                        page=ctx.new_page()
                        errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        if email:
                            page.goto(browser_https+'/')
                            browser_login(page,email)
                        if role=='member':
                            # Force a legacy first response; an authorized roster update must recover.
                            def legacy(route):
                                response=route.fetch()
                                data=response.json()
                                data.pop('progress',None);data.pop('my_progress',None)
                                route.fulfill(response=response,json=data)
                            page.route('**/api/member/'+str(eid),legacy)
                        page.goto(browser_https+route)
                        card=page.locator('[data-santa-progress]')
                        expect(card).to_be_visible()
                        expect(card.locator('img,.sp-mascot,[data-render-key="progress-joined"]')).to_have_count(0)
                        expect(card).to_have_attribute('data-layout','grid')
                        assert all(x.endswith('/3') for x in card.locator('.sp-count').all_inner_texts())
                        if role=='member':
                            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        expect(card.locator('[data-render-key="progress-wishes"] .sp-count')).to_have_text('1/3',timeout=30000)
                        expect(card.locator('[data-render-key="progress-wishes"] strong')).to_have_text('Указали предпочтения')
                        expect(card.locator('.sp-track')).to_have_count(4)
                        grid=page.locator('.santa-detail-layout')
                        expect(grid).to_be_visible()
                        check_structure(page,grid,role,'open')
                        expect(grid.locator('[data-santa-block="memory"]')).to_have_count(0)
                        # Previously saved custom order/width must not affect any viewer.
                        page.evaluate("""()=>{
                            const state=activeGameContext,identity=state.currentUserId?'u:'+state.currentUserId:'g:'+state.memberId;
                            localStorage.setItem('shursh-santa-layout-v1:'+identity+':'+state.event.id,JSON.stringify({order:['chat','event','wishes','progress','participants'],wide:['event','participants']}));
                        }""")
                        page.reload()
                        expect(grid).to_be_visible()
                        check_structure(page,grid,role,'open')
                        page.locator('.santa-game-menu summary').click()
                        page.locator('[data-action="santa-progress-settings"]').click()
                        settings=page.get_by_role('dialog',name='Настройки отображения')
                        expect(settings).to_be_visible()
                        settings.locator('input[name=progress_layout][value=list]').check()
                        settings.get_by_role('button',name='Сохранить').click()
                        expect(card).to_have_attribute('data-layout','list')
                        expect(settings).to_have_count(0)
                        page.reload()
                        expect(card).to_have_attribute('data-layout','list')
                        page.locator('.santa-game-menu summary').click()
                        page.locator('[data-action="santa-progress-settings"]').click()
                        expect(settings).to_be_visible()
                        settings.locator('input[name=progress_layout][value=grid]').check()
                        settings.get_by_role('button',name='Сохранить').click()
                        expect(card).to_have_attribute('data-layout','grid')
                        expect(settings).to_have_count(0)
                        chat=page.locator('#game-chat-input')
                        chat.fill('Несохранённый черновик')
                        page.evaluate("window.__boardRefs=[document.querySelector('[data-santa-progress]'),document.querySelector('#game-chat-input'),document.querySelector('[data-santa-roster]')]")
                        for width,height in ((320,568),(390,844),(760,900),(761,900),(900,900),(901,900),(1440,900)):
                            measure(page,grid,width,height,role,'open')
                            assert page.evaluate("window.__boardRefs.every((n,i)=>n===document.querySelector(['[data-santa-progress]','#game-chat-input','[data-santa-roster]'][i]))")
                            expect(chat).to_have_value('Несохранённый черновик')
                        chat.evaluate("el=>el.blur()")
                        page.set_viewport_size({'width':390,'height':844})
                        expect(page.locator('.santa-detail-layout + #game-chat')).to_have_count(1)
                        assert page.evaluate("window.__boardRefs.every((n,i)=>n===document.querySelector(['[data-santa-progress]','#game-chat-input','[data-santa-roster]'][i]))")
                        expect(chat).to_have_value('Несохранённый черновик')
                        check_structure(page,grid,role,'open')
                        page.evaluate("scrollTo({top:0,behavior:'instant'})")
                        page.screenshot(path=str(out/f'{engine}-{role}.png'),animations='disabled')
                        assert not errors,errors
                        viewer_states[role]=(route,ctx.storage_state())
                    finally:
                        ctx.close()
                # Advance the actual disposable game, preserving each viewer's
                # authenticated session and historical localStorage across phases.
                for phase,action in (('drawn','draw'),('finished','finish')):
                    call(owner,'POST',base+'/'+action,{})
                    for role,(route,storage) in viewer_states.items():
                        ctx=browser.new_context(viewport={'width':1440,'height':900},
                            ignore_https_errors=True,service_workers='block',reduced_motion='reduce',storage_state=storage)
                        try:
                            page=ctx.new_page()
                            errors=[]
                            page.on('pageerror',lambda error:errors.append(str(error)))
                            page.goto(browser_https+route)
                            grid=page.locator('.santa-detail-layout')
                            expect(grid).to_be_visible()
                            check_structure(page,grid,role,phase)
                            memory=grid.locator(':scope > div:nth-child(2) > [data-santa-block="memory"]')
                            expect(memory).to_have_count(1)
                            expect(memory.locator('h2')).to_have_text('Фото на память')
                            if phase=='drawn':
                                expect(memory).to_contain_text('Фото можно добавить после завершения игры')
                            else:
                                expect(memory).to_have_attribute('aria-label','Общее фото на память')
                            expect(memory.locator('#santa-memory-input')).to_have_count(1 if phase=='finished' and role=='owner' else 0)
                            expect(page.locator('#game-chat')).to_have_count(1)
                            expect(page.locator('[data-chat-room]')).to_have_count(3)
                            for width,height in ((390,844),(1440,900)):
                                measure(page,grid,width,height,role,phase)
                                page.screenshot(path=str(out/f'{engine}-{role}-{phase}-{width}.png'),animations='disabled')
                            assert not errors,errors
                        finally:
                            ctx.close()
            finally:
                browser.close()
        (out/f'{engine}-metrics.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        call(owner,'DELETE',base,{})


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_transient_owner_401_preserves_session_and_revocation_clears_it(browser_https,engine):
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            context=browser.new_context(viewport={'width':390,'height':844},ignore_https_errors=True)
            page=context.new_page()
            page.goto(browser_https+'/')
            browser_login(page,'other@example.test')
            page.wait_for_function("()=>ownerWarmupReady",timeout=15000)
            result=page.evaluate("""async()=>{
                const native=window.fetch,epoch=ownerSessionEpoch,id=currentUser.id;
                let checks=0;
                window.fetch=async (url,options)=>{
                    if(url==='/api/profile/me')return new Response('{"error":"temporary"}',{status:401,headers:{'Content-Type':'application/json'}});
                    if(url==='/api/me')checks++;
                    return native.call(window,url,options);
                };
                try{
                    dropOwnerRead('/api/profile/me');
                    let status;
                    try{await api('/api/profile/me');}catch(error){status=error.status;}
                    return {same:currentUser?.id===id,epoch:ownerSessionEpoch===epoch,checks,status};
                }finally{window.fetch=native;}
            }""")
            assert result=={'same':True,'epoch':True,'checks':1,'status':503},result
            # A failed session-check transport is not proof of logout.
            result=page.evaluate("""async()=>{
                const native=window.fetch,epoch=ownerSessionEpoch,id=currentUser.id;
                window.fetch=async(url,opts)=>url==='/api/me'?new Response('',{status:503}):native.call(window,url,opts);
                try{return {state:await confirmOwnerSession(),same:currentUser?.id===id,epoch:ownerSessionEpoch===epoch};}
                finally{window.fetch=native;}
            }""")
            assert result=={'state':'unavailable','same':True,'epoch':True},result
            # Cross-tab message must still clear private owner state after explicit logout.
            other=context.new_page()
            other.goto(browser_https+'/')
            expect(other.locator('.dashboard-page h1')).to_contain_text('Other')
            page.locator('header [data-action="logout"]').click()
            expect(page.locator('header [data-open="login"]')).to_be_visible()
            expect(other.locator('header [data-open="login"]')).to_be_visible()
            assert other.evaluate('currentUser===null && ownerDataCache.size===0')
            # Revocation without BroadcastChannel still clears the owner on a 401.
            browser_login(page,'other@example.test')
            page.wait_for_function("()=>ownerWarmupReady",timeout=15000)
            page.evaluate("""async()=>{
                const reply=await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
                if(!reply.ok)throw Error('logout failed');
                dropOwnerRead('/api/profile/me');
                try{await api('/api/profile/me');}catch{}
            }""")
            expect(page.locator('header [data-open="login"]')).to_be_visible()
            assert page.evaluate('currentUser===null')
            context.close()
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_session_reconnect_without_broadcast_channel(browser_https,engine):
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            context=browser.new_context(viewport={'width':390,'height':844},ignore_https_errors=True)
            context.add_init_script("window.BroadcastChannel=class{constructor(){throw new Error('restricted WebView')}}")
            page=context.new_page()
            page.goto(browser_https+'/')
            browser_login(page,'other@example.test')
            page.wait_for_function("()=>ownerWarmupReady",timeout=15000)
            assert page.evaluate("sessionChannel===null")
            # Verify PWA/BFCache reconnect hook preserves a valid session.
            page.evaluate("window.dispatchEvent(new Event('online'))")
            page.wait_for_function("()=>ownerSessionCheck===null",timeout=15000)
            assert page.evaluate("currentUser!==null")
            # Revoke the actual server session without client-side state changes.
            page.evaluate("""async()=>{
                const r=await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
                if(!r.ok)throw Error('logout failed');
                window.dispatchEvent(new Event('online'));
            }""")
            expect(page.locator('header [data-open="login"]')).to_be_visible()
            assert page.evaluate('currentUser===null && ownerDataCache.size===0')
            context.close()
        finally:
            browser.close()


@pytest.mark.browser
@pytest.mark.parametrize('engine',['chromium','webkit'])
def test_auth_footer_and_global_notice_geometry(browser_https,engine):
    out=OUTPUT/'auth-session-layout';out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as play:
        browser=getattr(play,engine).launch(headless=True)
        try:
            for width,height in ((320,568),(390,844),(568,320),(760,600),(761,600),(768,600),(1024,600),(1440,900)):
                page=browser.new_page(viewport={'width':width,'height':height},reduced_motion='reduce',ignore_https_errors=True)
                try:
                    page.goto(browser_https+'/')
                    page.locator('header [data-open="login"]').click()
                    expect(page.locator('.auth-footer-main [data-open="register"]')).to_be_visible()
                    expect(page.locator('.auth-footer-help [data-open="recover"]')).to_be_visible()
                    expect(page.locator('.auth-footer-help [data-open="resend"]')).to_be_visible()
                    page.locator('#fld-email').fill('other@example.test')
                    frames=page.evaluate("""async()=>{
                        notice('Проверка уведомления',true);
                        const sample=()=>{
                            const toast=document.querySelector('#toast-root'),dialog=document.querySelector('.modal');
                            const a=toast.getBoundingClientRect(),b=dialog.getBoundingClientRect();
                            return {visible:getComputedStyle(toast).visibility==='visible'&&a.height>0,
                                separated:a.bottom+3<=b.top||a.left>=b.right+3||a.right+3<=b.left};
                        };
                        const frames=[sample()];
                        for(let i=0;i<6;i++){await new Promise(requestAnimationFrame);frames.push(sample());}
                        return frames;
                    }""")
                    assert all(not f['visible'] or f['separated'] for f in frames),(engine,width,height,frames)
                    expect(page.locator('#toast-root>.toast')).to_be_visible()
                    expect(page.locator('.modal-toast-rail .toast')).to_have_count(0)
                    expect(page.locator('#toast-root')).to_have_attribute('data-auth-toast','')
                    expect(page.locator('.modal-backdrop')).to_have_attribute('data-auth-toast','')
                    def geometry():
                        return page.evaluate("""()=>{
                            const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,height:r.height}},
                                a=box('#toast-root'),b=box('.modal'),backdrop=document.querySelector('.modal-backdrop');
                            return {outside:a.bottom<=b.top+1||a.left>=b.right-1||a.right<=b.left+1,
                                top:a.top>=0,overflow:document.documentElement.scrollWidth-innerWidth,
                                email:document.querySelector('#fld-email').value,toast:a,dialog:b,
                                padding:getComputedStyle(backdrop).padding,viewport:[innerWidth,innerHeight]};
                        }""")
                    # Capture the actual failing state too, not only passing geometry.
                    g=geometry()
                    page.screenshot(path=str(out/f'{engine}-{width}x{height}-login-toast.png'),animations='disabled')
                    assert g['outside'] and g['top'] and g['overflow']<=2,(engine,width,height,g)
                    assert g['email']=='other@example.test'
                    page.evaluate("clearNotice()")
                    assert page.locator('.modal-backdrop').get_attribute('data-auth-toast') is None
                    assert page.locator('#toast-root').get_attribute('data-auth-toast') is None
                    assert page.locator('#toast-root').get_attribute('data-auth-toast-pending') is None
                    assert page.locator('.modal-backdrop').evaluate("el=>!el.style.getPropertyValue('padding-top')&&!el.style.getPropertyValue('--auth-toast-lane')")
                    page.screenshot(path=str(out/f'{engine}-{width}x{height}-login.png'),animations='disabled')
                    page.locator('.auth-footer-help [data-open="recover"]').click()
                    expect(page.locator('.modal')).to_have_attribute('data-auth-screen','recover')
                    expect(page.locator('#fld-email')).to_have_value('other@example.test')
                    page.evaluate("notice('Проверка восстановления')")
                    expect(page.locator('#toast-root>.toast')).to_be_visible()
                    expect(page.locator('.modal-toast-rail .toast')).to_have_count(0)
                    g=geometry()
                    page.screenshot(path=str(out/f'{engine}-{width}x{height}-recovery-toast.png'),animations='disabled')
                    assert g['outside'] and g['top'] and g['overflow']<=2,(engine,width,height,g)
                    page.locator('.modal-close').click()
                    expect(page.locator('.modal')).to_have_count(0)
                    assert page.locator('#toast-root').get_attribute('data-auth-toast') is None
                finally:
                    page.close()
        finally:
            browser.close()
