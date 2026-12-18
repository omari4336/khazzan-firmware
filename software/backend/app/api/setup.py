"""Households, tank groups and device registration."""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_admin, get_current_user, owned_device, owned_group, owned_household
from ..models import Device, Household, TankGroup, User
from ..schemas import (DeviceCreated, DeviceIn, DeviceOut, DeviceStatus, HouseholdIn, HouseholdOut, HouseholdUpdate,
                       TankGroupIn, TankGroupOut, TankGroupSummary, TankGroupUpdate)
from ..services import queries as q
from ..security import hash_device_token, new_device_token

router = APIRouter(prefix="/api/v1", tags=["setup"])


# ----------------------------------------------------------------------------- households

@router.get("/households", response_model=list[HouseholdOut])
def list_households(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.execute(select(Household).where(Household.owner_user_id == user.id).order_by(Household.id)).scalars()


@router.post("/households", response_model=HouseholdOut, status_code=201)
def create_household(body: HouseholdIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    h = Household(owner_user_id=user.id, **body.model_dump())
    db.add(h)
    db.commit()
    return h


@router.get("/households/{household_id}", response_model=HouseholdOut)
def get_household(household_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return owned_household(db, user, household_id)


@router.patch("/households/{household_id}", response_model=HouseholdOut)
def update_household(household_id: int, body: HouseholdUpdate, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    h = owned_household(db, user, household_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(h, k, v)
    db.commit()
    return h


@router.delete("/households/{household_id}", status_code=204)
def delete_household(household_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    db.delete(owned_household(db, user, household_id))
    db.commit()
    return Response(status_code=204)


# ----------------------------------------------------------------------------- tank groups

@router.get("/tank-groups", response_model=list[TankGroupSummary], summary="All tank groups of the user")
def list_all_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(TankGroup, Household.name).join(Household)
                      .where(Household.owner_user_id == user.id).order_by(Household.id, TankGroup.id)).all()
    return [TankGroupSummary(**TankGroupOut.model_validate(g).model_dump(), household_name=n) for g, n in rows]


@router.get("/households/{household_id}/tank-groups", response_model=list[TankGroupOut])
def list_groups(household_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return owned_household(db, user, household_id).tank_groups


@router.post("/households/{household_id}/tank-groups", response_model=TankGroupOut, status_code=201)
def create_group(household_id: int, body: TankGroupIn, user: User = Depends(require_admin),
                 db: Session = Depends(get_db)):
    h = owned_household(db, user, household_id)
    g = TankGroup(household_id=h.id, **body.model_dump())
    db.add(g)
    db.commit()
    db.refresh(g)          # load the generated columns
    return g


@router.get("/tank-groups/{group_id}", response_model=TankGroupOut)
def get_group(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return owned_group(db, user, group_id)


@router.patch("/tank-groups/{group_id}", response_model=TankGroupOut,
              description="Changing the geometry affects new readings only; stored levels are not recomputed.")
def update_group(group_id: int, body: TankGroupUpdate, user: User = Depends(require_admin),
                 db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(g, k, v)
    db.commit()
    db.refresh(g)
    return g


@router.delete("/tank-groups/{group_id}", status_code=204)
def delete_group(group_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    db.delete(owned_group(db, user, group_id))
    db.commit()
    return Response(status_code=204)


# ----------------------------------------------------------------------------- devices

@router.get("/tank-groups/{group_id}/devices", response_model=list[DeviceStatus])
def list_devices(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = q.utcnow()
    return [DeviceStatus(**DeviceOut.model_validate(d).model_dump(), **q.device_out(d, now))
            for d in owned_group(db, user, group_id).devices]


@router.post("/tank-groups/{group_id}/devices", response_model=DeviceCreated, status_code=201,
             description="Registers a device. The device token is returned ONCE; only its hash is stored.")
def register_device(group_id: int, body: DeviceIn, user: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    g = owned_group(db, user, group_id)
    if db.execute(select(Device).where(Device.device_uid == body.device_uid)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "device_uid already registered")
    token = new_device_token()
    d = Device(tank_group_id=g.id, token_hash=hash_device_token(token), **body.model_dump())
    db.add(d)
    db.commit()
    return DeviceCreated(**DeviceOut.model_validate(d).model_dump(), device_token=token)


@router.post("/devices/{device_id}/token", response_model=DeviceCreated,
             description="Issue a new token (the old one stops working). Shown once.")
def rotate_token(device_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = owned_device(db, user, device_id)
    token = new_device_token()
    d.token_hash = hash_device_token(token)
    db.commit()
    return DeviceCreated(**DeviceOut.model_validate(d).model_dump(), device_token=token)


@router.delete("/devices/{device_id}", status_code=204)
def delete_device(device_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    db.delete(owned_device(db, user, device_id))
    db.commit()
    return Response(status_code=204)
