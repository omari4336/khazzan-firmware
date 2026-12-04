"""Synthetic in-memory DB only. Does not import legacy pytest/conftest or connect to PostgreSQL."""
import os,sys,json,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ['DATABASE_URL']='sqlite+pysqlite:///:memory:'
os.environ['JWT_SECRET']=secrets.token_urlsafe(48)
os.environ['SCHEDULER_ENABLED']='false'
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from datetime import datetime,timedelta,timezone
from app.db import get_db
from app.models import User,Household,TankGroup,Device
from app.management_models import DeviceInventory,DeviceProfile,SecurityAudit
from app.security import hash_password,create_access_token
from app.api import auth,management,setup,devices

results=[]
def check(name,value):
    if not value: raise AssertionError(name)
    results.append({'name':name,'status':'PASS'})

engine=create_engine('sqlite+pysqlite:///:memory:',connect_args={'check_same_thread':False},poolclass=StaticPool)
tables=[User.__table__,Household.__table__,TankGroup.__table__,Device.__table__,DeviceInventory.__table__,DeviceProfile.__table__,SecurityAudit.__table__]
for table in tables:table.create(engine)
Session=sessionmaker(bind=engine,expire_on_commit=False)
def db_override():
    with Session() as s:yield s
app=FastAPI()
for r in [auth.router,setup.router,management.router,devices.router]:app.include_router(r)
app.dependency_overrides[get_db]=db_override
try:
 with Session() as s:
    password=hash_password(secrets.token_urlsafe(24))
    admin=User(email='admin@example.invalid',password_hash=password,name='Fixture Admin',language='en',role='admin')
    owner=User(email='owner@example.invalid',password_hash=password,name='Fixture Owner',language='en')
    foreign=User(email='foreign@example.invalid',password_hash=password,name='Fixture Other',language='en')
    s.add_all([admin,owner,foreign]);s.flush()
    h=Household(owner_user_id=owner.id,name='SYNTHETIC',people_count=1);s.add(h);s.flush()
    g=TankGroup(household_id=h.id,name='SYNTHETIC',n_tanks=1,capacity_l_each=1000,height_mm=1000,sensor_gap_mm=100);s.add(g);s.commit()
    aid,oid,fid,gid=admin.id,owner.id,foreign.id,g.id
 headers=lambda uid:{'Authorization':'Bearer '+create_access_token(uid)}
 with TestClient(app) as c:
    from app.deps import require_admin
    secured=[r for r in management.router.routes if getattr(r,'path','').startswith('/api/v1/admin/')]
    check('Every admin route has server-side guard',bool(secured) and all(any(d.call is require_admin for d in r.dependant.dependencies) for r in secured))
    check('Anonymous admin denied',c.get('/api/v1/admin/devices').status_code==401)
    check('Ordinary user admin denied',c.get('/api/v1/admin/devices',headers=headers(oid)).status_code==403)
    for method,url,payload in [('delete',f'/api/v1/households/1',None),('post',f'/api/v1/households/1/tank-groups',{'n_tanks':1,'capacity_l_each':1,'height_mm':1,'sensor_gap_mm':0}),('delete',f'/api/v1/tank-groups/{gid}',None),('post','/api/v1/devices/1/token',None),('delete','/api/v1/devices/1',None)]:
        check('Team-only mutation '+method+' '+url,c.request(method,url,headers=headers(oid),json=payload).status_code==403)
    check('Admin allowed',c.get('/api/v1/admin/devices',headers=headers(aid)).status_code==200)
    check('Admin sees household inventory',c.get('/api/v1/admin/households',headers=headers(aid)).status_code==200)
    check('Ordinary account cannot create team household',c.post(f'/api/v1/admin/users/{oid}/households',headers=headers(oid),json={'name':'Denied'}).status_code==403)
    check('Owner list restricted',len(c.get('/api/v1/tank-groups',headers=headers(oid)).json())==1)
    check('Foreign owner list empty',c.get('/api/v1/tank-groups',headers=headers(fid)).json()==[])
    check('Foreign existing group denied',c.get(f'/api/v1/tank-groups/{gid}',headers=headers(fid)).status_code==404)
    newhome=c.post(f'/api/v1/admin/users/{oid}/households',headers=headers(aid),json={'name':'SYNTHETIC TEAM SETUP'})
    check('Team creates household for intended owner',newhome.status_code==201 and newhome.json()['owner_user_id']==oid)
    newgroup=c.post(f"/api/v1/admin/households/{newhome.json()['id']}/tank-groups",headers=headers(aid),json={'name':'SYNTHETIC','n_tanks':1,'capacity_l_each':1200,'height_mm':1200,'sensor_gap_mm':150})
    check('Team stores explicit geometry without defaults',newgroup.status_code==201 and newgroup.json()['height_mm']==1200)
    check('Unknown owner refused',c.post('/api/v1/admin/users/999999/households',headers=headers(aid),json={'name':'Unknown'}).status_code==404)
    spec=c.get('/openapi.json').json()
    check('Existing device ingestion path retained','/api/v1/devices/readings' in spec['paths'])
    check('Ingestion still requires separate device token',c.post('/api/v1/devices/readings',headers=headers(oid),json={'device_uid':'UNKNOWN','readings':[]}).status_code==401)
    check('Role from DB returned by me',c.get('/api/v1/auth/me',headers=headers(aid)).json()['role']=='admin')
    check('Self promotion rejected',c.patch('/api/v1/auth/me',headers=headers(oid),json={'role':'admin'}).status_code==422)
    check('Registration role injection rejected',c.post('/api/v1/auth/register',json={'name':'X','email':'new@example.com','password':'test-fixture-only','role':'admin'}).status_code==422)
    check('Normal provisioning denied',c.post('/api/v1/admin/inventory',headers=headers(oid),json={'device_uid':'FIXTURE-1','tank_group_id':gid}).status_code==403)
    check('Legacy registration cannot bypass admin',c.post(f'/api/v1/tank-groups/{gid}/devices',headers=headers(oid),json={'device_uid':'BYPASS'}).status_code==403)
    r=c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'FIXTURE-1','tank_group_id':gid})
    check('Provision created',r.status_code==201);created=r.json();check('Secrets response no-store',r.headers['cache-control']=='no-store')
    inv=c.get('/api/v1/admin/inventory',headers=headers(aid)).json()
    check('Inventory never returns credential hashes or secrets',all(not any(k in x for k in ['token_hash','activation_hash','device_token','activation_code']) for x in inv))
    check('Duplicate UID rejected',c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'FIXTURE-1','tank_group_id':gid}).status_code==409)
    claim={'device_uid':'FIXTURE-1','activation_code':created['activation_code']}
    check('Foreign owner cannot claim even with code',c.post('/api/v1/devices/activate',headers=headers(fid),json=claim).status_code==404)
    check('Wrong code rejected',c.post('/api/v1/devices/activate',headers=headers(oid),json={**claim,'activation_code':'x'*43}).status_code==404)
    r=c.post('/api/v1/devices/activate',headers=headers(oid),json=claim);check('Intended owner claim succeeds',r.status_code==201);did=r.json()['id']
    check('Claim returns no device secret',not any(x in r.json() for x in ['device_token','activation_code','token_hash']))
    check('Single use enforced',c.post('/api/v1/devices/activate',headers=headers(oid),json=claim).status_code==404)
    with Session() as s:
        d=s.get(Device,did);check('Device token hash copied without rotation',d.token_hash==s.get(DeviceInventory,'FIXTURE-1').token_hash and d.token_hash!=created['device_token'])
        check('Exactly one device after replay',s.scalar(select(func.count()).select_from(Device))==1)
    check('Missing profile is null not fake battery',c.get(f'/api/v1/devices/{did}/profile',headers=headers(oid)).json() is None)
    check('Foreign profile denied',c.get(f'/api/v1/devices/{did}/profile',headers=headers(fid)).status_code==404)
    check('User cannot write capabilities',c.post('/api/v1/admin/devices/FIXTURE-1/profiles',headers=headers(oid),json={}).status_code==403)
    profile={'power_source':'solar','battery_chemistry':'lifepo4','battery_series':1,'battery_parallel':2}
    p=c.post('/api/v1/admin/devices/FIXTURE-1/profiles',headers=headers(aid),json=profile)
    check('Profile revision one',p.status_code==201 and p.json()['version']==1)
    check('No invented battery or charging state',p.json()['capabilities']['charging_supported'] is None and 'battery_percent' not in p.json()['capabilities'])
    p=c.post('/api/v1/admin/devices/FIXTURE-1/profiles',headers=headers(aid),json={**profile,'battery_series':2})
    check('Profile append-only revision two',p.status_code==201 and p.json()['version']==2)
    with Session() as s:check('Prior profile retained',s.scalar(select(func.count()).select_from(DeviceProfile))==2)
    check('Owner reads latest profile',c.get(f'/api/v1/devices/{did}/profile',headers=headers(oid)).json()['version']==2)
    listing=c.get('/api/v1/admin/devices',headers=headers(aid)).json();check('Admin devices grouped with real owner',listing[0]['owner']['id']==oid)
    check('Invalid capability metadata rejected',c.post('/api/v1/admin/devices/FIXTURE-1/profiles',headers=headers(aid),json={'battery_percent':100}).status_code==422)
    check('Geometry mutation restricted to team',c.patch(f'/api/v1/tank-groups/{gid}',headers=headers(oid),json={'height_mm':2}).status_code==403)
    r=c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'FIXTURE-EXPIRED','tank_group_id':gid});expired=r.json()
    with Session() as s:
        s.get(DeviceInventory,'FIXTURE-EXPIRED').expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);s.commit()
    check('Expired claim rejected',c.post('/api/v1/devices/activate',headers=headers(oid),json={'device_uid':'FIXTURE-EXPIRED','activation_code':expired['activation_code']}).status_code==404)
    for _ in range(12):last=c.post('/api/v1/devices/activate',headers=headers(oid),json={**claim,'activation_code':'x'*43})
    check('Persistent activation attempt limit',last.status_code==429)
    with Session() as s:
        check('Rejected requests preserved device count',s.scalar(select(func.count()).select_from(Device))==1)
        a=s.scalars(select(SecurityAudit)).all();check('Audit never stores secrets',all(created['activation_code'] not in x.target_uid and created['device_token'] not in x.target_uid for x in a))
        s.get(User,aid).role='user';s.commit()
    check('DB demotion invalidates existing token permissions',c.get('/api/v1/admin/devices',headers=headers(aid)).status_code==403)
except Exception as e:
 results.append({'name':str(e),'status':'FAIL'})
 raise
finally:
 engine.dispose()
 out={'scope':'Synthetic isolated in-memory SQLite; no production DB or services','pass':sum(x['status']=='PASS' for x in results),'fail':sum(x['status']=='FAIL' for x in results),'results':results,'postgresql_migration_execution':'NOT_RUN','postgresql_concurrency':'NOT_RUN'}
 (ROOT.parent/'MANAGEMENT_TEST_RESULTS.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
 print(f"{out['pass']} PASS / {out['fail']} FAIL (isolated SQLite)")
