"""Anonymous public marketing document only; no staging database required."""
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest
import app as entry

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = 'https://shursh.fun'


@pytest.fixture
def client(monkeypatch):
    def no_db(*args, **kwargs):
        pytest.fail('SEO request unexpectedly queried the database')
    monkeypatch.setattr(entry.db, 'transaction', no_db)
    monkeypatch.setattr(entry.support_settings, 'managed', lambda: False)
    monkeypatch.setattr(entry.support, 'configured_url', lambda: None)
    return entry.app.test_client()


def test_clean_anonymous_home(client):
    response=client.get('/',base_url=CANONICAL)
    html=response.get_data(as_text=True)
    assert response.status_code==200
    assert response.headers['X-Robots-Tag']=='index, follow'
    assert response.headers['Cache-Control']=='no-store'
    assert html.count('<h1>')==1 and 'Частые вопросы' in html
    assert '<link rel="canonical" href="https://shursh.fun/">' in html
    assert 'application/ld+json' in html
    assert 'https://shursh.fun/pwa-social-preview.jpg' in html
    token=re.search(r'name="shursh-login-csrf" content="([A-Za-z0-9_-]{43})"',html)[1]
    assert '__Host-shursh_login_csrf='+token in response.headers['Set-Cookie']
    assert all(value in response.headers['Set-Cookie'] for value in ('Secure','HttpOnly','SameSite=Strict','Path=/'))
    assert response.headers['X-Frame-Options']=='DENY'
    assert 'script-src \'self\'' in response.headers['Content-Security-Policy']
    assert response.headers['Referrer-Policy']=='no-referrer'
    art=re.search(r'src="(/ui/[^"]+/art/crayon/hero-mascot.webp)"',html)[1]
    assert client.get(art,base_url=CANONICAL).status_code==200
    assert client.get('/pwa-512.png',base_url=CANONICAL).status_code==200
    assert client.head('/',base_url=CANONICAL).headers['X-Robots-Tag']=='index, follow'


@pytest.mark.parametrize('path,base',[
    ('/?ref=sample',CANONICAL), ('/?type=recovery',CANONICAL),
    ('/index.html',CANONICAL), ('/profile',CANONICAL), ('/admin/users',CANONICAL),
    ('/w/example',CANONICAL),('/join/example',CANONICAL),('/r/example',CANONICAL),
    ('/missing-page',CANONICAL), ('/','https://shursh.vercel.app'),
    ('/','https://shursh-preview-example.vercel.app'),('/','http://shursh.fun'),
])
def test_nonmarketing_never_indexable(client,path,base):
    response=client.get(path,base_url=base)
    assert response.headers['X-Robots-Tag']=='noindex, nofollow'
    assert response.headers['Cache-Control']=='no-store'
    assert '<link rel="canonical"' not in response.get_data(as_text=True)
    assert 'Частые вопросы' not in response.get_data(as_text=True)


def test_session_and_authorization_root(client):
    client.set_cookie('shursh_sid','x'*43,domain='shursh.fun')
    response=client.get('/',base_url=CANONICAL)
    assert response.headers['X-Robots-Tag']=='noindex, nofollow'
    assert 'Частые вопросы' not in response.get_data(as_text=True)
    client.delete_cookie('shursh_sid',domain='shursh.fun')
    assert client.get('/',base_url=CANONICAL,headers={'Authorization':'test'}).headers['X-Robots-Tag']=='noindex, nofollow'


def test_sitemap_and_robots(client):
    robots=client.get('/robots.txt',base_url=CANONICAL)
    assert robots.status_code==200 and robots.mimetype=='text/plain'
    assert robots.get_data(as_text=True)=='User-agent: *\nAllow: /\nSitemap: https://shursh.fun/sitemap.xml\n'
    sitemap=client.get('/sitemap.xml',base_url=CANONICAL)
    assert sitemap.status_code==200 and sitemap.mimetype=='application/xml'
    ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9'}
    assert [loc.text for loc in ElementTree.fromstring(sitemap.data).findall('s:url/s:loc',ns)]==[CANONICAL+'/',CANONICAL+'/guide/wishlist',CANONICAL+'/guide/secret-santa']


def test_generated_home_current():
    subprocess.run(['node','tools/render-public-home.mjs','--check'],cwd=ROOT,check=True)


@pytest.mark.parametrize('path,headline,other',[
    ('/guide/wishlist','Как создать вишлист онлайн и поделиться им','/guide/secret-santa'),
    ('/guide/secret-santa','Как организовать Тайного Санту онлайн','/guide/wishlist'),
])
def test_public_guides(client,path,headline,other):
    root=client.get('/',base_url=CANONICAL).get_data(as_text=True)
    assert 'href="'+path+'"' in root
    response=client.get(path,base_url=CANONICAL)
    html=response.get_data(as_text=True)
    assert response.status_code==200
    assert response.headers['X-Robots-Tag']=='index, follow'
    assert response.headers['Cache-Control']=='no-store'
    assert '<h1>'+headline+'</h1>' in html and html.count('<h1>')==1
    assert '<link rel="canonical" href="'+CANONICAL+path+'">' in html
    assert 'href="'+other+'"' in html
    assert '<script' not in html and 'href="/"' in html
    assert client.head(path,base_url=CANONICAL).headers['X-Robots-Tag']=='index, follow'
    for variant,host in [(path+'?ref=example',CANONICAL),(path,'https://shursh.vercel.app'),
                         (path,'https://shursh-preview-example.vercel.app'),(path,'http://shursh.fun'),
                         (path+'/',CANONICAL),(path+'/unknown',CANONICAL),(path.upper(),CANONICAL)]:
        other_response=client.get(variant,base_url=host)
        assert other_response.headers['X-Robots-Tag']=='noindex, nofollow'
        assert other_response.headers['Cache-Control']=='no-store'
        assert '<link rel="canonical"' not in other_response.get_data(as_text=True)
    client.set_cookie('shursh_sid','x'*43,domain='shursh.fun')
    assert client.get(path,base_url=CANONICAL).headers['X-Robots-Tag']=='noindex, nofollow'
    client.delete_cookie('shursh_sid',domain='shursh.fun')
    assert client.get(path,base_url=CANONICAL,headers={'Authorization':'test'}).headers['X-Robots-Tag']=='noindex, nofollow'


def test_vercel_noindex_excludes_only_marketing_routes():
    import json
    config=json.loads((ROOT/'vercel.json').read_text())
    rule=next(r for r in config['headers'] if any(h['key']=='X-Robots-Tag' for h in r['headers']))
    for path in ('/','/guide/wishlist','/guide/secret-santa'):
        assert re.fullmatch(rule['source'],path) is None
    for path in ('/profile','/w/example','/admin/users','/api/me','/guide/wishlist/',
                 '/guide/wishlist-other','/guide/secret-santa/test','/guide/WISHLIST','/guide'):
        assert re.fullmatch(rule['source'],path) is not None


@pytest.mark.parametrize('path',['/','/guide/wishlist','/guide/secret-santa'])
def test_public_social_preview(client,path):
    html=client.get(path,base_url=CANONICAL).get_data(as_text=True)
    assert '<meta property="og:image" content="https://shursh.fun/pwa-social-preview.jpg">' in html
    assert '<meta property="og:image:width" content="1200">' in html
    assert '<meta property="og:image:height" content="630">' in html
    assert '<meta property="og:image:type" content="image/jpeg">' in html
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    assert '<meta name="twitter:image" content="https://shursh.fun/pwa-social-preview.jpg">' in html
    result=client.get('/pwa-social-preview.jpg',base_url=CANONICAL)
    assert result.status_code==200 and result.mimetype=='image/jpeg'
    assert result.data==(ROOT/'public'/'pwa-social-preview.jpg').read_bytes()
    assert result.headers['Cache-Control']=='no-store' and 'Set-Cookie' not in result.headers
    assert result.headers['X-Robots-Tag']=='noindex, nofollow'
