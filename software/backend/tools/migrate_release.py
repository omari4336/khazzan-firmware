"""Identity-checked migration entry point. Dry-run default; no provisioning or destructive reset."""
import argparse,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,text,inspect
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
def main():
 p=argparse.ArgumentParser();p.add_argument('--expected-database',required=True);p.add_argument('--expected-role',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
 url=make_url(os.environ['DATABASE_URL'])
 if url.get_backend_name()!='postgresql' or url.host!='127.0.0.1' or url.port!=55432 or url.database!=a.expected_database or url.username!=a.expected_role:raise RuntimeError('Configured database identity mismatch')
 engine=create_engine(url)
 try:
  with engine.connect() as c:
   identity=c.execute(text("SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port(),current_setting('listen_addresses'),current_setting('server_encoding')")).one()
   if tuple(identity)!=(a.expected_database,a.expected_role,'127.0.0.1',55432,'127.0.0.1','UTF8'):raise RuntimeError('Authenticated database identity mismatch')
   tables=inspect(c).get_table_names()
   if 'alembic_version' in tables:head=c.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
   elif tables:raise RuntimeError('Nonempty unversioned database refused')
   else:head=None
   if head not in (None,'0002','0003','0004'):raise RuntimeError('Unexpected migration revision')
   print('DATABASE_IDENTITY_VERIFIED; current_revision='+str(head)+'; target=0004')
  if a.apply:
   cfg=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));cfg.attributes['database_url']=url.render_as_string(hide_password=False)
   command.upgrade(cfg,'0004')
   with engine.connect() as c:
    if c.execute(text('SELECT version_num FROM alembic_version')).scalar_one()!='0004':raise RuntimeError('Migration verification failed')
   print('MIGRATION_0004_COMPLETE')
  else:print('DRY_RUN; no schema changes')
 finally:engine.dispose()
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('MIGRATION_STOPPED; identity, privileges and sanitized migration evidence require review. No credentials printed.')
