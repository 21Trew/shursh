"""Server-only Santa progress. Integration uses existing authorized routes.
All writes execute within the caller's existing business transaction.
"""
import re
import sqlite3

MAX_REVISION = 9007199254740991
ROUTE = re.compile(r'(/api/(santas|member|participant)/([A-Za-z0-9_-]+))(?:/(roster|progress|reveal))?\Z')
FIELDS = {'sent': 'sent', 'received': 'received'}

class ProgressError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def schema_ready(con):
    if isinstance(con, sqlite3.Connection):
        return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='santa_gift_progress'").fetchone() is not None
    return bool(con.execute("SELECT to_regclass('public.santa_gift_progress') IS NOT NULL AS ready").fetchone()['ready'])


def actor(con, handler, kind, value, token_hash):
    # Called ONLY after the original route successfully checked access.
    if kind == 'participant':
        row = con.execute('SELECT id,event_id,user_id FROM participants WHERE access_hash=?', (token_hash(value),)).fetchone()
        if row is None:
            raise ProgressError(404, 'Игра не найдена')
        if row['user_id'] is not None:
            viewer=handler.user(con)
            if not viewer or viewer['id']!=row['user_id']:
                raise ProgressError(404, 'Игра не найдена')
        return row['event_id'], row['id']
    eid = int(value)
    user = handler.auth(con)
    row = con.execute('SELECT id FROM participants WHERE event_id=? AND user_id=?', (eid,user['id'])).fetchone()
    if kind=='member' and row is None:
        raise ProgressError(404, 'Игра не найдена')
    return eid, row['id'] if row else None


def snapshot(con, eid, pid, ready):
    # Counts computed in one statement; no receiver/giver IDs leave this query.
    flags = 'COALESCE(g.sent,FALSE) AS sent,COALESCE(g.received,FALSE) AS received,COALESCE(g.revision,0) AS revision' if ready else 'FALSE AS sent,FALSE AS received,0 AS revision'
    join = 'LEFT JOIN santa_gift_progress g ON g.participant_id=p.id' if ready else ''
    sql = f'''WITH facts AS (
        SELECT p.id,p.user_id,
        -- API key wishes is retained for compatibility; count only participant preferences.
        CASE WHEN TRIM(COALESCE(p.wanted,''))<>'' OR TRIM(COALESCE(p.unwanted,''))<>'' THEN 1 ELSE 0 END AS wished,
        EXISTS(SELECT 1 FROM assignments a JOIN participants r ON r.id=a.receiver_id AND r.event_id=p.event_id
            WHERE a.event_id=p.event_id AND a.giver_id=p.id AND a.revealed_at IS NOT NULL) AS revealed,
        EXISTS(SELECT 1 FROM assignments a JOIN participants s ON s.id=a.giver_id AND s.event_id=p.event_id
            WHERE a.event_id=p.event_id AND a.receiver_id=p.id) AS assigned_in,
        {flags}
        FROM participants p {join} WHERE p.event_id=?
    ), counts AS (
        SELECT COUNT(*) AS total,COUNT(user_id) AS registered,
        COALESCE(SUM(wished),0) AS wishes,
        COALESCE(SUM(CASE WHEN revealed THEN 1 ELSE 0 END),0) AS revealed,
        COALESCE(SUM(CASE WHEN revealed AND sent THEN 1 ELSE 0 END),0) AS sent,
        COALESCE(SUM(CASE WHEN assigned_in AND received THEN 1 ELSE 0 END),0) AS received,
        COALESCE(SUM(CASE WHEN revision>0 THEN 1 ELSE 0 END),0) AS tracked
        FROM facts
    ) SELECT e.status,c.*,m.id AS mine,m.sent AS my_sent,m.received AS my_received,
        m.revision AS my_revision,m.revealed AS my_revealed,m.assigned_in AS my_assigned_in
        FROM santa_events e CROSS JOIN counts c LEFT JOIN facts m ON m.id=? WHERE e.id=?'''
    r = con.execute(sql, (eid,pid,eid)).fetchone()
    if r is None:
        raise ProgressError(404, 'Игра не найдена')
    total = int(r['total'])
    # A legacy guest slot is not reliable proof of a person having joined.
    # Historical completed games without recorded actions are not backfilled.
    known_delivery = ready and (r['status'] != 'finished' or r['tracked'] > 0)
    progress = {'total':total,'joined':total if r['registered']==total else None,
                'wishes':int(r['wishes']),'revealed':int(r['revealed']),
                'sent':int(r['sent']) if known_delivery else None,
                'received':int(r['received']) if known_delivery else None}
    own = None
    if ready and r['mine'] is not None:
        own = {'sent':bool(r['my_sent']),'received':bool(r['my_received']),'revision':int(r['my_revision']),
               'can_send':r['status']=='drawn' and bool(r['my_revealed']),
               'can_receive':r['status']=='drawn' and bool(r['my_assigned_in'])}
    return {'progress':progress,'my_progress':own}


def own_state(con,eid,pid):
    row=con.execute("""SELECT e.status,COALESCE(g.sent,FALSE) AS sent,
        COALESCE(g.received,FALSE) AS received,COALESCE(g.revision,0) AS revision,
        EXISTS(SELECT 1 FROM assignments a JOIN participants r ON r.id=a.receiver_id AND r.event_id=p.event_id
            WHERE a.event_id=p.event_id AND a.giver_id=p.id AND a.revealed_at IS NOT NULL) AS revealed,
        EXISTS(SELECT 1 FROM assignments a JOIN participants s ON s.id=a.giver_id AND s.event_id=p.event_id
            WHERE a.event_id=p.event_id AND a.receiver_id=p.id) AS assigned_in
        FROM participants p JOIN santa_events e ON e.id=p.event_id
        LEFT JOIN santa_gift_progress g ON g.participant_id=p.id WHERE p.id=? AND p.event_id=?""",(pid,eid)).fetchone()
    if row is None:
        return None
    return {'sent':bool(row['sent']),'received':bool(row['received']),'revision':int(row['revision']),
            'can_send':row['status']=='drawn' and bool(row['revealed']),
            'can_receive':row['status']=='drawn' and bool(row['assigned_in'])}

def mutate(con, eid, pid, body, ready):
    if not ready:
        raise ProgressError(409,'Отметки подарков пока недоступны')
    if pid is None:
        raise ProgressError(404,'Место участника не найдено')
    if (type(body) is not dict or set(body) != {'field','value','revision'} or
        not isinstance(body['field'],str) or body['field'] not in FIELDS or type(body['value']) is not bool or
        type(body['revision']) is not int or not 0 <= body['revision'] <= MAX_REVISION):
        raise ProgressError(400,'Неверный формат отметки')
    field,value,revision = body['field'],body['value'],body['revision']
    current=own_state(con,eid,pid)
    if current is None:
        raise ProgressError(404,'Место участника не найдено')
    if not current['can_send' if field=='sent' else 'can_receive']:
        raise ProgressError(409,'Это действие сейчас недоступно')
    # Repeating the same desired state is harmless, including a lost response.
    # A stale conflicting write can never override a later action.
    if revision > current['revision'] or (revision != current['revision'] and current[field] != value):
        raise ProgressError(409,'Отметка уже изменилась. Дождись обновления и повтори')
    if current[field] == value:
        return snapshot(con,eid,pid,True)
    if current['revision'] >= MAX_REVISION:
        raise ProgressError(409,'Невозможно изменить отметку')
    con.execute('INSERT INTO santa_gift_progress(participant_id) VALUES(?) ON CONFLICT(participant_id) DO NOTHING',(pid,))
    # field is taken from fixed allowlist; never concatenate client SQL.
    col=FIELDS[field]
    result=con.execute(f'''UPDATE santa_gift_progress SET {col}=?,revision=revision+1
       WHERE participant_id=? AND revision=? AND EXISTS(SELECT 1 FROM participants p
       JOIN santa_events e ON e.id=p.event_id WHERE p.id=? AND e.id=? AND e.status='drawn')''',
       (value,pid,revision,pid,eid))
    if result.rowcount != 1:
        raise ProgressError(409,'Отметка уже изменилась. Дождись обновления и повтори')
    return snapshot(con,eid,pid,True)


def dispatch(handler, original, method, path, con, error_cls, token_hash):
    """Keep original CloudRequest authorization, legacy capability guards, and route semantics.
    No independent unprotected route, no client-provided player or pair ID.
    """
    match=ROUTE.fullmatch(path)
    if not match:
        return original(method,path,con)
    base,kind,value,sub=match.groups()
    valid = (re.fullmatch(r'[A-Za-z0-9_-]{43}',value) if kind=='participant' else re.fullmatch(r'[0-9]{1,16}',value))
    if not valid:
        return original(method,path,con)
    try:
        if method=='PATCH' and sub=='progress':
            # Authorize using exactly the current roster route. It validates owner,
            # registered membership or a legacy token and bound-account ownership.
            authorized=original('GET',base+'/roster',con)
            if authorized[0]!=200:
                return authorized
            eid,pid=actor(con,handler,kind,value,token_hash)
            return 200,mutate(con,eid,pid,handler.body(),schema_ready(con)),None
        result=original(method,path,con)
        if result[0]==200 and ((method=='GET' and sub in (None,'roster')) or (method=='POST' and sub=='reveal')):
            eid,pid=actor(con,handler,kind,value,token_hash)
            return result[0],{**result[1],**snapshot(con,eid,pid,schema_ready(con))},result[2]
        return result
    except ProgressError as exc:
        raise error_cls(exc.status,str(exc)) from None
