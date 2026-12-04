"""Request dependencies: current user and ownership checks.

Everything a user can reach hangs off households.owner_user_id. Objects owned by someone else
answer 404 (not 403), so IDs of other users' data are not revealed.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Alert, Device, Household, TankGroup, User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> User:
    uid = decode_access_token(creds.credentials) if creds else None
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not authenticated",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def _not_found(what: str):
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def owned_household(db: Session, user: User, household_id: int) -> Household:
    h = db.get(Household, household_id)
    if h is None or h.owner_user_id != user.id:
        raise _not_found("household")
    return h


def owned_group(db: Session, user: User, group_id: int) -> TankGroup:
    g = db.get(TankGroup, group_id)
    if g is None or g.household.owner_user_id != user.id:
        raise _not_found("tank group")
    return g


def owned_device(db: Session, user: User, device_id: int) -> Device:
    d = db.get(Device, device_id)
    if d is None or d.tank_group.household.owner_user_id != user.id:
        raise _not_found("device")
    return d


def owned_alert(db: Session, user: User, alert_id: int) -> Alert:
    a = db.get(Alert, alert_id)
    if a is None:
        raise _not_found("alert")
    owned_group(db, user, a.tank_group_id)
    return a


def user_group_ids(db: Session, user_id: int) -> list[int]:
    q = (select(TankGroup.id).join(Household).where(Household.owner_user_id == user_id).order_by(TankGroup.id))
    return list(db.execute(q).scalars())


def require_admin(user: User = Depends(get_current_user)) -> User:
    # Always read the authoritative current role from the DB, never from client/JWT claims.
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "administrator permission required")
    return user
