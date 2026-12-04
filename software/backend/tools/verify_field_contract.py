"""Release regressions: isolated in-memory fixtures; no PostgreSQL/network/model loading."""
import os,sys,secrets,json,math
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ['DATABASE_URL']='sqlite+pysqlite:///:memory:'
os.environ['JWT_SECRET']=secrets.token_urlsafe(48)
os.environ['SCHEDULER_ENABLED']='false'
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import get_db
from app.models import User,Household,TankGroup,Device,Reading
from app.management_models import DeviceInventory,DeviceProfile,SecurityAudit
from app.api import management
from app.security import create_access_token
from app.conversion import convert,MAX_DISTANCE_MM
from app.services.ingest import ingest_readings
from app.services.queries import latest_reading
results=[]
def check(name,ok):
 results.append({'name':name,'status':'PASS' if ok else 'FAIL'})
 if not ok:raise AssertionError(name)
engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
for t in [User,Household,TankGroup,Device,DeviceInventory,DeviceProfile,SecurityAudit,Reading]:t.__table__.create(engine)
Session=sessionmaker(engine,expire_on_commit=False)
def session():
 with Session() as s:yield s
app=FastAPI();app.include_router(management.router);app.dependency_overrides[get_db]=session
with Session() as s:
 users=[User(email=f'{x}@example.invalid',password_hash='not-a-credential',name=x,role='admin' if x=='admin' else 'user',language='en') for x in ['admin','owner','other']]
 s.add_all(users);s.flush();aid,oid,fid=[u.id for u in users]
 h=Household(owner_user_id=oid,name='SYNTHETIC');h2=Household(owner_user_id=fid,name='SYNTHETIC FOREIGN');s.add_all([h,h2]);s.flush()
 g=TankGroup(household_id=h.id,name='SYNTHETIC',n_tanks=1,capacity_l_each=1000,height_mm=1000,sensor_gap_mm=100)
 g2=TankGroup(household_id=h2.id,name='FOREIGN',n_tanks=1,capacity_l_each=1000,height_mm=1000,sensor_gap_mm=100)
 s.add_all([g,g2]);s.commit();gid,gid2=g.id,g2.id
headers=lambda i:{'Authorization':'Bearer '+create_access_token(i)}
with TestClient(app) as c:
 r=c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'SYNTHETIC-PENDING','owner_user_id':oid})
 check('Owner-bound pending provisioning succeeds',r.status_code==201 and r.json()['geometry_status']=='PENDING_CONFIGURATION')
 claim={'device_uid':'SYNTHETIC-PENDING','activation_code':r.json()['activation_code']}
 renewed=c.post('/api/v1/admin/inventory/SYNTHETIC-PENDING/activation-code',headers=headers(aid))
 check('Activation reissue is private and explicit',renewed.status_code==200 and renewed.headers['cache-control']=='no-store')
 check('Old code invalid after reissue',c.post('/api/v1/devices/activate',headers=headers(oid),json=claim).status_code==404)
 claim['activation_code']=renewed.json()['activation_code']
 check('Pending geometry cannot activate',c.post('/api/v1/devices/activate',headers=headers(oid),json=claim).status_code==404)
 with Session() as s:
  i=s.get(DeviceInventory,'SYNTHETIC-PENDING');check('Pending has no fake geometry or partial claim',i.tank_group_id is None and i.claimed_at is None and s.scalar(select(func.count()).select_from(Device))==0)
 check('Owner cannot assign geometry',c.patch('/api/v1/admin/inventory/SYNTHETIC-PENDING/geometry',headers=headers(oid),json={'tank_group_id':gid}).status_code==403)
 check('Foreign owner geometry rejected',c.patch('/api/v1/admin/inventory/SYNTHETIC-PENDING/geometry',headers=headers(aid),json={'tank_group_id':gid2}).status_code==409)
 check('Admin binds measured geometry',c.patch('/api/v1/admin/inventory/SYNTHETIC-PENDING/geometry',headers=headers(aid),json={'tank_group_id':gid}).status_code==200)
 check('Geometry cannot be silently rebound',c.patch('/api/v1/admin/inventory/SYNTHETIC-PENDING/geometry',headers=headers(aid),json={'tank_group_id':gid2}).status_code==409)
 check('Configured owner can activate',c.post('/api/v1/devices/activate',headers=headers(oid),json=claim).status_code==201)
 check('Activation replay rejected',c.post('/api/v1/devices/activate',headers=headers(oid),json=claim).status_code==404)
 check('Claimed device cannot get new activation code',c.post('/api/v1/admin/inventory/SYNTHETIC-PENDING/activation-code',headers=headers(aid)).status_code==409)
 check('Ownerless pending rejected',c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'SYNTHETIC-NO-OWNER'}).status_code==422)
 check('Conflicting owner rejected',c.post('/api/v1/admin/inventory',headers=headers(aid),json={'device_uid':'SYNTHETIC-WRONG','tank_group_id':gid,'owner_user_id':fid}).status_code==409)
 check('Missing telemetry remains null',management.ProfileIn().battery_count is None)
capacity=math.pi*535**2*2000/1e6;lpm=capacity/2000
for distance,pct in [(160,100),(660,75),(1160,50),(1660,25),(2160,0)]:
 level,volume=convert(distance,2000,160,lpm)
 check(f'Khaled geometry {distance}mm = {pct}%',abs(level/20-pct)<1e-10 and abs(volume-capacity*pct/100)<1e-8)
check('Capacity independently recomputed',abs(capacity-1798.404714)<1e-5)
# Fake SQL result only exercises validated insert decisions without any real DB.
class Result:
 def __init__(self,values=()):self.values=values
 def scalars(self):return self
 def all(self):return list(self.values)
class DB:
 def execute(self,stmt):return Result([r['ts'] for r in stmt.compile().params.values() if isinstance(r,dict)])
 def commit(self):pass
group=type('Group',(),{'height_mm':6000,'sensor_gap_mm':0,'litres_per_mm':1})()
device=type('Device',(),{'id':1,'tank_group':group,'last_seen_at':None,'last_rssi':None,'last_battery_mv':None})()
now=datetime.now(timezone.utc)
for distance in [None,float('nan'),float('inf'),-1,MAX_DISTANCE_MM+1,6001]:
 r=ingest_readings(DB(),device,[{'ts':now,'distance_mm':distance}]);check(f'Invalid distance rejected {distance}',r.rejected==1 and r.accepted==0)
for distance in [159,2161]:
 device.tank_group=type('Group',(),{'height_mm':2000,'sensor_gap_mm':160,'litres_per_mm':lpm})()
 r=ingest_readings(DB(),device,[{'ts':now,'distance_mm':distance}]);check(f'Geometry boundary not clamped {distance}',r.rejected==1 and 'not clamped' in r.errors[0]['reason'])
class LatestDB:
 def execute(self,sql,params):
  check('Latest query has no temporal median','percentile_cont' not in str(sql) and 'ORDER BY r.ts DESC LIMIT 1' in str(sql))
  return self
 def first(self):return type('Row',(),{'ts':now,'level_mm':700,'volume_l':700})()
check('Latest remains actual 70 percent',latest_reading(LatestDB(),type('G',(),{'id':1,'total_capacity_l':1000})())['fill_pct']==70)
with Session() as s:
 g=TankGroup(household_id=h.id,name='SYNTHETIC ENGINEERING ENVELOPE ONLY',n_tanks=1,capacity_l_each=1000,height_mm=5000,sensor_gap_mm=1000)
 s.add(g);s.flush();d=Device(tank_group_id=g.id,device_uid='SYNTHETIC-RANGE',token_hash='not-a-live-token');s.add(d);s.commit()
 row={'ts':now,'distance_mm':5500.0}
 result=ingest_readings(s,d,[row]);check('Corrected reading above old5000 limit persists',result.accepted==1 and result.rejected==0)
 result=ingest_readings(s,d,[row]);check('Immutable replay deduplicates',result.duplicates==1 and result.accepted==0)
 original=s.scalar(select(Reading).where(Reading.device_id==d.id));check('Persisted mm units unchanged',original.distance_mm==5500 and original.level_mm==500 and original.volume_l==100)
 bad=ingest_readings(s,d,[{'ts':now,'distance_mm':6001.0}]);check('Invalid geometry does not overwrite reading',bad.rejected==1 and s.scalar(select(func.count()).select_from(Reading).where(Reading.device_id==d.id))==1 and original.distance_mm==5500)
for d in (159,2161,float('nan')):
 try:convert(d,2000,160,lpm);raise AssertionError('clamping allowed')
 except ValueError:check('Pure conversion refuses invalid geometry '+str(d),True)
sys.path.insert(0,str(ROOT/'tools'))
from import_csv_v2 import parse_csv,HEADER,NoRedirect
start=datetime(2026,1,1,tzinfo=timezone.utc);end=datetime(2027,1,1,tzinfo=timezone.utc)
header=','.join(HEADER)+'\n'
row='2,1,2026-11-25 22:02:22,1628,27.920200,30.195155,OK,OK,100000\n'
valid,skip=parse_csv((header+row).encode(),start,end)
check('CSV import applies no second calibration',len(valid)==1 and abs(valid[0]['distance_mm']-301.95155)<1e-6 and not skip)
check('CSV timestamps explicitly Amman',valid[0]['ts'].endswith('+03:00'))
check('Invalid status remains local',not parse_csv((header+row.replace(',OK,OK,',',TIMEOUT,OK,')).encode(),start,end)[0])
for name,data in [('duplicate',header+row+row),('wrong correction',header+row.replace('30.195155','32.470110')),('wrong header',row)]:
 try:parse_csv(data.encode(),start,end);raise AssertionError(name)
 except ValueError:check('CSV fails closed '+name,True)
try:NoRedirect().redirect_request(None,None,None,None,None,None);raise AssertionError('redirect')
except ValueError:check('Importer never redirects credential requests',True)
from alembic.config import Config
from alembic import command
import io
buffer=io.StringIO();cfg=Config(str(ROOT/'alembic.ini'),output_buffer=buffer)
cfg.attributes['database_url']='postgresql+psycopg://127.0.0.1/offline_sql_only'
command.upgrade(cfg,'0003:0004',sql=True)
sql=buffer.getvalue();check('0004 PostgreSQL SQL compiles without connection','ALTER TABLE device_inventory ALTER COLUMN tank_group_id DROP NOT NULL' in sql and 'ck_inventory_geometry_or_owner' in sql and 'DROP TABLE' not in sql)
check('Model loading disabled by default',not __import__('app.config',fromlist=['get_settings']).get_settings().model_loading_enabled)
out={'scope':'Synthetic in-memory only; PostgreSQL0004 and field deployment NOT_RUN','passed':len(results),'failed':0,'results':results}
if __name__=='__main__':
 target=ROOT.parents[1]/'verification';target.mkdir(exist_ok=True);(target/'FIELD_CONTRACT_RESULTS.json').write_text(json.dumps(out,indent=2));print(f'{len(results)}/{len(results)} PASS')
 (target/'MIGRATION_0004_POSTGRESQL_PREVIEW.sql').write_text(sql)
