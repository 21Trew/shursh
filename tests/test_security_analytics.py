from contextlib import contextmanager
import pytest
import psycopg
from flask import g, request, Response
from app import app
from cloud import security_analytics as telemetry
from server import ApiError

@pytest.fixture(autouse=True)
def reset_sampler(monkeypatch):
    monkeypatch.setattr(telemetry,'_last',dict(ordinary=float('-inf'),signal=float('-inf')))


class Conn:
    closed=False
    class Info:
        transaction_status=psycopg.pq.TransactionStatus.IDLE
    info=Info()
    def __init__(self,ready=True,fail=False,rows=()):
        self.info=self.Info()
        self.ready=ready
        self.fail=fail
        self.rows=rows
        self.calls=[]
    @contextmanager
    def transaction(self):
        yield
    def execute(self,sql,params=()):
        self.calls.append((sql,params))
        if self.fail: raise RuntimeError('sensitive-db-failure')
        return self
    def fetchone(self):
        return {'ready':self.ready}
    def fetchall(self):
        return self.rows


@pytest.mark.parametrize('path,klass', [
 ('/api/auth/recover?email=private@example.test','auth'),
 ('/api/invites/SECRET-CAPABILITY/join','invitation'),
 ('/api/admin/users/ID123','admin'),('/uploads/private.jpg','images'),
 ('/api/public/SECRET/reserve/123','api'),('/api/admin/security',None),
 ('/.env',None),('/guide/wishlist',None),('/',None)])
def test_route_allowlist(path,klass):
    with app.test_request_context(path):
        assert telemetry.route_class(request.path)==klass


def test_only_idle_retained_connections_and_coarse_dimensions(monkeypatch):
    now=[0.0]
    monkeypatch.setattr(telemetry.time,'monotonic',lambda:now[0])
    c=Conn()
    with app.test_request_context('/api/invites/SECRET/join?token=TOKEN',headers={'Cookie':'secret=COOKIE'}):
        telemetry.observe(request,Response(status=200),app.logger)
        assert not c.calls
        g.shursh_db_connection=c
        telemetry.observe(request,Response(status=200),app.logger)
        assert c.calls[-1][1]==('invitation','ordinary')
        assert 'SECRET' not in str(c.calls) and 'TOKEN' not in str(c.calls) and 'COOKIE' not in str(c.calls)
        n=len(c.calls)
        telemetry.observe(request,Response(status=200),app.logger)
        assert len(c.calls)==n
        telemetry.observe(request,Response(status=429),app.logger)
        assert c.calls[-1][1]==('invitation','rate_block')
        n=len(c.calls)
        now[0]=9.99
        telemetry.observe(request,Response(status=403),app.logger)
        assert len(c.calls)==n
        now[0]=10
        telemetry.observe(request,Response(status=403),app.logger)
        assert c.calls[-1][1]==('invitation','denied')
        n=len(c.calls)
        c.info.transaction_status=psycopg.pq.TransactionStatus.INTRANS
        now[0]=100
        telemetry.observe(request,Response(status=404),app.logger)
        assert len(c.calls)==n
        c.info=Conn.Info()


def test_native_redirect_and_failure_dont_change_response(caplog):
    c=Conn(fail=True)
    with app.test_request_context('/api/login'):
        g.shursh_db_connection=c
        g.security_original_status=429
        result=Response(status=303)
        telemetry.observe(request,result,app.logger)
        assert result.status_code==303
        assert 'Security observation unavailable' in caplog.text
        assert 'sensitive-db-failure' not in caplog.text


class Handler:
    def __init__(self,admin=False):
        self.admin=admin
    def is_site_admin(self,con):
        if not self.admin: raise ApiError(403,'Denied')


def test_admin_guard_and_partial_availability():
    c=Conn()
    with pytest.raises(ApiError) as err:
        telemetry.handle(Handler(), 'GET','/api/admin/security',c)
    assert err.value.status==403 and c.calls==[]
    c=Conn(ready=False)
    assert telemetry.handle(Handler(True),'GET','/api/admin/security',c)[1]=={'available':False}
    c=Conn(rows=[dict(hour=100,route_class='auth',kind='rate_block',hits=3),
                 dict(hour=100,route_class='api',kind='ordinary',hits=1)])
    result=telemetry.handle(Handler(True),'GET','/api/admin/security',c)[1]
    assert result['counts']['rate_block']==3 and result['counts']['ordinary']==1
    assert len(result['items'])==1 and result['items'][0]['kind']=='rate_block'
    assert telemetry.handle(Handler(True),'POST','/api/admin/security',c) is None


def test_admin_shell_is_noindex_and_not_in_sitemap():
    c=app.test_client()
    result=c.get('/admin/security',base_url='https://shursh.fun')
    assert result.status_code==200
    assert result.headers['X-Robots-Tag']=='noindex, nofollow'
    assert result.headers['Cache-Control']=='no-store'
    assert b'/admin/security' not in c.get('/sitemap.xml',base_url='https://shursh.fun').data
    assert c.get('/.env',base_url='https://shursh.fun').status_code==404
