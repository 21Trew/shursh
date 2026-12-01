"""Opt-in administrator-managed public support configuration; no bank requests."""
import base64
import os
from urllib.parse import urlsplit
from server import ApiError
from cloud import support, audit


def managed():
    return os.environ.get('SHURSH_SUPPORT_MANAGED')=='1'


def require_managed():
    if not managed():
        raise ApiError(404,'Управление поддержкой недоступно')


def legacy_state():
    url=support.configured_url() or ''
    return {'enabled':bool(url),'provider':('Сбер' if 'sberbank.ru' in url else 'ВТБ') if url else '',
            'url':url,'revision':0}


def read(con):
    row=con.execute('SELECT enabled,provider,url,revision FROM site_support_settings WHERE singleton=true').fetchone()
    return dict(row) if row else legacy_state()


def public_state(state):
    url=state['url']
    if not state['enabled'] or not support.valid_public_url(url):
        return {'enabled':False}
    return {'enabled':True,'url':url,'qr':'/api/support/qr/'+support.qr_key(url),
            'modules':support.module_count(url)}


def parse_update(data):
    if set(data)!={'enabled','provider','url','revision','current_password','confirmed_public'}:
        raise ApiError(400,'Неверный формат настройки')
    enabled,provider,url,revision,password=data['enabled'],data['provider'],data['url'],data['revision'],data['current_password']
    if type(enabled) is not bool or not isinstance(provider,str) or len(provider.strip())>60 or any(ord(c)<32 for c in provider):
        raise ApiError(400,'Укажи название сервиса')
    provider=provider.strip()
    if not isinstance(url,str) or (url and not support.valid_public_url(url)) or (enabled and (not provider or not url)):
        raise ApiError(400,'Укажи корректную публичную HTTPS-ссылку до 200 символов')
    if type(revision) is not int or not 0<=revision<9007199254740991:
        raise ApiError(400,'Неверная версия настройки')
    if data['confirmed_public'] is not True:
        raise ApiError(400,'Подтверди публичность ссылки')
    if not isinstance(password,str) or not 8<=len(password)<=200:
        raise ApiError(400,'Укажи текущий пароль')
    return {'enabled':enabled,'provider':provider,'url':url,'revision':revision},password


def save(con,actor,next_state):
    old=read(con)
    if old['revision']!=next_state['revision']:
        raise ApiError(409,'Настройка изменилась. Открой её снова')
    # The existing business write transaction serializes concurrent writers.
    # Always materialize the initial row so future changes are independent of env.
    row=con.execute("""INSERT INTO site_support_settings(singleton,enabled,provider,url,revision)
        VALUES(true,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET
        enabled=EXCLUDED.enabled,provider=EXCLUDED.provider,url=EXCLUDED.url,revision=EXCLUDED.revision
        RETURNING enabled,provider,url,revision""",
        (next_state['enabled'],next_state['provider'],next_state['url'],old['revision']+1)).fetchone()
    state=dict(row)
    audit.record(con,actor,'admin.support_settings_changed',object_id=state['revision'],
                 before=old['enabled'],after=state['enabled'],required=True)
    return state


def handle(handler,method,path,con):
    if path not in ('/api/admin/support','/api/admin/support/preview'):
        return None
    require_managed()
    handler.is_site_admin(con)
    if path=='/api/admin/support' and method=='GET':
        return 200,{'settings':read(con)},None
    if path=='/api/admin/support/preview' and method=='POST':
        data=handler.body()
        if set(data)!={'url'} or not support.valid_public_url(data['url']):
            raise ApiError(400,'Укажи корректную публичную HTTPS-ссылку до 200 символов')
        url=data['url']
        return 200,{'host':urlsplit(url).hostname,'modules':support.module_count(url),
                    'image':'data:image/png;base64,'+base64.b64encode(support.qr_png(url)).decode('ascii')},None
    raise ApiError(405,'Метод недоступен')
