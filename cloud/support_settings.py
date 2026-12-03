"""Opt-in administrator-managed public support configuration; no bank requests."""
import base64
import json
import hashlib
import os
from urllib.parse import urlsplit
from server import ApiError
from cloud import support, audit, support_qr_upload


COPY_DEFAULTS = {
    "title": "сделать доброе дело",
    "qr_label": "Отсканируй QR-код",
    "qr_hint": "или нажми кнопку",
    "heading": "Любая комфортная сумма",
    "description": "Твоя поддержка помогает Шуршу развиваться и оставаться бесплатным и без рекламы",
    "sum_note": "Укажи сумму при переводе",
    "footer": "Поддержка добровольная. Спасибо, что ты с нами!",
    "button": "Поддержать"
}
COPY_LIMITS = {
    "title": 56,
    "qr_label": 48,
    "qr_hint": 48,
    "heading": 56,
    "description": 180,
    "sum_note": 72,
    "footer": 120,
    "button": 32
}


def normalize_copy(value, strict=False):
    if not isinstance(value, dict) or set(value) - set(COPY_DEFAULTS) or (strict and set(value) != set(COPY_DEFAULTS)):
        raise ApiError(400,'Неверный формат текста поддержки')
    result = {}
    for key, default in COPY_DEFAULTS.items():
        text = value.get(key, default)
        if not isinstance(text, str) or len(text) > COPY_LIMITS[key]:
            raise ApiError(400,'Недопустимый текст или превышена длина')
        if any((ord(c)<32 and not (c=='\n' and key in ('description','footer'))) or ord(c)==127 or 0xD800<=ord(c)<=0xDFFF for c in text):
            raise ApiError(400,'Недопустимый символ в тексте')
        text = text.strip()
        if key in ('title','button') and not text:
            raise ApiError(400,'Заголовок и текст кнопки обязательны')
        result[key] = text
    return result


def managed():
    return os.environ.get('SHURSH_SUPPORT_MANAGED')=='1'


def require_managed():
    if not managed():
        raise ApiError(404,'Управление поддержкой недоступно')


def legacy_state():
    url=support.configured_url() or ''
    return {'enabled':bool(url),'provider':('Сбер' if 'sberbank.ru' in url else 'ВТБ') if url else '',
            'url':url,'revision':0,'qr_url':'','qr_image_key':None,'copy':dict(COPY_DEFAULTS)}


def read(con,include_image=False,image_key=None):
    columns=''
    params=()
    if include_image:
        condition='qr_image_url=qr_url'
        if image_key is not None:
            condition+=' AND qr_image_key=?'
            params=(image_key,)
        columns=',CASE WHEN '+condition+' THEN qr_image ELSE NULL END AS qr_image'
    row=con.execute('SELECT enabled,provider,url,revision,qr_url,modal_copy,CASE WHEN qr_image_url=qr_url THEN qr_image_key ELSE NULL END AS qr_image_key'+columns+' FROM site_support_settings WHERE singleton=true',params).fetchone()
    if not row:
        return legacy_state()
    state=dict(row)
    state['copy']=normalize_copy(state.pop('modal_copy'))
    return state


def admin_state(state):
    result=dict(state)
    raw=result.pop('qr_image',None)
    result['qr_uploaded']=bool(result.pop('qr_image_key',None))
    result['qr_image']='data:image/png;base64,'+base64.b64encode(raw).decode('ascii') if raw else None
    return result


def public_state(state):
    url=state['url']
    qr_url=state.get('qr_url') or url
    if not state['enabled'] or not support.valid_public_url(url) or not support.valid_public_url(qr_url):
        return {'enabled':False}
    key=state.get('qr_image_key')
    result={'enabled':True,'url':url,'qr_url':qr_url,'qr':'/api/support/qr/'+(key or support.qr_key(qr_url)),
            'modules':support.module_count(qr_url),'copy':normalize_copy(state.get('copy',{}))}
    if key:
        result.update(qr_uploaded=True,qr_size=support_qr_upload.SIZE)
    return result


def parse_update(data):
    required={'enabled','provider','url','revision','current_password','confirmed_public'}
    if set(data) not in (required,required|{'qr_url','copy'},required|{'qr_url','copy','qr_image'}):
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
    state={'enabled':enabled,'provider':provider,'url':url,'revision':revision}
    if 'qr_url' in data:
        qr_url=data['qr_url']
        if not isinstance(qr_url,str) or (qr_url and not support.valid_public_url(qr_url)):
            raise ApiError(400,'Укажи корректную HTTPS-ссылку для QR')
        state['qr_url']=qr_url
        state['copy']=normalize_copy(data['copy'],strict=True)
    if 'qr_image' in data:
        if data['qr_image'] is None:
            state['qr_image']=None
        else:
            decoded_url,png=support_qr_upload.normalize(data['qr_image'])
            if decoded_url!=state['qr_url']:
                raise ApiError(400,'Ссылка QR не совпадает с содержимым изображения')
            state['qr_image']=png
    return state,password


def save(con,actor,next_state):
    old=read(con,include_image=True)
    if old['revision']!=next_state['revision']:
        raise ApiError(409,'Настройка изменилась. Открой её снова')
    # The existing business write transaction serializes concurrent writers.
    # Always materialize the initial row so future changes are independent of env.
    qr_url=next_state.get('qr_url',old['qr_url'])
    copy=next_state.get('copy',old['copy'])
    image=next_state.get('qr_image',old.get('qr_image'))
    if image and 'qr_image' not in next_state and qr_url!=old['qr_url']:
        raise ApiError(400,'Сначала замени изображение QR или переключись на генерацию по ссылке')
    key=hashlib.sha256(b'shursh-uploaded-qr:'+bytes(image)).hexdigest()[:20] if image else None
    row=con.execute("""INSERT INTO site_support_settings(singleton,enabled,provider,url,revision,qr_url,modal_copy,qr_image,qr_image_url,qr_image_key)
        VALUES(true,?,?,?,?,?,CAST(? AS jsonb),?,?,?) ON CONFLICT(singleton) DO UPDATE SET
        enabled=EXCLUDED.enabled,provider=EXCLUDED.provider,url=EXCLUDED.url,revision=EXCLUDED.revision,
        qr_url=EXCLUDED.qr_url,modal_copy=EXCLUDED.modal_copy,qr_image=EXCLUDED.qr_image,
        qr_image_url=EXCLUDED.qr_image_url,qr_image_key=EXCLUDED.qr_image_key
        RETURNING enabled,provider,url,revision,qr_url,modal_copy,qr_image,qr_image_key""",
        (next_state['enabled'],next_state['provider'],next_state['url'],old['revision']+1,qr_url,json.dumps(copy,ensure_ascii=False),image,qr_url if image else None,key)).fetchone()
    state=dict(row)
    state['copy']=normalize_copy(state.pop('modal_copy'))
    audit.record(con,actor,'admin.support_settings_changed',object_id=state['revision'],
                 before=old['enabled'],after=state['enabled'],required=True)
    return state


def handle(handler,method,path,con):
    if path not in ('/api/admin/support','/api/admin/support/preview'):
        return None
    require_managed()
    handler.is_site_admin(con)
    if path=='/api/admin/support' and method=='GET':
        return 200,{'settings':admin_state(read(con,include_image=True))},None
    if path=='/api/admin/support/preview' and method=='POST':
        data=handler.body()
        if set(data)=={'image'}:
            url,png=support_qr_upload.normalize(data['image'])
            return 200,{'host':urlsplit(url).hostname,'qr_url':url,'qr_uploaded':True,'qr_size':support_qr_upload.SIZE,
                        'image':'data:image/png;base64,'+base64.b64encode(png).decode('ascii')},None
        if set(data)!={'url'} or not support.valid_public_url(data['url']):
            raise ApiError(400,'Укажи корректную публичную HTTPS-ссылку до 200 символов')
        url=data['url']
        return 200,{'host':urlsplit(url).hostname,'modules':support.module_count(url),
                    'image':'data:image/png;base64,'+base64.b64encode(support.qr_png(url)).decode('ascii')},None
    raise ApiError(405,'Метод недоступен')
