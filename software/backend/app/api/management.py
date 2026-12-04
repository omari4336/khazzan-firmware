"""Server-enforced admin inventory and owner-only one-time activation.

No raw tokens/codes in list responses or audit records. Existing ingestion is unchanged.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal
import secrets
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import get_current_user, require_admin, owned_device
from ..models import User, Household, TankGroup, Device
from ..management_models import DeviceInventory, DeviceProfile, SecurityAudit
from ..security import hash_device_token, verify_device_token, new_device_token
from ..schemas import HouseholdIn, TankGroupIn, TankGroupOut

router = APIRouter(prefix="/api/v1", tags=["device management"])

class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

class ProvisionIn(StrictInput):
    device_uid: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_\-:.]+$")
    tank_group_id: int | None = Field(default=None, gt=0)
    owner_user_id: int | None = Field(default=None, gt=0)

class GeometryAssignmentIn(StrictInput):
    tank_group_id: int = Field(gt=0)

class ActivationIn(StrictInput):
    device_uid: str = Field(min_length=3, max_length=64)
    activation_code: SecretStr = Field(min_length=24, max_length=128)

class ProfileIn(StrictInput):
    power_source: Literal["unknown", "usb", "battery", "solar", "mains", "hybrid"] = "unknown"
    battery_chemistry: Literal["unknown", "lipo", "liion", "lifepo4", "lead_acid", "nimh"] = "unknown"
    battery_count: int | None = Field(default=None, ge=1, le=24)
    battery_series: int | None = Field(default=None, ge=1, le=24)
    battery_parallel: int | None = Field(default=None, ge=1, le=24)
    charging_supported: bool | None = None
    supports_battery_voltage: bool | None = None
    supports_rssi: bool | None = None
    has_rtc: bool | None = None
    has_microsd: bool | None = None

def audit(db, user, action, uid):
    db.add(SecurityAudit(actor_id=user.id, action=action, target_uid=uid))

def profile_out(p):
    return None if p is None else {"version": p.version, "capabilities": p.capabilities, "created_at": p.created_at}

def latest_profile(db, uid):
    return db.scalar(select(DeviceProfile).where(DeviceProfile.device_uid == uid).order_by(DeviceProfile.version.desc()).limit(1))

@router.get("/admin/users")
def admin_users(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id":u.id,"name":u.name,"email":u.email,"role":u.role} for u in db.scalars(select(User).order_by(User.id).limit(500))]

@router.get("/admin/households")
def admin_households(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id":h.id,"name":h.name,"owner_user_id":h.owner_user_id,"groups":[{"id":g.id,"name":g.name} for g in h.tank_groups]} for h in db.scalars(select(Household).order_by(Household.id).limit(500))]

@router.post("/admin/users/{owner_id}/households",status_code=201)
def team_household(owner_id:int,body:HouseholdIn,user:User=Depends(require_admin),db:Session=Depends(get_db)):
    if db.get(User,owner_id) is None:raise HTTPException(404,"owner not found")
    h=Household(owner_user_id=owner_id,**body.model_dump());db.add(h)
    audit(db,user,"household.created",str(owner_id));db.commit();db.refresh(h)
    return {"id":h.id,"owner_user_id":h.owner_user_id,"name":h.name}

@router.post("/admin/households/{household_id}/tank-groups",status_code=201,response_model=TankGroupOut)
def team_group(household_id:int,body:TankGroupIn,user:User=Depends(require_admin),db:Session=Depends(get_db)):
    if db.get(Household,household_id) is None:raise HTTPException(404,"household not found")
    g=TankGroup(household_id=household_id,**body.model_dump());db.add(g)
    audit(db,user,"tank_group.created",str(household_id));db.commit();db.refresh(g)
    return g

@router.get("/admin/devices")
def admin_devices(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(Device, TankGroup, Household, User).join(TankGroup, Device.tank_group_id == TankGroup.id).join(Household, TankGroup.household_id == Household.id).join(User, Household.owner_user_id == User.id).order_by(User.id, Device.id).limit(500))
    return [{"id":d.id,"device_uid":d.device_uid,"owner":{"id":u.id,"name":u.name,"email":u.email},"tank_group_id":g.id,"tank_name":g.name,"last_seen_at":d.last_seen_at,"profile":profile_out(latest_profile(db,d.device_uid))} for d,g,h,u in rows]

@router.get("/admin/inventory")
def inventory(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"device_uid":i.device_uid,"tank_group_id":i.tank_group_id,"owner_user_id":i.owner_user_id,"geometry_status":"CONFIGURED" if i.tank_group_id else "PENDING_CONFIGURATION","claimed":i.claimed_at is not None,"expires_at":i.expires_at} for i in db.scalars(select(DeviceInventory).order_by(DeviceInventory.device_uid).limit(500))]

@router.post("/admin/inventory", status_code=201)
def provision(body: ProvisionIn, response: Response, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    group=db.get(TankGroup,body.tank_group_id) if body.tank_group_id else None
    if body.tank_group_id and group is None: raise HTTPException(404,"tank group not found")
    owner_id=group.household.owner_user_id if group else body.owner_user_id
    if owner_id is None or db.get(User,owner_id) is None: raise HTTPException(422,"valid owner or tank group required")
    if group and body.owner_user_id and body.owner_user_id!=owner_id: raise HTTPException(409,"owner mismatch")
    if db.get(DeviceInventory,body.device_uid) or db.scalar(select(Device.id).where(Device.device_uid==body.device_uid)):
        raise HTTPException(409,"device UID already exists")
    token,code = new_device_token(),secrets.token_urlsafe(32)
    expiry=datetime.now(timezone.utc)+timedelta(days=7)
    db.add(DeviceInventory(device_uid=body.device_uid,tank_group_id=body.tank_group_id,owner_user_id=owner_id,token_hash=hash_device_token(token),activation_hash=hash_device_token(code),expires_at=expiry,provisioned_by=user.id))
    audit(db,user,"device.provisioned",body.device_uid)
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,"device UID already exists")
    response.headers["Cache-Control"]="no-store"
    return {"device_uid":body.device_uid,"device_token":token,"activation_code":code,"expires_at":expiry,"geometry_status":"CONFIGURED" if group else "PENDING_CONFIGURATION"}

@router.post("/devices/activate", status_code=201)
def activate(body: ActivationIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Persisted bounded attempts; advisory/client counters alone cannot enforce this policy.
    since=datetime.now(timezone.utc)-timedelta(minutes=5)
    # Serialize attempts per authenticated user on PostgreSQL, including failures.
    db.scalar(select(User).where(User.id==user.id).with_for_update())
    count=db.scalar(select(func.count()).select_from(SecurityAudit).where(SecurityAudit.actor_id==user.id,SecurityAudit.action=="device.activation_attempt",SecurityAudit.created_at>=since))
    if count>=10: raise HTTPException(429,"activation attempt limit reached")
    audit(db,user,"device.activation_attempt","activation")
    i=db.scalar(select(DeviceInventory).where(DeviceInventory.device_uid==body.device_uid).with_for_update())
    group=db.get(TankGroup,i.tank_group_id) if i and i.tank_group_id else None
    expiry=i.expires_at.replace(tzinfo=timezone.utc) if i and i.expires_at.tzinfo is None else (i.expires_at if i else None)
    valid=i and group and group.household.owner_user_id==user.id and i.claimed_at is None and expiry>datetime.now(timezone.utc) and verify_device_token(body.activation_code.get_secret_value(),i.activation_hash)
    if not valid:
        db.commit();raise HTTPException(404,"activation unavailable")
    d=Device(tank_group_id=i.tank_group_id,device_uid=i.device_uid,token_hash=i.token_hash,link_type="wifi")
    db.add(d);i.claimed_at=datetime.now(timezone.utc);i.claimed_user_id=user.id
    audit(db,user,"device.activated",i.device_uid)
    try: db.commit();db.refresh(d)
    except IntegrityError:
        db.rollback();raise HTTPException(409,"activation unavailable")
    return {"device_uid":d.device_uid,"id":d.id,"tank_group_id":d.tank_group_id,"status":"activated"}

@router.post("/admin/devices/{uid}/profiles", status_code=201)
def create_profile(uid:str, body:ProfileIn, user:User=Depends(require_admin),db:Session=Depends(get_db)):
    record=db.scalar(select(DeviceInventory).where(DeviceInventory.device_uid==uid).with_for_update())
    if record is None: record=db.scalar(select(Device).where(Device.device_uid==uid).with_for_update())
    if record is None: raise HTTPException(404,"device not found")
    previous=latest_profile(db,uid)
    p=DeviceProfile(device_uid=uid,version=(previous.version+1 if previous else 1),capabilities=body.model_dump(),created_by=user.id)
    db.add(p);audit(db,user,"device.profile_created",uid)
    try: db.commit();db.refresh(p)
    except IntegrityError:
        db.rollback();raise HTTPException(409,"profile revision conflict")
    return profile_out(p)

@router.get("/devices/{device_id}/profile")
def read_profile(device_id:int,user:User=Depends(get_current_user),db:Session=Depends(get_db)):
    d=owned_device(db,user,device_id)
    return profile_out(latest_profile(db,d.device_uid))

@router.get("/admin/tank-groups/{group_id}/status")
def admin_group_status(group_id:int,user:User=Depends(require_admin),db:Session=Depends(get_db)):
    from .data import get_status
    g=db.get(TankGroup,group_id)
    if g is None: raise HTTPException(404,"tank group not found")
    # Reuse validated owner-scoped serializer with the actual owner only AFTER admin guard.
    return get_status(group_id,db.get(User,g.household.owner_user_id),db)

@router.patch("/admin/inventory/{uid}/geometry")
def assign_geometry(uid:str,body:GeometryAssignmentIn,user:User=Depends(require_admin),db:Session=Depends(get_db)):
    i=db.scalar(select(DeviceInventory).where(DeviceInventory.device_uid==uid).with_for_update())
    if i is None: raise HTTPException(404,"device not found")
    if i.claimed_at is not None or i.tank_group_id is not None: raise HTTPException(409,"geometry already bound; reviewed reconfiguration required")
    group=db.get(TankGroup,body.tank_group_id)
    if group is None: raise HTTPException(404,"tank group not found")
    if group.household.owner_user_id!=i.owner_user_id: raise HTTPException(409,"owner mismatch")
    i.tank_group_id=group.id
    audit(db,user,"device.geometry_configured",uid);db.commit()
    return {"device_uid":uid,"tank_group_id":group.id,"geometry_status":"CONFIGURED"}

@router.post("/admin/inventory/{uid}/activation-code")
def reissue_activation(uid:str,response:Response,user:User=Depends(require_admin),db:Session=Depends(get_db)):
    i=db.scalar(select(DeviceInventory).where(DeviceInventory.device_uid==uid).with_for_update())
    if i is None: raise HTTPException(404,"device not found")
    if i.claimed_at is not None: raise HTTPException(409,"already activated")
    code=secrets.token_urlsafe(32)
    i.activation_hash=hash_device_token(code);i.expires_at=datetime.now(timezone.utc)+timedelta(days=7)
    audit(db,user,"device.activation_code_reissued",uid);db.commit()
    response.headers["Cache-Control"]="no-store"
    return {"device_uid":uid,"activation_code":code,"expires_at":i.expires_at}
