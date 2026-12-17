"""Theme access is server-owned; selection is independent of permission."""
import hmac
import re
from uuid import UUID
from server import ApiError
from cloud import audit

COLUMNS = """COALESCE(t.available_themes,ARRAY[]::text[]) AS available_themes,
 COALESCE(t.selected_theme,'base') AS selected_theme,COALESCE(t.revision,0) AS theme_revision"""
JOIN = " LEFT JOIN user_theme_preferences t ON t.user_id=p.id "

STANDARD_THEMES=('base','dark')

# Only tint the first paint. Never use a cookie for theme grants or identity.
# A late response from an old session cannot tint another account's shell.
def shell_hint(sid,dark):
    label=b'shursh-shell-dark' if dark else b'shursh-shell-light'
    return hmac.digest(sid.encode(),label,'sha256').hex()[:32]


def from_join(row):
    return {'available':[*STANDARD_THEMES,*row.pop('available_themes')],
            'active':row.pop('selected_theme'),'revision':row.pop('theme_revision')}

SEASONAL_THEMES=('winter','wonderland')
THEME_BITS={'winter':1,'wonderland':2}

def header(state):
    mask=sum(bit for theme,bit in THEME_BITS.items() if theme in state['available'])
    return f"{state['revision']}:{state['active']}:{mask}"

def read(con,uid):
    row=con.execute('SELECT p.name,'+COLUMNS+' FROM profiles p '+JOIN+' WHERE p.id=?',(uid,)).fetchone()
    if not row:
        raise ApiError(404,'Пользователь не найден')
    row=dict(row)
    return row['name'],from_join(row)

def lock(con,uid):
    # The durable row is retained even after revocation, keeping revisions monotonic.
    con.execute('INSERT INTO user_theme_preferences(user_id) VALUES(?) ON CONFLICT(user_id) DO NOTHING',(uid,))
    row=dict(con.execute("""SELECT available_themes,selected_theme,revision AS theme_revision
        FROM user_theme_preferences WHERE user_id=? FOR UPDATE""",(uid,)).fetchone())
    return from_join(row)

def revision(data,state):
    value=data.get('revision')
    if type(value) is not int or value<0:
        raise ApiError(400,'Неверная версия настройки')
    if value!=state['revision']:
        raise ApiError(409,'Настройка изменилась. Открой её снова')

def write(con,uid,state,available,active):
    if state['available']==available and state['active']==active:
        return state
    row=dict(con.execute("""UPDATE user_theme_preferences SET available_themes=?,selected_theme=?,
        revision=revision+1 WHERE user_id=? RETURNING available_themes,selected_theme,revision AS theme_revision""",
        (available[len(STANDARD_THEMES):],active,uid)).fetchone())
    return from_join(row)

def handle(handler,method,path,con):
    if path=='/api/profile/theme' and method=='PATCH':
        actor=handler.auth(con)
        data=handler.body()
        if set(data)!={'theme','revision'} or data['theme'] not in (*STANDARD_THEMES,*SEASONAL_THEMES):
            raise ApiError(400,'Неизвестная тема')
        state=lock(con,actor['id'])
        if data['theme'] not in state['available']:
            raise ApiError(403,'Эта тема недоступна')
        revision(data,state)
        state=write(con,actor['id'],state,state['available'],data['theme'])
        actor['theme']=state
        return 200,{'theme':state},None
    match=re.fullmatch(r'/api/admin/users/([0-9a-fA-F-]{36})/themes',path)
    if not match or method not in ('GET','PATCH'):
        return None
    actor=handler.is_site_admin(con)
    try:
        uid=UUID(match.group(1))
    except ValueError:
        raise ApiError(404,'Пользователь не найден') from None
    name,state=read(con,uid)
    if method=='PATCH':
        data=handler.body()
        # Legacy single-theme updates and an atomic two-checkbox update use
        # the same revision and row lock. No partial grant on a stale form.
        if set(data)=={'theme','enabled','revision'} and data['theme'] in SEASONAL_THEMES and type(data['enabled']) is bool:
            changes={data['theme']:data['enabled']}
        elif set(data)=={'themes','revision'} and isinstance(data['themes'],dict) and set(data['themes'])==set(SEASONAL_THEMES) and all(type(value) is bool for value in data['themes'].values()):
            changes=data['themes']
        else:
            raise ApiError(400,'Неверная настройка доступа')
        state=lock(con,uid)
        revision(data,state)
        before={theme:theme in state['available'] for theme in SEASONAL_THEMES}
        after={**before,**changes}
        available=[*STANDARD_THEMES,*(theme for theme in SEASONAL_THEMES if after[theme])]
        active=state['active'] if state['active'] in available else 'base'
        # Preserve the historical first winter grant activation. Wonderland
        # and new winter grants must never replace an explicit dark selection.
        if state['active']=='base' and state['available']==list(STANDARD_THEMES) and after['winter']:
            active='winter'
        state=write(con,uid,state,available,active)
        for theme in SEASONAL_THEMES:
            if before[theme]!=after[theme]:
                event='admin.theme_access_changed' if theme=='winter' else 'admin.wonderland_access_changed'
                audit.record(con,actor,event,target=uid,before=before[theme],after=after[theme],required=True)
        if actor['id']==uid:
            actor['theme']=state
    return 200,{'name':name,'theme':state},None
