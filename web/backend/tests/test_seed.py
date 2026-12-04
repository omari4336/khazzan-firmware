import sys
from pathlib import Path

from sqlalchemy import func, select

from app.models import Device, Household, Reading, User

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


def test_seed_demo_runs(db, tmp_path, monkeypatch):
    import seed_demo
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "demo_replay_dir", tmp_path)
    rep = seed_demo.seed(days=6, run_jobs=False, verbose=False)
    assert len(rep["houses"]) == 3
    u = db.execute(select(User).where(User.email == seed_demo.DEMO_EMAIL)).scalar_one()
    assert db.execute(select(func.count()).select_from(Household).where(Household.owner_user_id == u.id)
                      ).scalar() == 3
    n = db.execute(select(func.count()).select_from(Reading)).scalar()
    assert n > 3 * 6 * 280                       # ~288 readings a day per device, a few lost
    assert all(h["readings"] > 1500 for h in rep["houses"])
    assert len(list(tmp_path.glob("*.parquet"))) == 3          # future readings for the live replay

    # live replay feeds the next readings through the same insert path
    from datetime import timedelta
    from app.jobs.live_replay import replay_tick
    from app.services.queries import utcnow
    added = replay_tick(db, utcnow() + timedelta(hours=2))
    assert 45 <= added <= 80                      # ~24 readings in 2 h, for each of the 3 devices
    assert replay_tick(db, utcnow() + timedelta(hours=2)) == 0  # nothing twice

    # seeding again replaces the demo account instead of duplicating it
    seed_demo.seed(days=4, run_jobs=False, verbose=False)
    assert db.execute(select(func.count()).select_from(User)).scalar() == 1
    assert db.execute(select(func.count()).select_from(Device)).scalar() == 3
