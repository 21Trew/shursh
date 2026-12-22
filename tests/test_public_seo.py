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
    ('/?type=recovery',CANONICAL), ('/?ref=sample',CANONICAL), ('/?ref=sample&token=secret',CANONICAL),
    ('/?ref=sample&shursh_login=ok',CANONICAL), ('/?utm_source=sample&ref=bad&ref=duplicate',CANONICAL),
    ('/?utm_source=',CANONICAL), ('/?utm_source=%0a',CANONICAL), ('/?ref=sample&',CANONICAL),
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
    for variant,host in [(path+'?ref=example',CANONICAL),(path+'?type=recovery',CANONICAL),(path+'?ref=example&token=secret','https://shursh.vercel.app'),
                         (path,'https://shursh-preview-example.vercel.app'),(path,'http://shursh.fun'),
                         (path+'/?token=secret',CANONICAL),(path+'/unknown',CANONICAL),(path.upper(),CANONICAL)]:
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


@pytest.mark.parametrize('path',['/','/guide/wishlist','/guide/secret-santa'])
@pytest.mark.parametrize('query',['utm_source=sample','utm_source=sample&utm_campaign=holidays'])
def test_public_marketing_query_canonical(client,path,query):
    result=client.get(path+'?'+query,base_url=CANONICAL)
    assert result.status_code==200
    assert result.headers['X-Robots-Tag']=='index, follow'
    assert result.headers['Cache-Control']=='no-store'
    assert '<link rel="canonical" href="'+CANONICAL+path+'">' in result.get_data(as_text=True)


@pytest.mark.parametrize('path',['/guide/wishlist','/guide/secret-santa'])
@pytest.mark.parametrize('variant,host',[(False,'https://shursh.vercel.app'),(True,CANONICAL)])
def test_public_guide_redirect(client,path,variant,host):
    result=client.get(path+('/' if variant else '')+'?utm_source=sample',base_url=host)
    assert result.status_code==308
    assert result.location==CANONICAL+path+'?utm_source=sample'
    assert result.headers['Cache-Control']=='no-store'
    assert 'Set-Cookie' not in result.headers
    target=client.get(result.location)
    assert target.status_code==200
    assert target.headers['X-Robots-Tag']=='index, follow'


@pytest.mark.parametrize('path',['/','/guide/wishlist/','/w/example','/join/example','/r/example','/profile'])
def test_private_or_recovery_query_not_redirected(client,path):
    result=client.get(path+'?utm_source=x&access_token=secret',base_url=CANONICAL)
    assert result.status_code not in (301,302,303,307,308)
    assert result.headers['X-Robots-Tag']=='noindex, nofollow'
    assert '<link rel="canonical"' not in result.get_data(as_text=True)


def test_alias_root_fragment_compatible(client):
    for query in ('','?ref=sample','?type=recovery'):
        response=client.get('/'+query,base_url='https://shursh.vercel.app')
        assert response.status_code==200
        assert response.headers['X-Robots-Tag']=='noindex, nofollow'
        assert 'Location' not in response.headers


def test_query_and_redirect_excluded_for_session(client):
    client.set_cookie('shursh_sid','x'*43,domain='shursh.fun')
    for path in ('/?utm_source=sample','/guide/wishlist/?utm_source=sample'):
        response=client.get(path,base_url=CANONICAL)
        assert response.status_code not in (301,302,303,307,308)
        assert response.headers['X-Robots-Tag']=='noindex, nofollow'
    client.delete_cookie('shursh_sid',domain='shursh.fun')
    assert client.get('/guide/wishlist/?utm_source=sample',base_url=CANONICAL,
                      headers={'Authorization':'test'}).status_code==404


def test_public_support_and_product_information(client):
    html=client.get('/',base_url=CANONICAL).get_data(as_text=True)
    for wording in ('Что такое Шурш?', 'Нужен ли аккаунт?', 'Как связаться с разработчиком?',
                    'Вишлист с доступом по ссылке можно посмотреть без регистрации',
                    'Можно оставить почту для ответа или отправить обращение без неё.'):
        assert wording in html
    assert '<button type="button" class="btn btn-soft" data-action="contact-developer">Написать разработчику</button>' in html


def test_public_reservation_cancellation_matches_authenticated_flow(client):
    for path in ('/','/guide/wishlist'):
        html=client.get(path,base_url=CANONICAL).get_data(as_text=True)
        assert 'отдельную ссылку для отмены' not in html
        assert 'вишлист из своего аккаунта и нажми «Отменить бронь»' in html
