"""Kitchloop API: a transparent, local-first household food tracker."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import date, datetime, timedelta
from pathlib import Path
import re
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, delete, func, inspect, select, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

APP_ENV = os.getenv("APP_ENV", "development").lower()
configured_db_url = os.getenv("DATABASE_URL")
if APP_ENV == "production" and not configured_db_url:
    raise RuntimeError("Set DATABASE_URL to a persistent PostgreSQL database before production startup.")
DB_URL = configured_db_url or "sqlite:///./kitchloop.db"
if DB_URL.startswith("postgresql://"):
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
TOKEN_SECRET = os.getenv("TOKEN_SECRET", "local-development-secret-change-before-deploy")
if os.getenv("APP_ENV", "development").lower() == "production" and (len(TOKEN_SECRET) < 32 or TOKEN_SECRET.lower().startswith(("replace", "change", "example"))):
    raise RuntimeError("Set TOKEN_SECRET to a unique random value of at least 32 characters before production startup.")
FOOD_TAXONOMY = {"Produce":["Vegetables","Fruit","Herbs"],"Dairy & eggs":["Dairy","Eggs"],"Meat & seafood":["Poultry","Meat","Seafood"],"Pantry":["Rice & grains","Pulses & lentils","Spices","Oils & condiments","Canned & packaged"],"Bakery & frozen":["Bakery","Frozen vegetables","Frozen meals"],"Leftovers":["Leftovers"],"Other":["Other"]}

class Base(DeclarativeBase): pass

class Household(Base):
    __tablename__ = "households"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(256))
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class FoodItem(Base):
    __tablename__ = "food_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(40), default="Other")
    subcategory: Mapped[str] = mapped_column(String(60), default="Other")
    dietary_type: Mapped[str] = mapped_column(String(20), default="unspecified")
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    location: Mapped[str] = mapped_column(String(60), default="Fridge")
    purchased_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    freshness_days: Mapped[int] = mapped_column(Integer, default=5)
    use_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    best_before: Mapped[date | None] = mapped_column(Date, nullable=True)
    price_inr: Mapped[float] = mapped_column(Float, default=0)
    opened: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class FoodEvent(Base):
    __tablename__ = "food_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("food_items.id"), index=True)
    event: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[float] = mapped_column(Float)
    value_inr: Mapped[float] = mapped_column(Float, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class ShoppingItem(Base):
    __tablename__ = "shopping_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    checked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class HouseholdInvite(Base):
    __tablename__ = "household_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class AppNotification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("food_items.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(140))
    message: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class PurchaseRecord(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipt_uploads.id"), nullable=True)
    item_name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    price_inr: Mapped[float] = mapped_column(Float, default=0)
    purchased_at: Mapped[date] = mapped_column(Date, default=date.today)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class ReceiptUpload(Base):
    __tablename__ = "receipt_uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    stored_path: Mapped[str] = mapped_column(String(500))
    original_name: Mapped[str] = mapped_column(String(180))
    ocr_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="needs_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class PurchaseAvoidance(Base):
    __tablename__ = "purchase_avoidances"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    estimated_value_inr: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class LoginAttempt(Base):
    """A failed sign-in. Kept in the database so the limit holds across serverless instances."""
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=200)
    household: str = Field(default="My household", min_length=1, max_length=100)

class LoginIn(BaseModel): email: str; password: str
class FoodIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "Other"
    subcategory: str = "Other"
    dietary_type: Literal["veg", "non_veg", "egg", "unspecified"] = "unspecified"
    quantity: float = Field(gt=0)
    unit: str = "pieces"
    location: str = "Fridge"
    purchased_on: date | None = None
    freshness_days: int | None = Field(default=None, ge=1, le=365)
    use_by: date | None = None
    best_before: date | None = None
    price_inr: float = Field(default=0, ge=0)
    opened: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def check_category_pair(self):
        if self.category not in FOOD_TAXONOMY or self.subcategory not in FOOD_TAXONOMY[self.category]:
            raise ValueError("Choose a subcategory from the selected food group.")
        return self
class EventIn(BaseModel): quantity: float = Field(gt=0); note: str = ""
class ShoppingIn(BaseModel): name: str = Field(min_length=1, max_length=120); quantity: float = Field(default=1, gt=0); unit: str = "pieces"
class PurchaseConfirmIn(BaseModel): price_inr: float = Field(default=0, ge=0); location: str = "Pantry"
class InviteIn(BaseModel): email: str = Field(min_length=3, max_length=254); role: Literal["member", "admin"] = "member"
class AcceptInviteIn(BaseModel): token: str = Field(min_length=20, max_length=200); leave_current_household: bool = False
class ReceiptLineIn(BaseModel): name: str = Field(min_length=1, max_length=120); quantity: float = Field(default=1, gt=0); unit: str = Field(default="pieces", max_length=30); price_inr: float = Field(default=0, ge=0); category: str = "Other"; subcategory: str = "Other"; dietary_type: Literal["veg", "non_veg", "egg", "unspecified"] = "unspecified"; location: str = "Pantry"
class ReceiptConfirmIn(BaseModel): purchased_on: date = Field(default_factory=date.today); items: list[ReceiptLineIn] = Field(min_length=1, max_length=100)

DEFAULT_DAYS = {"Fruit": 6, "Fruits": 6, "Vegetables": 5, "Herbs": 3, "Dairy": 6, "Meat": 2, "Seafood": 2, "Poultry": 2, "Eggs": 14, "Bakery": 4, "Leftovers": 2, "Frozen vegetables": 90, "Rice & grains": 60, "Pulses & lentils": 60, "Spices": 180, "Oils & condiments": 120, "Other": 5}
RECIPES = [
 {"name":"Spinach & paneer bhurji","time_minutes":20,"meal":"Dinner","dietary_type":"veg","ingredients":["Baby spinach","Paneer","Tomatoes","Coriander"],"instructions":["Wash and roughly chop the spinach and tomatoes.","Warm a little oil, soften the tomatoes, then fold in crumbled paneer.","Add spinach and cook until just wilted. Finish with coriander."],"why":"Uses greens and dairy already in the kitchen."},
 {"name":"Green chutney toast","time_minutes":12,"meal":"Lunch","dietary_type":"veg","ingredients":["Coriander","Sourdough bread","Curd"],"instructions":["Blend coriander with a spoon of curd and a pinch of salt.","Toast the bread until crisp.","Spread with chutney and serve with a little curd."],"why":"A quick use for fresh herbs and bread."},
 {"name":"Tomato dal","time_minutes":30,"meal":"Dinner","dietary_type":"veg","ingredients":["Tomatoes","Cooked dal","Coriander"],"instructions":["Warm the cooked dal with a splash of water.","Add chopped tomatoes and simmer until soft.","Season to taste and top with coriander."],"why":"Gives leftover dal and ripe tomatoes a second life."},
 {"name":"Banana lassi","time_minutes":5,"meal":"Breakfast","dietary_type":"veg","ingredients":["Bananas","Curd"],"instructions":["Blend banana with curd and a little cold water.","Adjust thickness and serve chilled."],"why":"Uses fruit and curd already on hand."},
 {"name":"Quick chicken and tomato skillet","time_minutes":25,"meal":"Dinner","dietary_type":"non_veg","ingredients":["Chicken breast","Tomatoes","Coriander"],"instructions":["Cut chicken into even pieces and cook through in a hot pan.","Add chopped tomatoes and simmer until soft.","Finish with coriander. Check the chicken is fully cooked before serving."],"why":"Uses household poultry alongside ripe produce."},
 {"name":"Egg and greens toast","time_minutes":15,"meal":"Breakfast","dietary_type":"egg","ingredients":["Eggs","Baby spinach","Sourdough bread"],"instructions":["Wilt the spinach in a pan.","Cook the egg to your preference, following safe handling guidance.","Serve over toasted bread with the greens."],"why":"Combines breakfast staples already on hand."},
]

RECEIPT_NON_ITEM = re.compile(r"\b(?:(?:sub)?totals?|tax(?:es|able)?|[a-z]{0,2}gst(?:in)?|discounts?|cash(?:back|ier)?|change|balance|amount|thank you)\b", re.IGNORECASE)

def singular(word: str) -> str:
    if len(word)<4 or word.endswith(("ss","us")): return word
    if word.endswith("ies"): return word[:-3]+"y"
    if word.endswith(("oes","ses","xes","ches","shes")): return word[:-2]
    return word[:-1] if word.endswith("s") else word
def ingredient_key(name: str) -> str:
    """Compare food names without caring about case, punctuation, or plurals."""
    return " ".join(singular(word) for word in re.findall(r"\w+",name.casefold()))
def recipe_uses(recipe: dict, skipped: str) -> bool:
    """Err towards hiding a recipe: people use this filter for allergies."""
    text_key=f" {ingredient_key(' '.join([recipe['name'],*recipe['ingredients'],*recipe['instructions']]))} "
    return f" {skipped} " in text_key or any(f" {ingredient_key(name)} " in f" {skipped} " for name in recipe["ingredients"])

def normalize_email(value: str) -> str:
    email=value.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise HTTPException(422,"Enter a valid email address.")
    return email

def db_session():
    with SessionLocal() as db: yield db
Db = Annotated[Session, Depends(db_session)]
def pw_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"
def verify_pw(password: str, saved: str) -> bool:
    try:
        salt_hex, _ = saved.split("$", 1)
        return hmac.compare_digest(pw_hash(password, bytes.fromhex(salt_hex)), saved)
    except (ValueError, TypeError): return False
def token_for(user: User) -> str:
    header=urlsafe_b64encode(json.dumps({"alg":"HS256","typ":"JWT"},separators=(",",":")).encode()).decode().rstrip("=")
    payload=urlsafe_b64encode(json.dumps({"sub":str(user.id),"exp":int(time.time())+86400},separators=(",",":")).encode()).decode().rstrip("=")
    signing_input=f"{header}.{payload}"
    sig=hmac.new(TOKEN_SECRET.encode(),signing_input.encode(),hashlib.sha256).digest()
    return signing_input+"."+urlsafe_b64encode(sig).decode().rstrip("=")
def get_user(db: Db, authorization: Annotated[str | None, Header()] = None) -> User:
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(401,"Sign in to access this household.")
    try:
        header,payload,signature=authorization.removeprefix("Bearer ").split(".")
        header_data=json.loads(urlsafe_b64decode(header+"="*(-len(header)%4)))
        if header_data.get("alg")!="HS256" or header_data.get("typ")!="JWT": raise ValueError()
        signing_input=f"{header}.{payload}"
        expected=urlsafe_b64encode(hmac.new(TOKEN_SECRET.encode(),signing_input.encode(),hashlib.sha256).digest()).decode().rstrip("=")
        if not hmac.compare_digest(signature, expected): raise ValueError()
        data=json.loads(urlsafe_b64decode(payload+"="*(-len(payload)%4)))
        if data["exp"] < time.time(): raise ValueError()
        user=db.get(User,int(data["sub"]))
        if not user: raise ValueError()
        return user
    except Exception as exc: raise HTTPException(401,"Your session has expired. Please sign in again.") from exc
UserDep = Annotated[User, Depends(get_user)]

def freshness(item: FoodItem, today: date | None = None) -> dict:
    today=today or date.today()
    start=item.purchased_on or item.created_at.date()
    days=item.freshness_days
    if item.opened: days=max(1, round(days*0.65))
    if item.location.lower() in ("freezer","freezer · drawer"): days=max(days,90)
    due=start+timedelta(days=days)
    basis="estimated";explanation=f"A general {days}-day freshness window for {item.category.lower()} stored in {item.location.lower()}. Check the package and inspect the food."
    if item.use_by and item.use_by<=due: due=item.use_by;basis="use_by";explanation="Based on the use-by date recorded from the package."
    remaining=(due-today).days
    if item.use_by and item.use_by<today: status_name="use_by_passed"
    elif remaining<=0: status_name="check_now"
    elif remaining<=2: status_name="soon"
    else: status_name="fresh"
    return {"estimate_date":due.isoformat(),"days_remaining":remaining,"status":status_name,"basis":basis,"explanation":explanation}
def item_json(item: FoodItem) -> dict:
    f=freshness(item)
    return {"id":item.id,"name":item.name,"category":item.category,"subcategory":item.subcategory,"dietary_type":item.dietary_type,"quantity":item.quantity,"unit":item.unit,"location":item.location,"purchased_on":item.purchased_on.isoformat() if item.purchased_on else None,"freshness_days":item.freshness_days,"use_by":item.use_by.isoformat() if item.use_by else None,"best_before":item.best_before.isoformat() if item.best_before else None,"price_inr":item.price_inr,"opened":item.opened,"notes":item.notes,"status":item.status,"created_at":item.created_at.isoformat(),"freshness":f}
def item_owned(db: Session, user: User, item_id: int) -> FoodItem:
    item=db.scalar(select(FoodItem).where(FoodItem.id==item_id,FoodItem.household_id==user.household_id))
    if not item: raise HTTPException(404,"That food item was not found in this household.")
    return item
def score_item(item: FoodItem, history: list[FoodEvent]) -> dict:
    f=freshness(item); amount=item.quantity; days=f["days_remaining"]
    recent=[e for e in history if e.event=="wasted" and (datetime.utcnow()-e.created_at).days<120]
    risk=min(95,max(5, round((max(0,5-days)*13)+(min(amount,5)*5)+(min(len(recent),3)*15))))
    label="high" if risk>=65 else "medium" if risk>=35 else "low"
    reasons=[]
    if days<=2: reasons.append("the estimated freshness window is close")
    if amount>=3: reasons.append("there is still a substantial quantity")
    if recent: reasons.append("this household has logged waste recently")
    if not reasons: reasons.append("no urgent freshness or waste signal is recorded")
    return {"item":item_json(item),"risk_score":risk,"risk":label,"reason":"This is a transparent baseline: "+"; ".join(reasons)+".","recommended_action":"Plan a meal or check the food today." if days<=1 else "Use it in the next few days or adjust the next shop."}

app=FastAPI(title="Kitchloop API",version="0.1.0",description="Household food inventory and explainable freshness reminders.")
app.add_middleware(CORSMiddleware,allow_origins=os.getenv("CORS_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(","),allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
if os.getenv("KITCHLOOP_MIGRATING")!="1":
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        food_columns = {column["name"] for column in inspect(connection).get_columns("food_items")}
        if "subcategory" not in food_columns:
            connection.execute(text("ALTER TABLE food_items ADD COLUMN subcategory VARCHAR(60) NOT NULL DEFAULT 'Other'"))
        if "dietary_type" not in food_columns:
            connection.execute(text("ALTER TABLE food_items ADD COLUMN dietary_type VARCHAR(20) NOT NULL DEFAULT 'unspecified'"))
    with SessionLocal() as migration_db:
        legacy_groups = {"Vegetables":("Produce","Vegetables","veg"),"Herbs":("Produce","Herbs","veg"),"Fruit":("Produce","Fruit","veg"),"Dairy":("Dairy & eggs","Dairy","veg"),"Bakery":("Bakery & frozen","Bakery","veg"),"Frozen":("Bakery & frozen","Frozen vegetables","veg"),"Grains":("Pantry","Rice & grains","veg"),"Leftovers":("Leftovers","Leftovers","veg"),"Meat":("Meat & seafood","Meat","non_veg"),"Meat and seafood":("Meat & seafood","Seafood","non_veg")}
        for old in migration_db.scalars(select(FoodItem).where(FoodItem.subcategory=="Other")).all():
            if old.name.casefold()=="eggs": old.category,old.subcategory,old.dietary_type="Dairy & eggs","Eggs","egg"
            elif old.category in legacy_groups: old.category,old.subcategory,old.dietary_type=legacy_groups[old.category]
            elif old.category=="Other": old.subcategory="Other"
        migration_db.commit()

@app.get("/api/health")
def health(): return {"status":"ok","product":"Kitchloop"}

@app.get("/api/taxonomy")
def taxonomy(): return {"food_groups":FOOD_TAXONOMY,"dietary_types":{"veg":"Vegetarian","non_veg":"Non-vegetarian","egg":"Egg","unspecified":"Not specified"}}

@app.post("/api/auth/register",status_code=201)
def register(body:RegisterIn,db:Db):
    email=normalize_email(body.email)
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"An account with this email already exists.")
    household=Household(name=body.household.strip());db.add(household);db.flush()
    user=User(email=email,display_name=body.name.strip(),password_hash=pw_hash(body.password),household_id=household.id);db.add(user);db.commit();db.refresh(user)
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.display_name,"email":user.email,"household":household.name}}

MAX_FAILED_LOGINS = 10
LOGIN_WINDOW = timedelta(minutes=15)

@app.post("/api/auth/login")
def login(body:LoginIn,db:Db):
    email=body.email.strip().lower();email_hash=hashlib.sha256(email.encode()).hexdigest();now=datetime.utcnow()
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<=now-LOGIN_WINDOW));db.commit()
    failures=db.scalars(select(LoginAttempt.created_at).where(LoginAttempt.email_hash==email_hash).order_by(LoginAttempt.created_at.desc()).limit(MAX_FAILED_LOGINS)).all()
    if len(failures)>=MAX_FAILED_LOGINS:
        wait=max(1,int((failures[-1]+LOGIN_WINDOW-now).total_seconds()))
        raise HTTPException(429,f"Too many sign-in attempts. Try again in {-(-wait//60)} min.",headers={"Retry-After":str(wait)})
    # Record the attempt before the slow password check so parallel guesses are counted too.
    db.add(LoginAttempt(email_hash=email_hash,created_at=now));db.commit()
    user=db.scalar(select(User).where(User.email==email))
    if not user or not verify_pw(body.password,user.password_hash): raise HTTPException(401,"Email or password is incorrect.")
    db.execute(delete(LoginAttempt).where(LoginAttempt.email_hash==email_hash));db.commit()
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.display_name,"email":user.email,"household_id":user.household_id}}

@app.get("/api/auth/me")
def me(user:UserDep,db:Db):
    household=db.get(Household,user.household_id)
    return {"id":user.id,"name":user.display_name,"email":user.email,"household":{"id":household.id,"name":household.name},"role":user.role}

@app.patch("/api/household")
def update_household(body:dict,db:Db,user:UserDep):
    if user.role not in {"owner","admin"}: raise HTTPException(403,"Only an owner or household admin can change household settings.")
    name=str(body.get("name","")).strip()
    if not name or len(name)>100: raise HTTPException(422,"Enter a household name between 1 and 100 characters.")
    household=db.get(Household,user.household_id);household.name=name;db.commit()
    return {"id":household.id,"name":household.name}

@app.get("/api/household/members")
def household_members(db:Db,user:UserDep):
    members=db.scalars(select(User).where(User.household_id==user.household_id).order_by(User.created_at)).all()
    invites=db.scalars(select(HouseholdInvite).where(HouseholdInvite.household_id==user.household_id,HouseholdInvite.accepted_at.is_(None),HouseholdInvite.expires_at>datetime.utcnow())).all()
    return {"members":[{"id":m.id,"name":m.display_name,"email":m.email,"role":m.role,"joined_at":m.created_at.isoformat()} for m in members],"pending_invites":[{"id":i.id,"email":i.email,"role":i.role,"expires_at":i.expires_at.isoformat()} for i in invites]}

@app.post("/api/household/invites",status_code=201)
def create_invite(body:InviteIn,db:Db,user:UserDep):
    if user.role not in {"owner","admin"}: raise HTTPException(403,"Only an owner or admin can invite household members.")
    email=normalize_email(body.email)
    if db.scalar(select(User).where(User.email==email,User.household_id==user.household_id)): raise HTTPException(409,"That person is already in this household.")
    token=secrets.token_urlsafe(32);invite=HouseholdInvite(household_id=user.household_id,email=email,role=body.role,token_hash=hashlib.sha256(token.encode()).hexdigest(),expires_at=datetime.utcnow()+timedelta(days=7));db.add(invite);db.commit();db.refresh(invite)
    return {"id":invite.id,"email":email,"role":invite.role,"token":token,"expires_at":invite.expires_at.isoformat(),"note":"Share this invite link securely. It expires in seven days."}

@app.post("/api/household/invites/accept")
def accept_invite(body:AcceptInviteIn,db:Db,user:UserDep):
    fingerprint=hashlib.sha256(body.token.encode()).hexdigest()
    invite=db.scalar(select(HouseholdInvite).where(HouseholdInvite.token_hash==fingerprint))
    if not invite or invite.accepted_at or invite.expires_at<datetime.utcnow(): raise HTTPException(400,"This invitation is invalid or has expired.")
    if invite.email!=user.email: raise HTTPException(403,"Sign in with the email address this invitation was sent to.")
    if not body.leave_current_household:
        members=db.scalar(select(func.count()).select_from(User).where(User.household_id==user.household_id))
        foods=db.scalar(select(func.count()).select_from(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active"))
        if members==1 and foods:
            raise HTTPException(409,{"code":"leaves_food_behind","message":f"You are the only member of your current household. If you join this one, you will lose access to the {foods} food{'' if foods==1 else 's'} recorded there, along with its shopping list and history."})
    user.household_id=invite.household_id;user.role=invite.role;invite.accepted_at=datetime.utcnow();db.commit()
    household=db.get(Household,user.household_id)
    return {"household":{"id":household.id,"name":household.name},"role":user.role}

@app.get("/api/inventory")
def inventory(db:Db,user:UserDep,category:str|None=None,subcategory:str|None=None,dietary_type:str|None=None,search:str|None=None,offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200)):
    stmt=select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")
    if category: stmt=stmt.where(FoodItem.category==category)
    if subcategory: stmt=stmt.where(FoodItem.subcategory==subcategory)
    if dietary_type:
        if dietary_type not in {"veg","non_veg","egg","unspecified"}: raise HTTPException(422,"Choose veg, non_veg, egg, or unspecified.")
        stmt=stmt.where(FoodItem.dietary_type==dietary_type)
    if search: stmt=stmt.where(FoodItem.name.ilike(f"%{search}%"))
    items=db.scalars(stmt.order_by(FoodItem.created_at.desc(),FoodItem.id.desc()).offset(offset).limit(limit)).all()
    return {"items":[item_json(i) for i in items],"offset":offset,"limit":limit}

@app.post("/api/inventory",status_code=201)
def add_food(body:FoodIn,db:Db,user:UserDep):
    days=body.freshness_days or DEFAULT_DAYS.get(body.subcategory,5)
    item=FoodItem(household_id=user.household_id,**body.model_dump(exclude={"freshness_days"}),freshness_days=days)
    db.add(item);db.flush()
    if body.price_inr>0: db.add(PurchaseRecord(household_id=user.household_id,item_name=item.name,quantity=item.quantity,unit=item.unit,price_inr=item.price_inr,purchased_at=body.purchased_on or date.today()))
    db.commit();db.refresh(item);return item_json(item)

@app.patch("/api/inventory/{item_id}")
def update_food(item_id:int,body:FoodIn,db:Db,user:UserDep):
    item=item_owned(db,user,item_id)
    changes=body.model_dump(exclude_unset=True)
    if "freshness_days" in changes and changes["freshness_days"] is None: changes["freshness_days"]=DEFAULT_DAYS.get(body.subcategory,5)
    for key,value in changes.items(): setattr(item,key,value)
    db.commit();db.refresh(item);return item_json(item)

@app.delete("/api/inventory/{item_id}",status_code=204)
def delete_food(item_id:int,db:Db,user:UserDep):
    item=item_owned(db,user,item_id);item.status="deleted";db.commit()

def record_event(item_id:int,kind:str,body:EventIn,db:Session,user:User):
    item=item_owned(db,user,item_id)
    if body.quantity>item.quantity: raise HTTPException(422,f"Only {item.quantity:g} {item.unit} is recorded in the kitchen.")
    ratio=body.quantity/item.quantity if item.quantity else 0
    event=FoodEvent(household_id=user.household_id,item_id=item.id,event=kind,quantity=body.quantity,value_inr=round(item.price_inr*ratio,2),note=body.note)
    # price_inr is the value of what is left, so each rupee is counted in only one outcome.
    db.add(event);item.quantity=round(item.quantity-body.quantity,3);item.price_inr=max(0,round(item.price_inr-event.value_inr,2))
    if item.quantity<=0.00001: item.status="consumed" if kind=="consumed" else "wasted"
    db.commit();db.refresh(item)
    return {"event":kind,"remaining":item.quantity,"item":item_json(item),"recorded_value_inr":event.value_inr}

@app.post("/api/inventory/{item_id}/consume")
def consume(item_id:int,body:EventIn,db:Db,user:UserDep): return record_event(item_id,"consumed",body,db,user)
@app.post("/api/inventory/{item_id}/waste")
def waste(item_id:int,body:EventIn,db:Db,user:UserDep): return record_event(item_id,"wasted",body,db,user)

@app.get("/api/inventory/{item_id}/history")
def item_history(item_id:int,db:Db,user:UserDep):
    item=item_owned(db,user,item_id)
    return {"item":item_json(item),"events":[{"event":e.event,"quantity":e.quantity,"unit":item.unit,"value_inr":e.value_inr,"note":e.note,"created_at":e.created_at.isoformat()} for e in db.scalars(select(FoodEvent).where(FoodEvent.item_id==item.id).order_by(FoodEvent.created_at.desc())).all()]}

@app.get("/api/intelligence/consume-first")
def consume_first(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    return {"items":sorted([item_json(i) for i in items],key=lambda x:x["freshness"]["days_remaining"])}
@app.get("/api/intelligence/waste-risk")
def waste_risk(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id)).all()
    return {"preliminary":len(events)<12,"items":sorted([score_item(i,events) for i in items],key=lambda x:x["risk_score"],reverse=True)}
@app.get("/api/intelligence/purchase-warnings")
def purchase_warnings(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all(); groups={}
    for i in items: groups.setdefault(i.name.casefold(),[]).append(i)
    return {"warnings":[{"name":group[0].name,"quantity":sum(i.quantity for i in group),"unit":group[0].unit,"reason":"Already recorded in your household inventory.","duplicate":len(group)>1} for group in groups.values()]}
@app.get("/api/intelligence/household-report")
def household_report(db:Db,user:UserDep):
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id).order_by(FoodEvent.created_at.desc())).all()
    wasted=[e for e in events if e.event=="wasted"];items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id)).all()
    by_id={i.id:i for i in items};grouped={}
    for event in events:
        item=by_id.get(event.item_id)
        if not item: continue
        row=grouped.setdefault((item.name.casefold(),item.unit),{"name":item.name,"category":item.category,"wasted_quantity":0.0,"consumed_quantity":0.0,"waste_events":0,"consumed_events":0,"wasted_value_inr":0.0,"unit":item.unit})
        if event.event=="wasted": row["wasted_quantity"]+=event.quantity;row["wasted_value_inr"]+=event.value_inr;row["waste_events"]+=1
        elif event.event=="consumed": row["consumed_quantity"]+=event.quantity;row["consumed_events"]+=1
    patterns=[]
    for row in grouped.values():
        total=row["wasted_quantity"]+row["consumed_quantity"]
        if row["waste_events"]>=2 and total>0:
            waste_share=round(row["wasted_quantity"]/total*100)
            patterns.append({"kind":"Repeat waste","title":f"{row['name']} has been discarded more than once.","detail":f"You recorded {row['wasted_quantity']:g} {row['unit']} wasted across {row['waste_events']} entries ({waste_share}% of its recorded outcome quantity).","action":"Consider buying a smaller amount or planning a use for it earlier."})
    category_waste={}
    for row in grouped.values():
        if row["wasted_quantity"]>0: category_waste[row["category"]]=category_waste.get(row["category"],0)+row["wasted_value_inr"]
    if category_waste:
        category,value=max(category_waste.items(),key=lambda pair:pair[1])
        if value>0: patterns.append({"kind":"Recorded waste category","title":f"{category} has the highest recorded waste value.","detail":f"₹{value:,.0f} in recorded waste value is associated with this group.","action":"Use the date filter and food history to review which purchases contributed."})
    preliminary=len(events)<12
    note=f"Based on {len(events)} recorded consumption and waste outcomes. " + ("Patterns are preliminary until more household history is recorded." if preliminary else "These observations summarize recorded household outcomes; they do not predict food safety.")
    return {"preliminary":preliminary,"recorded_events":len(events),"wasted_value_inr":round(sum(e.value_inr for e in wasted),2),"patterns":patterns,"note":note,"inventory_count":sum(i.status=="active" for i in items)}

@app.get("/api/recipes")
def get_recipes(): return {"recipes":RECIPES}
@app.post("/api/recipes/recommend")
def recommend_recipes(db:Db,user:UserDep,meal:str|None=None,maximum_minutes:int|None=Query(None,ge=1,le=240),dietary_preference:Literal["veg","non_veg","egg","any"]="any",exclude:list[str]=Query(default=[])):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    available={ingredient_key(i.name):i for i in items if freshness(i)["status"]!="use_by_passed" and i.status=="active"}
    excluded={key for key in map(ingredient_key,exclude) if key};out=[]
    for recipe in RECIPES:
        if meal and recipe["meal"].casefold()!=meal.casefold():continue
        if maximum_minutes and recipe["time_minutes"]>maximum_minutes:continue
        if dietary_preference=="veg" and recipe.get("dietary_type")!="veg":continue
        if dietary_preference in {"non_veg","egg"} and recipe.get("dietary_type") not in {dietary_preference,"veg"}:continue
        if any(recipe_uses(recipe,key) for key in excluded):continue
        wants=recipe["ingredients"]
        have=[n for n in wants if ingredient_key(n) in available];missing=[n for n in wants if ingredient_key(n) not in available]
        risk_uses=[n for n in have if freshness(available[ingredient_key(n)])["days_remaining"]<=2]
        out.append({**recipe,"available":have,"missing":missing,"uses_first":risk_uses,"match_percent":round(len(have)/max(len(wants),1)*100),"why":recipe["why"]})
    return {"recipes":sorted(out,key=lambda r:(-len(r["uses_first"]),-r["match_percent"],r["time_minutes"]))}

@app.get("/api/shopping-list")
def shopping_list(db:Db,user:UserDep):
    items=db.scalars(select(ShoppingItem).where(ShoppingItem.household_id==user.household_id).order_by(ShoppingItem.created_at)).all()
    return {"items":[{"id":i.id,"name":i.name,"quantity":i.quantity,"unit":i.unit,"checked":i.checked} for i in items]}
@app.post("/api/shopping-list",status_code=201)
def add_shopping(body:ShoppingIn,db:Db,user:UserDep):
    existing=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    same=[x for x in existing if x.name.casefold()==body.name.casefold()]
    same_ids=[x.id for x in same]
    recent_events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.event=="consumed",FoodEvent.created_at>=datetime.utcnow()-timedelta(days=60))).all()
    consumed=sum(e.quantity for e in recent_events if e.item_id in same_ids)
    daily=consumed/60
    coverage_days=round(sum(x.quantity for x in same)/daily,1) if daily>0 else None
    duplicate=bool(same)
    row=ShoppingItem(household_id=user.household_id,name=body.name.strip(),quantity=body.quantity,unit=body.unit);db.add(row);db.commit();db.refresh(row)
    enough=duplicate and (coverage_days is None or coverage_days>=7)
    message=(f"You have {sum(x.quantity for x in same):g} {same[0].unit} recorded."+(f" Recent use suggests about {coverage_days:g} days on hand." if coverage_days is not None else " No consumption history is available yet.") if duplicate else None)
    return {"item":{"id":row.id,"name":row.name,"quantity":row.quantity,"unit":row.unit,"checked":row.checked},"purchase_warning":{"duplicate":duplicate,"sufficient_for_week":enough,"on_hand":sum(x.quantity for x in same),"unit":same[0].unit if same else body.unit,"estimated_days_on_hand":coverage_days,"consumed_in_last_60_days":round(consumed,2),"message":message}}
@app.patch("/api/shopping-list/{item_id}")
def toggle_shopping(item_id:int,db:Db,user:UserDep,checked:bool):
    row=db.scalar(select(ShoppingItem).where(ShoppingItem.id==item_id,ShoppingItem.household_id==user.household_id))
    if not row: raise HTTPException(404,"Shopping-list item not found.")
    row.checked=checked;db.commit();return {"id":row.id,"checked":row.checked}
@app.delete("/api/shopping-list/{item_id}",status_code=204)
def delete_shopping(item_id:int,db:Db,user:UserDep):
    row=db.scalar(select(ShoppingItem).where(ShoppingItem.id==item_id,ShoppingItem.household_id==user.household_id))
    if not row: raise HTTPException(404,"Shopping-list item not found.")
    db.delete(row);db.commit()

@app.post("/api/shopping-list/{item_id}/avoid-purchase",status_code=201)
def avoid_purchase(item_id:int,db:Db,user:UserDep):
    row=db.scalar(select(ShoppingItem).where(ShoppingItem.id==item_id,ShoppingItem.household_id==user.household_id))
    if not row: raise HTTPException(404,"Shopping-list item not found.")
    existing=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    on_hand=[x for x in existing if x.name.casefold()==row.name.casefold()]
    if not on_hand: raise HTTPException(409,"No matching food is currently recorded in this household.")
    typical=next((p.price_inr/p.quantity for p in db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.item_name.ilike(row.name)).order_by(PurchaseRecord.purchased_at.desc())).all() if p.quantity>0),None)
    estimated=round(min(row.quantity,sum(x.quantity for x in on_hand))*(typical or 0),2)
    db.add(PurchaseAvoidance(household_id=user.household_id,name=row.name,quantity=min(row.quantity,sum(x.quantity for x in on_hand)),unit=on_hand[0].unit,estimated_value_inr=estimated));db.commit()
    return {"name":row.name,"quantity":min(row.quantity,sum(x.quantity for x in on_hand)),"unit":on_hand[0].unit,"estimated_value_inr":estimated,"measured_saving":False,"message":"Recorded as a purchase you chose to avoid. Any value shown is based on your latest recorded unit price."}

@app.post("/api/shopping-list/{item_id}/purchase",status_code=201)
def confirm_shopping_purchase(item_id:int,body:PurchaseConfirmIn,db:Db,user:UserDep):
    row=db.scalar(select(ShoppingItem).where(ShoppingItem.id==item_id,ShoppingItem.household_id==user.household_id))
    if not row: raise HTTPException(404,"Shopping-list item not found.")
    existing=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.name.ilike(row.name))).first()
    category,subcategory,diet=(existing.category,existing.subcategory,existing.dietary_type) if existing else ("Other","Other","unspecified")
    item=FoodItem(household_id=user.household_id,name=row.name,category=category,subcategory=subcategory,dietary_type=diet,quantity=row.quantity,unit=row.unit,location=body.location,purchased_on=date.today(),freshness_days=DEFAULT_DAYS.get(subcategory,5),price_inr=body.price_inr)
    db.add(item);db.flush();db.add(PurchaseRecord(household_id=user.household_id,item_name=item.name,quantity=item.quantity,unit=item.unit,price_inr=item.price_inr,purchased_at=date.today()));row.checked=True;db.commit();db.refresh(item)
    return {"item":item_json(item),"purchase":{"name":item.name,"quantity":item.quantity,"unit":item.unit,"price_inr":item.price_inr,"purchased_at":date.today().isoformat()}}

@app.get("/api/purchases")
def purchases(db:Db,user:UserDep,days:int=Query(180,ge=1,le=730),limit:int=Query(100,ge=1,le=300)):
    since=date.today()-timedelta(days=days)
    rows=db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.purchased_at>=since).order_by(PurchaseRecord.purchased_at.desc(),PurchaseRecord.id.desc()).limit(limit)).all()
    return {"items":[{"id":p.id,"name":p.item_name,"quantity":p.quantity,"unit":p.unit,"price_inr":p.price_inr,"purchased_at":p.purchased_at.isoformat(),"receipt_id":p.receipt_id} for p in rows]}

@app.post("/api/receipts/upload",status_code=201)
async def upload_receipt(file:UploadFile=File(...),extracted_text:str=Form(default=""),db:Session=Depends(db_session),user:User=Depends(get_user)):
    raw=await file.read(10*1024*1024+1)
    if len(raw)>10*1024*1024: raise HTTPException(413,"Receipt images must be 10 MB or smaller.")
    valid=(raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG\r\n\x1a\n") or (raw[:4]==b"RIFF" and raw[8:12]==b"WEBP"))
    if not valid: raise HTTPException(415,"Upload a JPG, PNG, or WebP receipt image.")
    text_out=extracted_text.strip()[:30000];ocr_status="ocr_needs_review" if text_out else "manual_review"
    if not text_out:
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".image", delete=False) as temporary:
            path=Path(temporary.name)
            temporary.write(raw)
        try:
            import shutil, subprocess
            tesseract=shutil.which("tesseract")
            if tesseract:
                result=subprocess.run([tesseract,str(path),"stdout"],capture_output=True,text=True,timeout=25,check=False)
                if result.returncode==0 and result.stdout.strip(): text_out=result.stdout[:30000];ocr_status="ocr_needs_review"
        except (OSError,subprocess.TimeoutExpired):
            text_out=""
        finally:
            path.unlink(missing_ok=True)
    row=ReceiptUpload(household_id=user.household_id,uploaded_by=user.id,stored_path="not-retained",original_name=Path(file.filename or "receipt-image").name[:180],ocr_text=text_out,status=ocr_status)
    db.add(row);db.commit();db.refresh(row)
    suggestions=[]
    if text_out:
        seen=set()
        for line in text_out.splitlines():
            match=re.match(r"^\s*(.+?)\s+(?:₹\s*|INR\s*)?([0-9]{1,6}(?:[.,][0-9]{1,2})?)\s*$",line.strip(),re.IGNORECASE)
            if not match: continue
            name=re.sub(r"\s+"," ",match.group(1)).strip(" .:-")
            if len(name)<2 or len(name)>80 or not re.search(r"[A-Za-z]",name) or RECEIPT_NON_ITEM.search(name): continue
            if name.casefold() in seen: continue
            seen.add(name.casefold())
            suggestions.append({"name":name,"quantity":1,"unit":"pieces","price_inr":float(match.group(2).replace(",",".")),"category":"Other","subcategory":"Other","dietary_type":"unspecified","location":"Pantry","confidence":"low","requires_review":True})
    return {"id":row.id,"status":row.status,"ocr_text":row.ocr_text,"suggested_items":suggestions,"message":"OCR suggestions are low-confidence drafts. Check the name, quantity, group, and price before adding anything." if text_out else "No local OCR engine is available. Enter receipt items manually for review; no product details were guessed."}

@app.get("/api/receipts/{receipt_id}")
def receipt_detail(receipt_id:int,db:Db,user:UserDep):
    row=db.scalar(select(ReceiptUpload).where(ReceiptUpload.id==receipt_id,ReceiptUpload.household_id==user.household_id))
    if not row: raise HTTPException(404,"Receipt not found in this household.")
    return {"id":row.id,"original_name":row.original_name,"status":row.status,"ocr_text":row.ocr_text,"created_at":row.created_at.isoformat()}

@app.post("/api/receipts/{receipt_id}/confirm",status_code=201)
def confirm_receipt(receipt_id:int,body:ReceiptConfirmIn,db:Db,user:UserDep):
    receipt=db.scalar(select(ReceiptUpload).where(ReceiptUpload.id==receipt_id,ReceiptUpload.household_id==user.household_id))
    if not receipt: raise HTTPException(404,"Receipt not found in this household.")
    if receipt.status=="confirmed": raise HTTPException(409,"This receipt was already added.")
    for line in body.items:
        if line.category not in FOOD_TAXONOMY or line.subcategory not in FOOD_TAXONOMY[line.category]: raise HTTPException(422,f"Choose a valid food group for {line.name}.")
        item=FoodItem(household_id=user.household_id,name=line.name.strip(),category=line.category,subcategory=line.subcategory,dietary_type=line.dietary_type,quantity=line.quantity,unit=line.unit,location=line.location,purchased_on=body.purchased_on,freshness_days=DEFAULT_DAYS.get(line.subcategory,5),price_inr=line.price_inr)
        db.add(item);db.flush()
        db.add(PurchaseRecord(household_id=user.household_id,receipt_id=receipt.id,item_name=line.name.strip(),quantity=line.quantity,unit=line.unit,price_inr=line.price_inr,purchased_at=body.purchased_on))
    receipt.status="confirmed";db.commit()
    return {"receipt_id":receipt.id,"added_items":len(body.items),"purchased_on":body.purchased_on.isoformat(),"message":"Reviewed receipt items were added to inventory and purchase history."}

@app.get("/api/analytics/overview")
def analytics(db:Db,user:UserDep,days:int=Query(30,ge=1,le=365)):
    since=datetime.utcnow()-timedelta(days=days);events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.created_at>=since)).all()
    active=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    used=[e for e in events if e.event=="consumed"];wasted=[e for e in events if e.event=="wasted"]
    # Grams and pieces cannot be added together, so work out each food's wasted share and average those.
    used_by_item:dict[int,float]={};wasted_by_item:dict[int,float]={}
    for e in used: used_by_item[e.item_id]=used_by_item.get(e.item_id,0)+e.quantity
    for e in wasted: wasted_by_item[e.item_id]=wasted_by_item.get(e.item_id,0)+e.quantity
    shares=[wasted_by_item.get(i,0)/(wasted_by_item.get(i,0)+used_by_item.get(i,0)) for i in used_by_item.keys()|wasted_by_item.keys()]
    loss=sum(e.value_inr for e in wasted)
    avoided=db.scalars(select(PurchaseAvoidance).where(PurchaseAvoidance.household_id==user.household_id,PurchaseAvoidance.created_at>=since)).all()
    purchases_rows=db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.purchased_at>=since.date())).all()
    return {"days":days,"inventory_count":len(active),"inventory_value_inr":round(sum(i.price_inr for i in active),2),"purchased_quantity":round(sum(p.quantity for p in purchases_rows),2),"purchase_spend_inr":round(sum(p.price_inr for p in purchases_rows),2),"consumed_quantity":round(sum(e.quantity for e in used),2),"wasted_quantity":round(sum(e.quantity for e in wasted),2),"waste_percentage":round(sum(shares)/len(shares)*100,1) if shares else None,"foods_purchased":len(purchases_rows),"foods_consumed":len(used_by_item),"foods_wasted":len(wasted_by_item),"recorded_waste_value_inr":round(loss,2),"avoided_purchase_count":len(avoided),"recorded_avoided_purchase_value_inr":round(sum(a.estimated_value_inr for a in avoided),2),"estimated_savings_inr":None,"savings_note":"Waste value uses recorded purchase prices. Avoided-purchase value is an estimate from prior unit prices, not verified savings.","events_recorded":len(events)}

@app.get("/api/analytics/waste-trends")
def waste_trends(db:Db,user:UserDep,days:int=Query(365,ge=30,le=730)):
    since=datetime.utcnow()-timedelta(days=days)
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.created_at>=since).order_by(FoodEvent.created_at)).all()
    grouped:dict[str,dict[str,float]]={};category:dict[str,float]={};age_days=[]
    for event in events:
        key=event.created_at.strftime("%Y-%m")
        bucket=grouped.setdefault(key,{"consumed_quantity":0,"wasted_quantity":0,"wasted_value_inr":0,"consumed_events":0,"waste_events":0})
        if event.event=="consumed": bucket["consumed_quantity"]+=event.quantity;bucket["consumed_events"]+=1
        elif event.event=="wasted":
            bucket["wasted_quantity"]+=event.quantity;bucket["wasted_value_inr"]+=event.value_inr;bucket["waste_events"]+=1
            item=db.get(FoodItem,event.item_id)
            if item: category[item.category]=category.get(item.category,0)+event.value_inr
        item=db.get(FoodItem,event.item_id)
        if item and item.purchased_on: age_days.append(max(0,(event.created_at.date()-item.purchased_on).days))
    cursor=date(since.year,since.month,1);end=date.today();months=[]
    while cursor<=end:
        val=grouped.get(cursor.strftime("%Y-%m"),{"consumed_quantity":0,"wasted_quantity":0,"wasted_value_inr":0,"consumed_events":0,"waste_events":0})
        months.append({"month":cursor.strftime("%Y-%m"),**{k:round(v,2) for k,v in val.items()}})
        cursor=date(cursor.year+1,1,1) if cursor.month==12 else date(cursor.year,cursor.month+1,1)
    return {"days":days,"months":months,"waste_by_category":[{"category":k,"recorded_waste_value_inr":round(v,2)} for k,v in sorted(category.items(),key=lambda pair:pair[1],reverse=True)],"average_days_to_outcome":round(sum(age_days)/len(age_days),1) if age_days else None,"events_recorded":len(events),"preliminary":len(events)<12}

@app.get("/api/notifications")
def notifications(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    known=set(db.scalars(select(AppNotification.fingerprint).where(AppNotification.household_id==user.household_id)).all())
    # Another request may be saving the same reminder right now, so let the database skip duplicates.
    insert=postgresql.insert if db.get_bind().dialect.name=="postgresql" else sqlite.insert
    for item in items:
        f=freshness(item)
        if f["days_remaining"]<=2 or f["status"]=="use_by_passed":
            kind="use_by" if f["status"]=="use_by_passed" else "freshness"
            fp=f"{user.household_id}:{item.id}:{kind}:{f['estimate_date']}"
            if fp not in known:
                title="Use-by date reached" if kind=="use_by" else "Worth checking soon"
                message=f"The use-by date for {item.name} has passed. Do not use this reminder to decide whether food is safe." if kind=="use_by" else f"Check {item.name}; its use-by date is close." if f["basis"]=="use_by" else f"Check {item.name}; its estimated freshness window is ending."
                db.execute(insert(AppNotification).values(household_id=user.household_id,item_id=item.id,kind=kind,title=title,message=message,fingerprint=fp).on_conflict_do_nothing(index_elements=["fingerprint"]))
    db.commit()
    notifications_rows=db.scalars(select(AppNotification).where(AppNotification.household_id==user.household_id,AppNotification.dismissed_at.is_(None)).order_by(AppNotification.created_at.desc()).limit(100)).all()
    return {"items":[{"id":n.id,"item_id":n.item_id,"kind":n.kind,"title":n.title,"message":n.message,"read":bool(n.read_at),"created_at":n.created_at.isoformat()} for n in notifications_rows],"unread_count":sum(1 for n in notifications_rows if not n.read_at)}

@app.patch("/api/notifications/{notification_id}/read")
def read_notification(notification_id:int,db:Db,user:UserDep):
    row=db.scalar(select(AppNotification).where(AppNotification.id==notification_id,AppNotification.household_id==user.household_id))
    if not row: raise HTTPException(404,"Reminder not found.")
    row.read_at=datetime.utcnow();db.commit();return {"id":row.id,"read":True}

@app.delete("/api/notifications/{notification_id}",status_code=204)
def dismiss_notification(notification_id:int,db:Db,user:UserDep):
    row=db.scalar(select(AppNotification).where(AppNotification.id==notification_id,AppNotification.household_id==user.household_id))
    if not row: raise HTTPException(404,"Reminder not found.")
    row.dismissed_at=datetime.utcnow();db.commit()

def seed_demo():
    with SessionLocal() as db:
        u=db.scalar(select(User).where(User.email=="demo@kitchloop.local"))
        if u:
            household_id=u.household_id
        else:
            h=Household(name="Kapoor household");db.add(h);db.flush()
            u=User(email="demo@kitchloop.local",display_name="Arjun Kapoor",password_hash=pw_hash("LoopDemo!2026"),household_id=h.id);db.add(u);db.flush()
            household_id=h.id
        today=date.today()
        sample=[
            ("Baby spinach","Produce","Vegetables","veg",1,"bunch","Fridge · crisper",1,38,3),
            ("Whole milk","Dairy & eggs","Dairy","veg",1,"L","Fridge · door",3,32,6),
            ("Tomatoes","Produce","Vegetables","veg",5,"pieces","Counter",4,40,6),
            ("Coriander","Produce","Herbs","veg",1,"bunch","Fridge · crisper",2,15,3),
            ("Paneer","Dairy & eggs","Dairy","veg",200,"g","Fridge · shelf",5,95,6),
            ("Bananas","Produce","Fruit","veg",4,"pieces","Counter",4,28,6),
            ("Curd","Dairy & eggs","Dairy","veg",400,"g","Fridge · shelf",6,35,6),
            ("Cooked dal","Leftovers","Leftovers","veg",1,"bowl","Fridge · shelf",1,0,2),
            ("Sourdough bread","Bakery & frozen","Bakery","veg",6,"slices","Pantry",3,65,4),
            ("Green peas","Bakery & frozen","Frozen vegetables","veg",300,"g","Freezer",60,55,90),
            ("Red onions","Produce","Vegetables","veg",6,"pieces","Pantry",21,30,14),
            ("Apples","Produce","Fruit","veg",3,"pieces","Fridge · crisper",8,72,10),
            ("Rice","Pantry","Rice & grains","veg",2,"kg","Pantry",30,120,60),
            ("Flour","Pantry","Rice & grains","veg",1,"kg","Pantry",25,60,60),
            ("Eggs","Dairy & eggs","Eggs","egg",6,"pieces","Fridge",8,48,14),
            ("Potatoes","Produce","Vegetables","veg",5,"pieces","Pantry",20,35,21),
            ("Turmeric powder","Pantry","Spices","veg",100,"g","Pantry",120,42,180),
            ("Chicken breast","Meat & seafood","Poultry","non_veg",500,"g","Freezer",21,180,90),
        ]
        for name,cat,subcat,diet,qty,unit,loc,remaining,price,window in sample:
            if db.scalar(select(FoodItem.id).where(FoodItem.household_id==household_id,FoodItem.name==name)): continue
            item=FoodItem(household_id=household_id,name=name,category=cat,subcategory=subcat,dietary_type=diet,quantity=qty,unit=unit,location=loc,purchased_on=today-timedelta(days=max(0,window-remaining)),freshness_days=window,price_inr=price,created_at=datetime.utcnow());db.add(item)
        existing_list={name.casefold() for name in db.scalars(select(ShoppingItem.name).where(ShoppingItem.household_id==household_id)).all()}
        if "oats" not in existing_list: db.add(ShoppingItem(household_id=household_id,name="Oats",quantity=1,unit="pack"))
        if "lemons" not in existing_list: db.add(ShoppingItem(household_id=household_id,name="Lemons",quantity=4,unit="pieces"))
        db.commit()

@app.post("/api/demo/seed")
def seed():
    demo_default = "false" if APP_ENV == "production" else "true"
    if os.getenv("DEMO_MODE", demo_default).lower() != "true": raise HTTPException(404,"Demo seeding is disabled.")
    seed_demo();return {"message":"Demo household is ready.","email":"demo@kitchloop.local","password":"LoopDemo!2026"}

STATIC_ROOT = Path(os.getenv("STATIC_DIR", "/app/static")).resolve()
if STATIC_ROOT.is_dir():
    @app.get("/{requested_path:path}", include_in_schema=False)
    def serve_web_client(requested_path: str):
        """Serve the built client when packaged in the Docker image."""
        if requested_path == "api" or requested_path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        index = STATIC_ROOT / "index.html"
        candidate = (STATIC_ROOT / requested_path).resolve() if requested_path else index
        if candidate != STATIC_ROOT and STATIC_ROOT not in candidate.parents:
            raise HTTPException(404, "Not found.")
        if candidate.is_file():
            return FileResponse(candidate)
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(404, "Web client is not available.")
