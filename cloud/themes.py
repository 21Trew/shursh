"""Theme access is server-owned; selection is independent of permission."""
import re
from uuid import UUID
from server import ApiError
from cloud import audit

COLUMNS = """COALESCE(t.available_themes,ARRAY[]::text[]) AS available_themes,
 COALESCE(t.selected_theme,'base') AS selected_theme,COALESCE(t.revision,0) AS theme_revision"""
JOIN = " LEFT JOIN user_theme_preferences t ON t.user_id=p.id "

def from_join(row):
    return {'available':['base',*row.pop('available_themes')],
            'active':row.pop('selected_theme'),'revision':row.pop('theme_revision')}

def header(state):
    return f"{state['revision']}:{state['active']}:{int('winter' in state['available'])}"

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
        (available[1:],active,uid)).fetchone())
    return from_join(row)

def handle(handler,method,path,con):
    if path=='/api/profile/theme' and method=='PATCH':
        actor=handler.auth(con)
        data=handler.body()
        if set(data)!={'theme','revision'} or data['theme'] not in ('base','winter'):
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
        if set(data)!={'theme','enabled','revision'} or data['theme']!='winter' or type(data['enabled']) is not bool:
            raise ApiError(400,'Неверная настройка доступа')
        state=lock(con,uid)
        revision(data,state)
        before='winter' in state['available']
        enabled=data['enabled']
        if before!=enabled:
            state=write(con,uid,state,['base','winter'] if enabled else ['base'],'winter' if enabled else 'base')
            audit.record(con,actor,'admin.theme_access_changed',target=uid,before=before,after=enabled,required=True)
        if actor['id']==uid:
            actor['theme']=state
    return 200,{'name':name,'theme':state},None
