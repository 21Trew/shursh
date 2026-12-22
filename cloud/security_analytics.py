"""Small, explicitly sampled application-side security observations.

Never persist request identity, raw paths, query strings, headers or bodies.
Only use an already-retained, idle connection after the request transaction.
"""
import os
import threading
import time
from flask import g
import psycopg
from cloud.environment import STAGING_REF, assert_staging_target

HOURS = 7 * 24
ROUTES = ('auth', 'admin', 'invitation', 'images', 'api')
KINDS = ('ordinary', 'rate_block', 'auth_denied', 'denied', 'not_found')
_last = {'ordinary': float('-inf'), 'signal': float('-inf')}
_gate = threading.Lock()


def route_class(path):
    if path == '/api/admin/security':
        return None
    if path in ('/api/login', '/api/register', '/api/logout') or path.startswith('/api/auth/'):
        return 'auth'
    if path.startswith('/api/admin/'):
        return 'admin'
    if path.startswith(('/api/invites/', '/api/personal-invites/', '/api/friend-invites/')):
        return 'invitation'
    if path.startswith('/uploads/'):
        return 'images'
    if path.startswith('/api/'):
        return 'api'
    return None


def observation(route, status):
    if status == 429:
        return 'rate_block'
    if status in (401, 403):
        return 'auth_denied' if route == 'auth' else 'denied'
    if status == 404:
        return 'not_found'
    if 200 <= status < 400:
        return 'ordinary'
    return None


def _sample(kind):
    group = 'ordinary' if kind == 'ordinary' else 'signal'
    interval = 60 if group == 'ordinary' else 10
    now = time.monotonic()
    with _gate:
        if now - _last[group] < interval:
            return False
        _last[group] = now
        return True


def observe(request, result, logger):
    route = route_class(request.path)
    if route is None:
        return
    kind = observation(route, getattr(g, 'security_original_status', result.status_code))
    if kind is None:
        return
    connection = getattr(g, 'shursh_db_connection', None)
    try:
        if (connection is None or connection.closed or
                connection.info.transaction_status != psycopg.pq.TransactionStatus.IDLE):
            return
        if not _sample(kind):
            return
        assert_staging_target()
        # A separate, short, best-effort transaction on the already-held socket.
        # No global application advisory lock, no nested lease, no retries.
        with connection.transaction():
            connection.execute("SET LOCAL ROLE shursh_backend; SET LOCAL statement_timeout='100ms'; SET LOCAL lock_timeout='50ms'")
            if os.environ.get('SHURSH_ENV') == 'staging':
                marker=connection.execute("SELECT project_ref FROM shursh_env.environment_identity WHERE singleton=true AND environment='staging'").fetchone()
                if not marker or marker['project_ref'] != STAGING_REF:
                    return
            if not connection.execute("SELECT to_regclass('public.security_observations') IS NOT NULL AS ready").fetchone()['ready']:
                return
            # Server time and fixed-size hourly ring; no attacker-controlled
            # dimensions. Expired aggregates also removed on each sampled write.
            connection.execute("""DELETE FROM public.security_observations
                WHERE hour < floor(extract(epoch from now()) / 3600)::bigint - 167""")
            connection.execute("""INSERT INTO public.security_observations(slot,hour,route_class,kind,hits)
                SELECT mod(hour,168),hour,%s,%s,1 FROM
                    (SELECT floor(extract(epoch from now()) / 3600)::bigint AS hour) current_hour
                ON CONFLICT(slot,route_class,kind) DO UPDATE SET
                    hits=CASE WHEN security_observations.hour=excluded.hour
                        THEN least(security_observations.hits+1,1000000000) ELSE 1 END,
                    hour=excluded.hour
                WHERE security_observations.hour<=excluded.hour""", (route, kind))
    except Exception:
        # Not a security verdict and never change the real response.
        # No exception message: it may contain database connection details.
        logger.warning('Security observation unavailable')


def handle(handler, method, path, con):
    if method != 'GET' or path != '/api/admin/security':
        return None
    handler.is_site_admin(con)
    ready = con.execute("SELECT to_regclass('public.security_observations') IS NOT NULL AS ready").fetchone()['ready']
    if not ready:
        return 200, {'available': False}, None
    rows = con.execute("""SELECT hour,route_class,kind,hits FROM public.security_observations
        WHERE hour BETWEEN floor(extract(epoch from now())/3600)::bigint-167
                    AND floor(extract(epoch from now())/3600)::bigint
        ORDER BY hour DESC,route_class,kind""").fetchall()
    counts = dict.fromkeys(KINDS, 0)
    for row in rows:
        counts[row['kind']] += row['hits']
    return 200, {'available': True, 'counts': counts,
                 'latest_hour': rows[0]['hour'] if rows else None,
                 'items': [dict(row) for row in rows if row['kind'] != 'ordinary'][:100]}, None
