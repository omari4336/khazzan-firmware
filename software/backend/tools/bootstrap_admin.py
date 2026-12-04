"""Explicit operator-only first-admin bootstrap. Never invoked by startup or public API.

DATABASE_URL must be supplied privately. Dry-run by default; do not run before migration approval.
"""
import argparse,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,select,text,func
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from app.models import User
from app.management_models import SecurityAudit

def main():
    p=argparse.ArgumentParser();p.add_argument('--email',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--expected-database',required=True);args=p.parse_args()
    raw=os.environ.get('DATABASE_URL')
    if not raw:raise SystemExit('DATABASE_URL must be supplied privately; defaults are not used')
    url=make_url(raw)
    if url.get_backend_name()!='postgresql' or url.host!='127.0.0.1' or url.port!=55432 or url.database!=args.expected_database:
        raise SystemExit('Database identity configuration mismatch')
    engine=create_engine(url,pool_pre_ping=True)
    try:
        with Session(engine) as s,s.begin():
            s.execute(text('SELECT pg_advisory_xact_lock(74153003)'))
            if s.execute(text('SELECT version_num FROM alembic_version')).scalar_one()!='0004':raise RuntimeError('Migration head mismatch')
            actual=s.execute(text("SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port(),current_setting('listen_addresses'),current_setting('server_encoding')")).one()
            if tuple(actual)!=(args.expected_database,url.username,'127.0.0.1',55432,'127.0.0.1','UTF8'):raise RuntimeError('Authenticated database identity mismatch')
            if s.scalar(select(func.count()).select_from(User).where(User.role=='admin')):raise RuntimeError('An administrator already exists; bootstrap refused')
            user=s.scalar(select(User).where(func.lower(User.email)==args.email.lower()).with_for_update())
            if user is None or user.role!='user':raise RuntimeError('Existing ordinary account required')
            if args.apply:
                user.role='admin';s.add(SecurityAudit(actor_id=user.id,action='admin.initial_bootstrap',target_uid=str(user.id)))
                print('INITIAL_ADMIN_APPLIED')
            else:print('DRY_RUN_OK; no role changed')
    finally:engine.dispose()

if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('Bootstrap failed; no credentials printed. Review migration, ownership and account privately.')
