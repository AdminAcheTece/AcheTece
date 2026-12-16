"""Run the actual candidate main.py with Flask test_client; no HTTP listener."""
import json, os, re, socket, sys
from pathlib import Path
import unittest

if __name__ != "__main__":
    raise unittest.SkipTest("Flask real-app integration is an explicit CLI script, not a discovery test")
from werkzeug.datastructures import MultiDict
from sqlalchemy import text
# Prevent Python network I/O, including external SDKs, HTTP, SMTP, OAuth.
def denied(*args,**kwargs): raise RuntimeError('Network I/O blocked in CP045 test process')
_resolve=socket.getaddrinfo
def local_resolve(host,*args,**kwargs):
    if host not in ('127.0.0.1','localhost'): return denied()
    return _resolve(host,*args,**kwargs)
socket.socket.connect=denied
socket.socket.connect_ex=denied
socket.create_connection=denied
socket.getaddrinfo=local_resolve
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main as m
app=m.app
app.config['TESTING']=True
# SQLAlchemy libpq uses the verified isolated database; no provider code is invoked.
for name in ('_mp_sdk','_mp_get_payment','_processar_pagamento','_send_email','send_email'):
    setattr(m,name,denied)
client=app.test_client(); base='https://localhost'; n=0

def check(ok,name):
    global n
    if not ok: raise AssertionError(name)
    n+=1;print(name+'_OK',flush=True)

def get(path): return client.get(path,base_url=base)
def post(path,data): return client.post(path,data=data,base_url=base)
def token():
    r=get('/admin/login');check(r.status_code==200,'LOGIN_PAGE')
    match=re.search(rb'name="csrf_token" value="([^"]+)"',r.data);assert match
    return match.group(1).decode()
def login():
    t=token();check(post('/admin/login',{'email':m.ADMIN_EMAIL,'senha':os.environ['CP045_TEST_PASSWORD']}).status_code==400,'LOGIN_CSRF_MISSING')
    check(post('/admin/login',{'email':m.ADMIN_EMAIL,'senha':os.environ['CP045_TEST_PASSWORD'],'csrf_token':t}).status_code==302,'LOGIN_VALID')
    with client.session_transaction() as s: assert s['admin_auth_version']=='v2'

def query(sql,values=None):
    with app.app_context(), m.db.engine.begin() as c:
        r=c.execute(text(sql),values or {});return r.fetchall() if r.returns_rows else None

if sys.argv[1]=='off':
    check('cp_admin_api' not in app.blueprints and 'cp045_pages' not in app.blueprints,'GATE_OFF_BLUEPRINTS')
    check(get('/admin/campanhas').status_code==404,'GATE_OFF_PAGE')
    check(get('/admin/campanhas/api/campaigns').status_code==404,'GATE_OFF_API')
    login();r=get('/admin/empresas');check(r.status_code==200 and 'Campanhas promocionais'.encode() not in r.data,'GATE_OFF_MENU')
    print('CP045_GATE_OFF_TESTS='+str(n));sys.exit(0)

P='/admin/campanhas'; A=P+'/api'
check(get(P).status_code==403,'ANONYMOUS_PAGE');check(get(A+'/campaigns').status_code==403,'ANONYMOUS_API');check(get(A+'/csv/1').status_code==403,'ANONYMOUS_CSV')
with client.session_transaction() as s:s['user_id']=123
check(get(A+'/campaigns').status_code==403,'MALHARIA_SESSION_DENIED')
login();r=get('/admin/empresas');check(r.status_code==200 and P.encode() in r.data,'ADMIN_MENU_REAL')
r=get(P);check(r.status_code==200 and b'cp045_campaigns.js' in r.data and b'no-store' in r.headers.get('Cache-Control','').encode(),'REAL_PAGE_PRIVATE')
check(get('/static/cp045_campaigns.js').status_code==200,'STATIC_JS')
check(get('/').status_code==200,'PUBLIC_SEARCH_REGRESSION')
t=get(A+'/csrf').get_json()['csrf_token']
def api(path,data,csrf=t):return post(A+path,{'csrf_token':csrf,'payload':json.dumps(data)})
def rows():return get(A+'/campaigns').get_json()['campaigns']
d=dict(id=None,name='CP045 Malharias Fundadoras',description='Teste isolado',limit=10,months=6,cents=3700,start='2020-01-15T09:00',end='')
check(rows()==[],'EMPTY_DATABASE')
check(api('/save',d,'wrong').status_code==400,'CSRF_INVALID')
check(post(A+'/save',MultiDict([('csrf_token',t),('csrf_token',t),('payload',json.dumps(d))])).status_code==400,'CSRF_DUPLICATE')
check(client.post(A+'/save',json=d,base_url=base).status_code==415,'JSON_DENIED')
check(api('/save',{**d,'actor':'forged'}).status_code==400,'ACTOR_INJECTION_DENIED')
check(api('/save',{**d,'limit':0}).status_code==400,'INVALID_TERMS_DENIED')
for field,invalid in (
    ('name', '   '), ('name', 'a'*161), ('description', 'a'*2001),
    ('limit', 10001), ('months', 0), ('months', 61), ('cents', 0),
    ('cents', 10_000_000), ('cents', 1.5), ('cents', True),
    ('end', d['start']), ('end', '2019-01-01T00:00'),
):
    check(api('/save', {**d, field:invalid}).status_code==400, 'INVALID_'+field.upper())
check(api('/save',dict(d,start='',end=d['start'])).status_code==400,'END_WITHOUT_START')
check(rows()==[],'REJECTED_REQUESTS_NO_WRITES')
r=api('/save',d);check(r.status_code==200,'SAVE_DRAFT');cid=r.get_json()['id'];c=rows()[0];check(c['id']==cid and c['status']=='rascunho' and not c['accepting'] and not c['linked'],'DRAFT_PERSISTED_BLOCKED')
check(query('SELECT count(*) FROM public.campanhas_vagas WHERE campanha_id=:i',{'i':int(cid)})[0][0]==10,'SLOTS_PERSISTED')
r=api('/save',{**d,'id':cid,'limit':8,'name':'CP045 Editada'});check(r.status_code==200,'EDIT_DRAFT');check(rows()[0]['limit']==8 and rows()[0]['name']=='CP045 Editada','EDIT_PERSISTED')
check(query('SELECT count(*) FROM public.campanhas_vagas WHERE campanha_id=:i',{'i':int(cid)})[0][0]==8,'SLOTS_RESIZED')
check([tuple(x) for x in query('SELECT admin_actor FROM public.campanhas_eventos ORDER BY id')]==[(m.ADMIN_EMAIL,),(m.ADMIN_EMAIL,)],'AUDIT_AUTHENTICATED_ACTOR')
check(api('/transition',{'id':cid,'action':'ativar','confirmed':True}).status_code==400,'ACTIVATION_DENIED')
check(api('/transition',{'id':cid,'action':'encerrar','confirmed':True}).status_code==409,'INVALID_TRANSITION_DENIED')
check(api('/save',{**d,'id':'9999999'}).status_code==404,'UNKNOWN_CAMPAIGN_DENIED')
check(get(A+'/csv/9999999').status_code==404,'UNKNOWN_CSV_DENIED')
# No public activation path: only the runner seeds a synthetic active campaign.
query("UPDATE public.campanhas_promocionais SET mp_plano_id='cp045-ficticio', status='ativa' WHERE id=:i",{'i':int(cid)})
query("INSERT INTO public.campanhas_adesoes(campanha_id,vaga_numero,empresa_id,cnpj,reserva_expira_em,referencia_externa) VALUES(:i,1,9901,'11222333000181',clock_timestamp()+interval '1 hour','cp045-ficticia')",{'i':int(cid)})
c=rows()[0];check(c['reserved']==1 and not c['accepting'] and not c['linked'] and len(c['people'])==1,'SYNTHETIC_RESERVATION_VISIBLE')
# Seed an already-granted synthetic benefit, independently from the administrative API.
query("INSERT INTO public.campanhas_adesoes(campanha_id,vaga_numero,empresa_id,cnpj,reserva_expira_em,referencia_externa) VALUES(:i,2,9902,'12345678000199',clock_timestamp()+interval '1 hour','cp045-beneficio')",{'i':int(cid)})
query("UPDATE public.campanhas_adesoes SET status='aguardando_provedor' WHERE referencia_externa='cp045-beneficio'")
query("UPDATE public.campanhas_adesoes SET status='autorizada',mp_assinatura_id='cp045-sintetico',confirmada_em=clock_timestamp(),gratuidade_inicio_em=clock_timestamp(),gratuidade_fim_em=clock_timestamp()+interval '6 months' WHERE referencia_externa='cp045-beneficio'")
benefits=query("SELECT status,confirmada_em,gratuidade_inicio_em,gratuidade_fim_em,mp_assinatura_id FROM public.campanhas_adesoes ORDER BY id")
check(api('/save',{**d,'id':cid}).status_code==409,'ACTIVE_EDIT_DENIED')
check(api('/transition',{'id':cid,'action':'suspender','confirmed':False}).status_code==400,'CONFIRMATION_REQUIRED')
check(api('/transition',{'id':cid,'action':'suspender','confirmed':True}).get_json()['status']=='suspensa','SUSPEND')
check(api('/transition',{'id':cid,'action':'encerrar','confirmed':True}).get_json()['status']=='encerrada','CLOSE')
c=rows()[0];check(c['reserved']==1 and c['confirmed']==1 and c['status']=='encerrada' and len(c['events'])==4,'HISTORY_AND_RESERVATION_PRESERVED')
check(query("SELECT status,confirmada_em,gratuidade_inicio_em,gratuidade_fim_em,mp_assinatura_id FROM public.campanhas_adesoes ORDER BY id")==benefits,'CONFIRMED_BENEFIT_PRESERVED')
r=get(A+'/csv/'+cid);check(r.status_code==200 and r.data.startswith(b'\xef\xbb\xbf') and 'attachment' in r.headers['Content-Disposition'],'CSV_SERVER')
app.config['CP_CAMPAIGNS_ADMIN_ENABLED']=False
check(get(P).status_code==404 and get(A+'/campaigns').status_code==404,'RUNTIME_GATE_OFF')
app.config['CP_CAMPAIGNS_ADMIN_ENABLED']=True
check(post('/admin/logout',{'csrf_token':t}).status_code==302,'LOGOUT')
check(get(P).status_code==403 and get(A+'/campaigns').status_code==403 and get(A+'/csv/'+cid).status_code==403,'LOGOUT_REVOKES_ACCESS')
login()
for limit,months,cents in ((1,1,1),(10000,60,9_999_999)):
    token_now=get(A+'/csrf').get_json()['csrf_token']
    terms=dict(d,limit=limit,months=months,cents=cents,end='2020-01-16T09:00')
    result=api('/save',terms,token_now)
    check(result.status_code==200,'BOUNDARY_SAVE')
    saved=next(row for row in rows() if row['id']==result.get_json()['id'])
    check(all(saved[k]==terms[k] for k in ('limit','months','cents','start','end'))
          and saved['status']=='rascunho' and not saved['accepting'],'BOUNDARY_READ')
print('CP045_REAL_APP_TESTS='+str(n),flush=True)
