"""Kitchloop API: a transparent, local-first household food tracker."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import smtplib
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from statistics import median
import re
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, delete, func, inspect, select, text, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

APP_ENV = os.getenv("APP_ENV", "development").lower()
configured_db_url = os.getenv("DATABASE_URL")
if APP_ENV == "production" and not configured_db_url:
    raise RuntimeError("Set DATABASE_URL to a persistent PostgreSQL database before production startup.")
DB_URL = configured_db_url or "sqlite:///./kitchloop.db"
DB_URL = re.sub(r"^postgres(?:ql)?://", "postgresql+psycopg://", DB_URL)
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
TOKEN_SECRET = os.getenv("TOKEN_SECRET", "local-development-secret-change-before-deploy")
if os.getenv("APP_ENV", "development").lower() == "production" and (len(TOKEN_SECRET) < 32 or TOKEN_SECRET.lower().startswith(("replace", "change", "example"))):
    raise RuntimeError("Set TOKEN_SECRET to a unique random value of at least 32 characters before production startup.")
FOOD_TAXONOMY = {"Produce":["Vegetables","Fruit","Herbs"],"Dairy & eggs":["Dairy","Eggs"],"Meat & seafood":["Poultry","Meat","Seafood"],"Pantry":["Rice & grains","Pulses & lentils","Spices","Oils & condiments","Canned & packaged"],"Bakery & frozen":["Bakery","Frozen vegetables","Frozen meals"],"Leftovers":["Leftovers"],"Other":["Other"]}

# Timestamps are stored in UTC. Calendar days ("today", "bought on") follow the household's
# clock, which is India (UTC+5:30) unless UTC_OFFSET_MINUTES says otherwise.
UTC_OFFSET = timedelta(minutes=int(os.getenv("UTC_OFFSET_MINUTES", "330")))
def utcnow() -> datetime: return datetime.now(timezone.utc).replace(tzinfo=None)
def local_date(moment: datetime) -> date: return (moment+UTC_OFFSET).date()
def local_today() -> date: return local_date(utcnow())
def iso_utc(moment: datetime) -> str: return moment.isoformat()+"Z"

class Base(DeclarativeBase): pass

class Household(Base):
    __tablename__ = "households"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(256))
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class FoodEvent(Base):
    __tablename__ = "food_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("food_items.id"), index=True)
    event: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[float] = mapped_column(Float)
    value_inr: Mapped[float] = mapped_column(Float, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class ShoppingItem(Base):
    __tablename__ = "shopping_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    checked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class HouseholdInvite(Base):
    __tablename__ = "household_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class PurchaseRecord(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    receipt_id: Mapped[int | None] = mapped_column(ForeignKey("receipt_uploads.id"), nullable=True)
    item_name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(30), default="pieces")
    price_inr: Mapped[float] = mapped_column(Float, default=0)
    purchased_at: Mapped[date] = mapped_column(Date, default=local_today)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class ReceiptUpload(Base):
    __tablename__ = "receipt_uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    stored_path: Mapped[str] = mapped_column(String(500))
    original_name: Mapped[str] = mapped_column(String(180))
    ocr_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="needs_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class PurchaseAvoidance(Base):
    __tablename__ = "purchase_avoidances"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    estimated_value_inr: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class LoginAttempt(Base):
    """A try that counts towards a limit: a failed sign-in, a sign-up or a password reset.

    Kept in the database so the limit holds across serverless instances. email_hash is a hash of what is
    being limited, which for sign-ups is the visitor's address, so neither is stored as written."""
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

class StockCheck(Base):
    """Someone said they still have a food the app thought was running low, or do not want it yet."""
    __tablename__ = "stock_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    food_key: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
FoodName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
UnitName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
PlaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Quantity = Annotated[float, Field(gt=0, le=1_000_000, allow_inf_nan=False)]
Price = Annotated[float, Field(ge=0, le=100_000_000, allow_inf_nan=False)]
CalendarDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))]
DietaryType = Literal["veg", "non_veg", "egg", "unspecified"]

class RegisterIn(BaseModel):
    name: PersonName
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=200)
    household: PersonName = "My household"

class ForgotIn(BaseModel): email: str = Field(max_length=254)
class ResetIn(BaseModel): token: str = Field(min_length=20, max_length=300); password: str = Field(min_length=10, max_length=200)
class LoginIn(BaseModel): email: str = Field(max_length=254); password: str = Field(max_length=200)
class HouseholdIn(BaseModel): name: PersonName
class FoodIn(BaseModel):
    name: FoodName
    category: str = "Other"
    subcategory: str = "Other"
    dietary_type: DietaryType = "unspecified"
    quantity: Quantity
    unit: UnitName = "pieces"
    location: PlaceName = "Fridge"
    purchased_on: CalendarDate | None = None
    freshness_days: int | None = Field(default=None, ge=1, le=365)
    use_by: CalendarDate | None = None
    best_before: CalendarDate | None = None
    price_inr: Price = 0
    opened: bool = False
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def check_category_pair(self):
        if self.category not in FOOD_TAXONOMY or self.subcategory not in FOOD_TAXONOMY[self.category]:
            raise ValueError("Choose a subcategory from the selected food group.")
        return self
class StillHaveIn(BaseModel):
    name:FoodName
class EventIn(BaseModel): quantity: Quantity; note: str = Field(default="", max_length=2000)
class ShoppingIn(BaseModel): name: FoodName; quantity: Quantity = 1; unit: UnitName = "pieces"
class PurchaseConfirmIn(BaseModel):
    """The food details are only suggestions, used when this household has not recorded the food before."""
    price_inr: Price = 0
    category: str = "Other"
    subcategory: str = "Other"
    dietary_type: DietaryType = "unspecified"
    location: PlaceName = "Pantry"

    @model_validator(mode="after")
    def check_category_pair(self):
        if self.subcategory not in FOOD_TAXONOMY.get(self.category,[]): raise ValueError("Choose a subcategory from the selected food group.")
        return self
class InviteIn(BaseModel): email: str = Field(min_length=3, max_length=254); role: Literal["member", "admin"] = "member"
class AcceptInviteIn(BaseModel): token: str = Field(min_length=20, max_length=200); leave_current_household: bool = False
class UsedIn(BaseModel): name: FoodName; quantity: Quantity; unit: UnitName
class CookedIn(BaseModel): recipe: str = Field(max_length=120); used: list[UsedIn] = Field(default=[], max_length=30); leftover_portions: int = Field(default=0, ge=0, le=12)
class UndoCookedIn(BaseModel): event_ids: list[int] = Field(min_length=1, max_length=500); leftovers_id: int | None = None
class ReceiptLineIn(BaseModel): name: FoodName; quantity: Quantity = 1; unit: UnitName = "pieces"; price_inr: Price = 0; category: str = "Other"; subcategory: str = "Other"; dietary_type: DietaryType = "unspecified"; location: PlaceName = "Pantry"
class ReceiptConfirmIn(BaseModel): purchased_on: CalendarDate = Field(default_factory=local_today); items: list[ReceiptLineIn] = Field(min_length=1, max_length=100)

DEFAULT_DAYS = {"Fruit": 6, "Fruits": 6, "Vegetables": 5, "Herbs": 3, "Dairy": 6, "Meat": 2, "Seafood": 2, "Poultry": 2, "Eggs": 14, "Bakery": 4, "Leftovers": 2, "Frozen vegetables": 90, "Rice & grains": 60, "Pulses & lentils": 60, "Spices": 180, "Oils & condiments": 120, "Canned & packaged": 180, "Frozen meals": 90, "Other": 5}
RECIPES = [
 {"name":"Spinach & paneer bhurji","time_minutes":20,"meal":"Dinner","dietary_type":"veg","ingredients":["Baby spinach","Paneer","Tomatoes","Coriander"],"instructions":["Wash and roughly chop the spinach and tomatoes.","Warm a little oil, soften the tomatoes, then fold in crumbled paneer.","Add spinach and cook until just wilted. Finish with coriander."],"why":"Uses greens and dairy already in the kitchen."},
 {"name":"Green chutney toast","time_minutes":12,"meal":"Lunch","dietary_type":"veg","ingredients":["Coriander","Sourdough bread","Curd"],"instructions":["Blend coriander with a spoon of curd and a pinch of salt.","Toast the bread until crisp.","Spread with chutney and serve with a little curd."],"why":"A quick use for fresh herbs and bread."},
 {"name":"Tomato dal","time_minutes":30,"meal":"Dinner","dietary_type":"veg","ingredients":["Tomatoes","Cooked dal","Coriander"],"instructions":["Warm the cooked dal with a splash of water.","Add chopped tomatoes and simmer until soft.","Season to taste and top with coriander."],"why":"Gives leftover dal and ripe tomatoes a second life."},
 {"name":"Banana lassi","time_minutes":5,"meal":"Breakfast","dietary_type":"veg","ingredients":["Bananas","Curd"],"instructions":["Blend banana with curd and a little cold water.","Adjust thickness and serve chilled."],"why":"Uses fruit and curd already on hand."},
 {"name":"Quick chicken and tomato skillet","time_minutes":25,"meal":"Dinner","dietary_type":"non_veg","ingredients":["Chicken breast","Tomatoes","Coriander"],"instructions":["Cut chicken into even pieces and cook through in a hot pan.","Add chopped tomatoes and simmer until soft.","Finish with coriander. Check the chicken is fully cooked before serving."],"why":"Uses household poultry alongside ripe produce."},
 {"name":"Egg and greens toast","time_minutes":15,"meal":"Breakfast","dietary_type":"egg","ingredients":["Eggs","Baby spinach","Sourdough bread"],"instructions":["Wilt the spinach in a pan.","Cook the egg to your preference, following safe handling guidance.","Serve over toasted bread with the greens."],"why":"Combines breakfast staples already on hand."},
 {"name":"Vegetable fried rice","time_minutes":20,"meal":"Dinner","dietary_type":"veg","ingredients":["Rice","Green peas","Carrots","Red onions"],"instructions":["Cook the rice, drain it well and let it steam dry for a few minutes.","Fry the chopped onion and carrot in a little oil over a high heat until they start to colour.","Add the peas and rice and keep it moving for three minutes. Season and serve at once."],"why":"Turns a few odds and ends into a full meal."},
 {"name":"Onion and tomato omelette","time_minutes":10,"meal":"Breakfast","dietary_type":"egg","ingredients":["Eggs","Red onions","Tomatoes"],"instructions":["Beat the eggs with a pinch of salt.","Soften the chopped onion in a little oil, then add the tomato for a minute.","Pour in the eggs, cook until set, and fold."],"why":"A quick way to use half an onion and a soft tomato."},
 {"name":"Apple porridge","time_minutes":10,"meal":"Breakfast","dietary_type":"veg","ingredients":["Oats","Whole milk","Apples"],"instructions":["Simmer the oats in the milk, stirring, until thick.","Grate or chop the apple and stir most of it in.","Top with the rest of the apple."],"why":"Uses up milk and apples that have gone a little soft."},
 {"name":"Banana pancakes","time_minutes":20,"meal":"Breakfast","dietary_type":"egg","ingredients":["Bananas","Eggs","Flour","Whole milk"],"instructions":["Mash the bananas, then beat in the eggs and milk.","Stir in the flour until just mixed.","Fry spoonfuls in a lightly oiled pan until bubbles form, then turn and cook through."],"why":"The riper the bananas, the better these taste."},
 {"name":"French toast","time_minutes":15,"meal":"Breakfast","dietary_type":"egg","ingredients":["Sourdough bread","Eggs","Whole milk"],"instructions":["Beat the eggs with the milk.","Soak the bread for a minute on each side.","Fry in a little butter or oil until golden and cooked through."],"why":"Best with bread that is a day or two old."},
 {"name":"Grilled cheese sandwich","time_minutes":10,"meal":"Lunch","dietary_type":"veg","ingredients":["Sourdough bread","Cheese"],"instructions":["Lay the cheese between slices of bread and butter the outside.","Fry over a medium heat, pressing down gently.","Turn once golden and cook until the cheese has melted."],"why":"Uses the end of a loaf and a small piece of cheese."},
 {"name":"Tomato soup","time_minutes":30,"meal":"Lunch","dietary_type":"veg","ingredients":["Tomatoes","Red onions","Garlic"],"instructions":["Soften the chopped onion and garlic in a little oil.","Add the chopped tomatoes and a cup of water and simmer for 20 minutes.","Blend until smooth and season to taste."],"why":"The best use for tomatoes that are too soft to slice."},
 {"name":"Tomato pasta","time_minutes":25,"meal":"Dinner","dietary_type":"veg","ingredients":["Pasta","Tomatoes","Garlic"],"instructions":["Boil the pasta in salted water and keep a cup of the water.","Warm sliced garlic in oil, add the chopped tomatoes and cook until they break down.","Toss with the pasta and a splash of its water."],"why":"A cupboard dinner that needs only a few ripe tomatoes."},
 {"name":"Potato and pea curry","time_minutes":35,"meal":"Dinner","dietary_type":"veg","ingredients":["Potatoes","Green peas","Tomatoes","Red onions"],"instructions":["Fry the chopped onion with your usual spices until golden.","Add the chopped tomatoes and cook until soft, then stir in the diced potatoes.","Cover with water and simmer until the potatoes are tender. Add the peas for the last five minutes."],"why":"Filling, and it keeps well for the next day."},
 {"name":"Roast potatoes and carrots","time_minutes":45,"meal":"Dinner","dietary_type":"veg","ingredients":["Potatoes","Carrots","Garlic"],"instructions":["Heat the oven to 200°C and cut everything into even chunks.","Toss with oil, salt and the unpeeled garlic on a wide tray.","Roast for 35 minutes, turning once, until crisp at the edges."],"why":"One tray that clears out the vegetable drawer."},
 {"name":"Chicken curry","time_minutes":40,"meal":"Dinner","dietary_type":"non_veg","ingredients":["Chicken breast","Red onions","Tomatoes","Garlic"],"instructions":["Fry the sliced onion slowly until golden, then add the garlic and your usual spices.","Add the chopped tomatoes and cook down to a thick sauce.","Add the chicken in even pieces with a splash of water and simmer until it is cooked through."],"why":"Makes good leftovers, so it is worth cooking extra."},
 {"name":"Lemon baked fish","time_minutes":25,"meal":"Dinner","dietary_type":"non_veg","ingredients":["Fish","Lemons","Potatoes"],"instructions":["Heat the oven to 200°C and boil the sliced potatoes for ten minutes.","Lay the fish on the potatoes with lemon slices, oil and salt.","Bake for about 12 minutes, until the fish is opaque and flakes easily."],"why":"Fish keeps only a day or two, and this needs very little work."},
 {"name":"Chickpea salad","time_minutes":10,"meal":"Lunch","dietary_type":"veg","ingredients":["Chickpeas","Cucumbers","Tomatoes","Lemons"],"instructions":["Rinse and drain cooked or canned chickpeas.","Chop the cucumber and tomatoes and mix everything together.","Dress with lemon juice, oil and salt."],"why":"No cooking, and good for a packed lunch."},
 {"name":"Cucumber yogurt salad","time_minutes":10,"meal":"Lunch","dietary_type":"veg","ingredients":["Cucumbers","Curd"],"instructions":["Grate or finely chop the cucumber and squeeze out the water.","Stir into the yogurt with a pinch of salt.","Chill until you are ready to eat."],"why":"A cool side dish that uses up an open tub of yogurt."},
]

# Rough amounts for one person, in each unit people are likely to have recorded. Only a starting point to correct.
PER_PERSON = {
    "Spinach & paneer bhurji": {"Baby spinach":{"bunch":.5,"g":100},"Paneer":{"g":100},"Tomatoes":{"pieces":1,"g":100},"Coriander":{"bunch":.125,"g":5}},
    "Green chutney toast": {"Coriander":{"bunch":.25,"g":25},"Sourdough bread":{"slices":2,"g":80},"Curd":{"g":30,"ml":30}},
    "Tomato dal": {"Tomatoes":{"pieces":1,"g":100},"Cooked dal":{"bowl":.5,"portion":1,"g":200},"Coriander":{"bunch":.125,"g":5}},
    "Banana lassi": {"Bananas":{"pieces":1,"g":120},"Curd":{"g":120,"ml":120}},
    "Quick chicken and tomato skillet": {"Chicken breast":{"g":150},"Tomatoes":{"pieces":1,"g":100},"Coriander":{"bunch":.125,"g":5}},
    "Egg and greens toast": {"Eggs":{"pieces":2},"Baby spinach":{"bunch":.25,"g":50},"Sourdough bread":{"slices":2,"g":80}},
    "Vegetable fried rice": {"Rice":{"g":75},"Green peas":{"g":50},"Carrots":{"pieces":.5,"g":40},"Red onions":{"pieces":.5,"g":50}},
    "Onion and tomato omelette": {"Eggs":{"pieces":2},"Red onions":{"pieces":.25,"g":25},"Tomatoes":{"pieces":.5,"g":50}},
    "Apple porridge": {"Oats":{"g":50},"Whole milk":{"ml":250},"Apples":{"pieces":.5,"g":80}},
    "Banana pancakes": {"Bananas":{"pieces":1,"g":120},"Eggs":{"pieces":1},"Flour":{"g":60},"Whole milk":{"ml":75}},
    "French toast": {"Sourdough bread":{"slices":2,"g":80},"Eggs":{"pieces":1},"Whole milk":{"ml":60}},
    "Grilled cheese sandwich": {"Sourdough bread":{"slices":2,"g":80},"Cheese":{"g":50,"slices":2}},
    "Tomato soup": {"Tomatoes":{"pieces":3,"g":300},"Red onions":{"pieces":.5,"g":50},"Garlic":{"cloves":1,"g":4}},
    "Tomato pasta": {"Pasta":{"g":90},"Tomatoes":{"pieces":2,"g":200},"Garlic":{"cloves":1,"g":4}},
    "Potato and pea curry": {"Potatoes":{"pieces":2,"g":200},"Green peas":{"g":60},"Tomatoes":{"pieces":1,"g":100},"Red onions":{"pieces":.5,"g":50}},
    "Roast potatoes and carrots": {"Potatoes":{"pieces":2,"g":250},"Carrots":{"pieces":1,"g":80},"Garlic":{"cloves":1,"g":4}},
    "Chicken curry": {"Chicken breast":{"g":150},"Red onions":{"pieces":.5,"g":50},"Tomatoes":{"pieces":1,"g":100},"Garlic":{"cloves":2,"g":8}},
    "Lemon baked fish": {"Fish":{"g":150,"pieces":1},"Lemons":{"pieces":.5},"Potatoes":{"pieces":2,"g":200}},
    "Chickpea salad": {"Chickpeas":{"g":120,"cans":.5},"Cucumbers":{"pieces":.5,"g":100},"Tomatoes":{"pieces":1,"g":100},"Lemons":{"pieces":.5}},
    "Cucumber yogurt salad": {"Cucumbers":{"pieces":1,"g":200},"Curd":{"g":120,"ml":120}},
}

RECEIPT_NON_ITEM = re.compile(r"\b(?:(?:sub)?totals?|tax(?:es|able)?|[a-z]{0,2}gst(?:in)?|discounts?|cash(?:back|ier)?|change|balance|amount|thank you|card|visa|mastercard|upi|till|invoice|bill no|(?:date\W*)?\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b", re.IGNORECASE)

def singular(word: str) -> str:
    if len(word)<4 or word.endswith(("ss","us")): return word
    if word.endswith("ies"): return word[:-3]+"y"
    if word.endswith(("oes","ses","xes","ches","shes")): return word[:-2]
    return word[:-1] if word.endswith("s") else word
def ingredient_key(name: str) -> str:
    """Compare food names without caring about case, punctuation, or plurals."""
    return " ".join(singular(word) for word in re.findall(r"\w+",name.casefold()))
# Different names for a food that cook the same way, so "Milk" counts for a recipe that lists whole milk.
COOKS_AS = {
    "milk":["whole milk","toned milk","skimmed milk","semi skimmed milk","full cream milk","fresh milk"],"curd":["yogurt","yoghurt","plain yogurt","natural yogurt","greek yogurt","dahi"],
    "onion":["red onion","white onion","brown onion","yellow onion"],"potato":["baby potato","new potato"],"tomato":["cherry tomato","plum tomato","vine tomato"],
    "spinach":["baby spinach","palak"],"coriander":["cilantro","fresh coriander","coriander leaves","coriander leaf"],"pea":["green pea","frozen pea","garden pea"],
    "bread":["sourdough bread","sourdough","white bread","brown bread","wholemeal bread","whole wheat bread","sliced bread"],"rice":["basmati rice","white rice","long grain rice","jasmine rice"],
    "flour":["plain flour","all purpose flour","wheat flour","maida"],"oat":["rolled oat","porridge oat"],"cheese":["cheddar","cheddar cheese","mozzarella"],
    "pasta":["spaghetti","penne","fusilli"],"chicken breast":["chicken","chicken breast fillet","boneless chicken"],"fish":["salmon","salmon fillet","fish fillet","cod","cod fillet","white fish"],
    "chickpea":["canned chickpea","cooked chickpea","tinned chickpea"],"egg":["free range egg"],
}
COOKING_NAMES = {other:food for food,others in COOKS_AS.items() for other in others}
def cooking_key(name: str) -> str:
    key=ingredient_key(name)
    return COOKING_NAMES.get(key,key)
def recipe_uses(recipe: dict, skipped: str) -> bool:
    """Err towards hiding a recipe: people use this filter for allergies."""
    text_key=f" {ingredient_key(' '.join([recipe['name'],*recipe['ingredients'],*recipe['instructions']]))} "
    return f" {skipped} " in text_key or any(f" {ingredient_key(name)} " in f" {skipped} " or cooking_key(name)==cooking_key(skipped) for name in recipe["ingredients"])

UNIT_SCALE = {"g":("weight",1),"kg":("weight",1000),"ml":("volume",1),"l":("volume",1000)}
def unit_family(unit: str) -> tuple[str, float]:
    key=unit.strip().casefold()
    return UNIT_SCALE.get(key,(singular(key),1))
def convert(quantity: float, unit: str, target: str) -> float | None:
    """Return the quantity in the target unit, or None when the two cannot be compared (grams and pieces)."""
    (family,scale),(target_family,target_scale)=unit_family(unit),unit_family(target)
    return quantity*scale/target_scale if family==target_family else None
def total_in(rows, unit: str) -> float: return round(sum(convert(row.quantity,row.unit,unit) or 0 for row in rows),3)
def describe_amounts(rows) -> str:
    units={}
    for row in rows: units.setdefault(unit_family(row.unit)[0],row.unit)
    return " and ".join(f"{total_in(rows,unit):g} {unit}" for unit in units.values())
def portions(quantity: float, unit: str) -> float:
    """Rough number of servings, so 200 g is not treated as 200 of something."""
    family,scale=unit_family(unit)
    return quantity*scale/250 if family in {"weight","volume"} else quantity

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
UNKNOWN_USER_HASH = pw_hash(secrets.token_hex(16))
def verify_pw(password: str, saved: str) -> bool:
    try:
        salt_hex, _ = saved.split("$", 1)
        return hmac.compare_digest(pw_hash(password, bytes.fromhex(salt_hex)), saved)
    except (ValueError, TypeError): return False
def password_mark(user: User) -> str:
    """Changes with the password, so sessions opened with the old one stop working."""
    return hmac.new(TOKEN_SECRET.encode(),f"session|{user.password_hash}".encode(),hashlib.sha256).hexdigest()[:24]
def token_for(user: User) -> str:
    header=urlsafe_b64encode(json.dumps({"alg":"HS256","typ":"JWT"},separators=(",",":")).encode()).decode().rstrip("=")
    payload=urlsafe_b64encode(json.dumps({"sub":str(user.id),"exp":int(time.time())+86400,"pwd":password_mark(user)},separators=(",",":")).encode()).decode().rstrip("=")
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
        if not user or not hmac.compare_digest(str(data.get("pwd","")),password_mark(user)): raise ValueError()
        return user
    except Exception as exc: raise HTTPException(401,"Your session has expired. Please sign in again.") from exc
UserDep = Annotated[User, Depends(get_user)]

def freshness(item: FoodItem, today: date | None = None) -> dict:
    today=today or local_today()
    start=item.purchased_on or local_date(item.created_at)
    days=item.freshness_days
    if item.opened: days=max(1, round(days*0.65))
    if item.location.lower().startswith("freezer"): days=max(days,90)
    due=start+timedelta(days=days)
    basis="estimated";explanation=f"A general {days}-day freshness window for {item.category.lower()} stored in {item.location.lower()}. Check the package and inspect the food."
    if item.best_before and item.best_before<due: due=item.best_before;basis="best_before";explanation="Based on the best-before date recorded from the package. This is about quality; inspect the food."
    if item.use_by and item.use_by<=due: due=item.use_by;basis="use_by";explanation="Based on the use-by date recorded from the package."
    remaining=(due-today).days
    if item.use_by and item.use_by<today: status_name="use_by_passed"
    elif remaining<=0: status_name="check_now"
    elif remaining<=2: status_name="soon"
    else: status_name="fresh"
    return {"estimate_date":due.isoformat(),"days_remaining":remaining,"status":status_name,"basis":basis,"explanation":explanation}
def item_json(item: FoodItem) -> dict:
    f=freshness(item)
    return {"id":item.id,"name":item.name,"category":item.category,"subcategory":item.subcategory,"dietary_type":item.dietary_type,"quantity":item.quantity,"unit":item.unit,"location":item.location,"purchased_on":item.purchased_on.isoformat() if item.purchased_on else None,"freshness_days":item.freshness_days,"use_by":item.use_by.isoformat() if item.use_by else None,"best_before":item.best_before.isoformat() if item.best_before else None,"price_inr":item.price_inr,"opened":item.opened,"notes":item.notes,"status":item.status,"created_at":iso_utc(item.created_at),"freshness":f}
def item_owned(db: Session, user: User, item_id: int) -> FoodItem:
    item=db.scalar(select(FoodItem).where(FoodItem.id==item_id,FoodItem.household_id==user.household_id))
    if not item: raise HTTPException(404,"That food item was not found in this household.")
    return item
def item_on_hand(db: Session, user: User, item_id: int) -> FoodItem:
    """Lock the row (on PostgreSQL) so two people recording use at once cannot overwrite each other."""
    item=db.scalar(select(FoodItem).where(FoodItem.id==item_id,FoodItem.household_id==user.household_id).with_for_update())
    if not item: raise HTTPException(404,"That food item was not found in this household.")
    if item.status!="active": raise HTTPException(409,f"{item.name} is no longer in your kitchen. Refresh to see the latest list.")
    return item
def same_food(db: Session, user: User, name: str) -> list[FoodItem]:
    """Every record of this food that was not removed, newest first, including finished ones."""
    rows=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status!="deleted").order_by(FoodItem.id.desc())).all()
    return [row for row in rows if ingredient_key(row.name)==ingredient_key(name)]
def score_item(item: FoodItem, history: list[FoodEvent]) -> dict:
    """How likely this food is to be thrown away. History is what was recorded against the same kind of food."""
    f=freshness(item); amount=portions(item.quantity,item.unit); days=f["days_remaining"]
    recent=[e for e in history if e.event=="wasted" and (utcnow()-e.created_at).days<120]
    risk=min(95,max(5, round((max(0,5-days)*13)+(min(amount,5)*5)+(min(len(recent),3)*15))))
    label="high" if risk>=65 else "medium" if risk>=35 else "low"
    reasons=[]
    if days<=2: reasons.append("it is close to its freshness estimate")
    if amount>=3: reasons.append("there is a lot left")
    if recent: reasons.append("you threw some away recently")
    if not reasons: reasons.append("nothing recorded suggests a problem")
    return {"item":item_json(item),"risk_score":risk,"risk":label,"reason":(", and ".join(reasons)).capitalize()+".","recommended_action":"Plan a meal or check the food today." if days<=1 else "Use it in the next few days or adjust the next shop."}

app=FastAPI(title="Kitchloop API",version="0.1.0",description="Household food inventory and explainable freshness reminders.",docs_url="/api/docs",redoc_url=None,openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware,allow_origins=os.getenv("CORS_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(","),allow_credentials=True,allow_methods=["*"],allow_headers=["*"])

@app.exception_handler(RequestValidationError)
def explain_invalid_request(_request, exc: RequestValidationError):
    """Leave out the rejected value: repeating it could echo a password, and Infinity is not valid JSON."""
    return JSONResponse({"detail":[{"loc":list(e["loc"]),"msg":e["msg"].removeprefix("Value error, "),"type":e["type"]} for e in exc.errors()]},422)

if os.getenv("KITCHLOOP_MIGRATING")!="1":
    with engine.begin() as connection:
        # Serverless instances can start together; let one finish creating tables before the next looks.
        if connection.dialect.name=="postgresql": connection.execute(text("SELECT pg_advisory_xact_lock(5482466)"))
        Base.metadata.create_all(connection)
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

def tries_key(value: str) -> str: return hashlib.sha256(value.encode()).hexdigest()
def count_try(db: Session, key: str, most: int, window: timedelta, wording: str) -> None:
    """Allow a set number of tries in a window, then ask the person to wait."""
    now=utcnow();key=tries_key(key)
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<=now-KEEP_TRIES))
    recent=db.scalars(select(LoginAttempt.created_at).where(LoginAttempt.email_hash==key,LoginAttempt.created_at>now-window).order_by(LoginAttempt.created_at.desc()).limit(most)).all()
    if len(recent)>=most:
        db.commit();wait=max(1,int((recent[-1]+window-now).total_seconds()))
        raise HTTPException(429,f"{wording} Try again in {-(-wait//60)} min.",headers={"Retry-After":str(wait)})
    # Record the try before any slow work so parallel ones are counted too.
    db.add(LoginAttempt(email_hash=key,created_at=now));db.commit()

# Behind a host's proxy every visitor shares the proxy's address. Name the header the host itself sets;
# X-Forwarded-For is not safe for this, because a visitor can send their own.
CLIENT_IP_HEADER = os.getenv("CLIENT_IP_HEADER") or ("x-real-ip" if os.getenv("VERCEL") else "")
def visitor(request: Request) -> str:
    named=request.headers.get(CLIENT_IP_HEADER,"").strip() if CLIENT_IP_HEADER else ""
    return named or (request.client.host if request.client else "unknown")
KEEP_TRIES = timedelta(hours=1)
# Homes, offices and phone networks share an address, so this leaves room for several real people.
MAX_SIGNUPS = 10
MAX_RESETS = 3

@app.post("/api/auth/register",status_code=201)
def register(body:RegisterIn,request:Request,db:Db):
    email=normalize_email(body.email)
    count_try(db,f"signup|{visitor(request)}",MAX_SIGNUPS,timedelta(hours=1),"Too many new accounts from this connection.")
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"An account with this email already exists.")
    household=Household(name=body.household);db.add(household);db.flush()
    user=User(email=email,display_name=body.name,password_hash=pw_hash(body.password),household_id=household.id);db.add(user)
    try: db.commit()
    except IntegrityError as exc: raise HTTPException(409,"An account with this email already exists.") from exc
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.display_name,"email":user.email,"household":household.name}}

MAX_FAILED_LOGINS = 10
LOGIN_WINDOW = timedelta(minutes=15)

@app.post("/api/auth/login")
def login(body:LoginIn,db:Db):
    email=body.email.strip().lower();email_hash=hashlib.sha256(email.encode()).hexdigest();now=utcnow()
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<=now-KEEP_TRIES));db.commit()
    failures=db.scalars(select(LoginAttempt.created_at).where(LoginAttempt.email_hash==email_hash,LoginAttempt.created_at>now-LOGIN_WINDOW).order_by(LoginAttempt.created_at.desc()).limit(MAX_FAILED_LOGINS)).all()
    if len(failures)>=MAX_FAILED_LOGINS:
        wait=max(1,int((failures[-1]+LOGIN_WINDOW-now).total_seconds()))
        raise HTTPException(429,f"Too many sign-in attempts. Try again in {-(-wait//60)} min.",headers={"Retry-After":str(wait)})
    # Record the attempt before the slow password check so parallel guesses are counted too.
    db.add(LoginAttempt(email_hash=email_hash,created_at=now));db.commit()
    user=db.scalar(select(User).where(User.email==email))
    # Check a password either way, so response time does not reveal which emails have accounts.
    password_ok=verify_pw(body.password,user.password_hash if user else UNKNOWN_USER_HASH)
    if not user or not password_ok: raise HTTPException(401,"Email or password is incorrect.")
    db.execute(delete(LoginAttempt).where(LoginAttempt.email_hash==email_hash));db.commit()
    return {"access_token":token_for(user),"token_type":"bearer","user":{"id":user.id,"name":user.display_name,"email":user.email,"household_id":user.household_id}}

RESET_LASTS = timedelta(hours=1)
APP_URL = os.getenv("APP_URL","" if APP_ENV=="production" else "http://127.0.0.1:5173").rstrip("/")
def reset_signature(user: User, expires: int) -> str:
    # The current password is part of the signature, so a link stops working as soon as it has been used.
    return hmac.new(TOKEN_SECRET.encode(),f"reset|{user.id}|{expires}|{user.password_hash}".encode(),hashlib.sha256).hexdigest()
def reset_link(user: User) -> str:
    expires=int(time.time()+RESET_LASTS.total_seconds())
    # After the # so the browser never sends it to a server, where it could end up in a log.
    return f"{APP_URL}/#reset={user.id}.{expires}.{reset_signature(user,expires)}"
def can_send_email() -> bool: return bool(os.getenv("SMTP_HOST") and os.getenv("MAIL_FROM") and APP_URL)
def send_reset_email(to: str, name: str, link: str) -> None:
    message=EmailMessage();message["Subject"]="Choose a new Kitchloop password";message["From"]=os.environ["MAIL_FROM"];message["To"]=to
    message.set_content(f"Hello {name},\n\nUse this link to choose a new password. It works once, for the next hour:\n\n{link}\n\nIf you did not ask for this, ignore this email. Your password has not changed.\n")
    host=os.environ["SMTP_HOST"];port=int(os.getenv("SMTP_PORT","587"))
    try:
        with (smtplib.SMTP_SSL if port==465 else smtplib.SMTP)(host,port,timeout=15) as server:
            if port!=465: server.starttls()
            if os.getenv("SMTP_USER"): server.login(os.environ["SMTP_USER"],os.getenv("SMTP_PASSWORD",""))
            server.send_message(message)
    except (OSError,smtplib.SMTPException) as exc: logging.getLogger("uvicorn.error").error("Password reset email was not sent: %s",type(exc).__name__)

@app.post("/api/auth/forgot-password",status_code=202)
def forgot_password(body:ForgotIn,request:Request,tasks:BackgroundTasks,db:Db):
    email=normalize_email(body.email)
    if APP_ENV=="production" and not can_send_email(): raise HTTPException(503,"Password reset is not set up on this site yet. Contact the person who runs it.")
    count_try(db,f"reset-from|{visitor(request)}",MAX_SIGNUPS,timedelta(hours=1),"Too many reset requests from this connection.")
    count_try(db,f"reset|{email}",MAX_RESETS,timedelta(hours=1),"Too many reset requests for this email.")
    user=db.scalar(select(User).where(User.email==email))
    if user and can_send_email(): tasks.add_task(send_reset_email,user.email,user.display_name,reset_link(user))
    elif user: logging.getLogger("uvicorn.error").warning("No email is set up, so here is the reset link: %s",reset_link(user))
    # The same reply either way, so this cannot be used to find out who has an account.
    return {"message":"If that email has an account, a reset link is on its way. It works for one hour."}

@app.post("/api/auth/reset-password")
def reset_password(body:ResetIn,db:Db):
    parts=body.token.split(".");user=None
    if len(parts)==3 and re.fullmatch(r"\d{1,9}",parts[0]) and re.fullmatch(r"\d{1,12}",parts[1]) and int(parts[1])>time.time():
        user=db.scalar(select(User).where(User.id==int(parts[0])).with_for_update())
        if user and not hmac.compare_digest(parts[2].encode(),reset_signature(user,int(parts[1])).encode()): user=None
    if not user: raise HTTPException(400,"This reset link has expired or was already used. Ask for a new one.")
    user.password_hash=pw_hash(body.password)
    db.execute(delete(LoginAttempt).where(LoginAttempt.email_hash==tries_key(user.email)));db.commit()
    return {"message":"Password changed. Sign in with your new one."}

@app.get("/api/auth/me")
def me(user:UserDep,db:Db):
    household=db.get(Household,user.household_id)
    return {"id":user.id,"name":user.display_name,"email":user.email,"household":{"id":household.id,"name":household.name},"role":user.role}

@app.patch("/api/household")
def update_household(body:HouseholdIn,db:Db,user:UserDep):
    if user.role not in {"owner","admin"}: raise HTTPException(403,"Only an owner or household admin can change household settings.")
    household=db.get(Household,user.household_id);household.name=body.name;db.commit()
    return {"id":household.id,"name":household.name}

@app.get("/api/household/members")
def household_members(db:Db,user:UserDep):
    members=db.scalars(select(User).where(User.household_id==user.household_id).order_by(User.created_at)).all()
    invites=db.scalars(select(HouseholdInvite).where(HouseholdInvite.household_id==user.household_id,HouseholdInvite.accepted_at.is_(None),HouseholdInvite.expires_at>utcnow())).all()
    return {"members":[{"id":m.id,"name":m.display_name,"email":m.email,"role":m.role,"joined_at":iso_utc(m.created_at)} for m in members],"pending_invites":[{"id":i.id,"email":i.email,"role":i.role,"expires_at":iso_utc(i.expires_at)} for i in invites]}

@app.post("/api/household/invites",status_code=201)
def create_invite(body:InviteIn,db:Db,user:UserDep):
    if user.role not in {"owner","admin"}: raise HTTPException(403,"Only an owner or admin can invite household members.")
    email=normalize_email(body.email)
    if db.scalar(select(User).where(User.email==email,User.household_id==user.household_id)): raise HTTPException(409,"That person is already in this household.")
    token=secrets.token_urlsafe(32);invite=HouseholdInvite(household_id=user.household_id,email=email,role=body.role,token_hash=hashlib.sha256(token.encode()).hexdigest(),expires_at=utcnow()+timedelta(days=7));db.add(invite);db.commit();db.refresh(invite)
    return {"id":invite.id,"email":email,"role":invite.role,"token":token,"expires_at":iso_utc(invite.expires_at),"note":"Share this invite link securely. It expires in seven days."}

@app.post("/api/household/invites/accept")
def accept_invite(body:AcceptInviteIn,db:Db,user:UserDep):
    fingerprint=hashlib.sha256(body.token.encode()).hexdigest()
    invite=db.scalar(select(HouseholdInvite).where(HouseholdInvite.token_hash==fingerprint))
    if not invite or invite.accepted_at or invite.expires_at<utcnow(): raise HTTPException(400,"This invitation is invalid or has expired.")
    if invite.email!=user.email: raise HTTPException(403,"Sign in with the email address this invitation was sent to.")
    if not body.leave_current_household:
        members=db.scalar(select(func.count()).select_from(User).where(User.household_id==user.household_id))
        foods=db.scalar(select(func.count()).select_from(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active"))
        if members==1 and foods:
            raise HTTPException(409,{"code":"leaves_food_behind","message":f"You are the only member of your current household. If you join this one, you will lose access to the {foods} food{'' if foods==1 else 's'} recorded there, along with its shopping list and history."})
    was_owner=user.role=="owner";previous_id=user.household_id
    user.household_id=invite.household_id;user.role=invite.role;invite.accepted_at=utcnow();db.flush()
    if was_owner:
        remaining=db.scalars(select(User).where(User.household_id==previous_id).order_by(User.created_at,User.id)).all()
        if remaining and not any(member.role=="owner" for member in remaining):
            next((member for member in remaining if member.role=="admin"),remaining[0]).role="owner"
    db.commit()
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
    if search: stmt=stmt.where(FoodItem.name.icontains(search,autoescape=True))
    items=db.scalars(stmt.order_by(FoodItem.created_at.desc(),FoodItem.id.desc()).offset(offset).limit(limit)).all()
    return {"items":[item_json(i) for i in items],"offset":offset,"limit":limit}

@app.post("/api/inventory",status_code=201)
def add_food(body:FoodIn,db:Db,user:UserDep):
    days=body.freshness_days or DEFAULT_DAYS.get(body.subcategory,5)
    item=FoodItem(household_id=user.household_id,**body.model_dump(exclude={"freshness_days"}),freshness_days=days)
    db.add(item);db.flush()
    if body.price_inr>0: db.add(PurchaseRecord(household_id=user.household_id,item_name=item.name,quantity=item.quantity,unit=item.unit,price_inr=item.price_inr,purchased_at=body.purchased_on or local_today()))
    db.commit();db.refresh(item);return item_json(item)

@app.patch("/api/inventory/{item_id}")
def update_food(item_id:int,body:FoodIn,db:Db,user:UserDep):
    item=item_on_hand(db,user,item_id)
    changes=body.model_dump(exclude_unset=True)
    if "category" in changes or "subcategory" in changes: changes.update(category=body.category,subcategory=body.subcategory)
    if "freshness_days" in changes and changes["freshness_days"] is None: changes["freshness_days"]=DEFAULT_DAYS.get(changes.get("subcategory",item.subcategory),5)
    for key,value in changes.items(): setattr(item,key,value)
    db.commit();db.refresh(item);return item_json(item)

@app.delete("/api/inventory/{item_id}",status_code=204)
def delete_food(item_id:int,db:Db,user:UserDep):
    item=item_on_hand(db,user,item_id);item.status="deleted";db.commit()

def take_from(db: Session, item: FoodItem, kind: str, quantity: float, note: str) -> FoodEvent:
    """Record food leaving the kitchen. The caller has locked the row, checked the amount, and commits."""
    ratio=quantity/item.quantity if item.quantity else 0
    event=FoodEvent(household_id=item.household_id,item_id=item.id,event=kind,quantity=quantity,value_inr=round(item.price_inr*ratio,2),note=note)
    # price_inr is the value of what is left, so each rupee is counted in only one outcome.
    db.add(event);item.quantity=round(item.quantity-quantity,3);item.price_inr=max(0,round(item.price_inr-event.value_inr,2))
    if item.quantity<=0.00001: item.status="consumed" if kind=="consumed" else "wasted"
    return event
def record_event(item_id:int,kind:str,body:EventIn,db:Session,user:User):
    item=item_on_hand(db,user,item_id)
    if body.quantity>item.quantity: raise HTTPException(422,f"Only {item.quantity:g} {item.unit} is recorded in the kitchen.")
    event=take_from(db,item,kind,body.quantity,body.note)
    db.commit();db.refresh(item)
    return {"event":kind,"remaining":item.quantity,"item":item_json(item),"recorded_value_inr":event.value_inr}

@app.post("/api/inventory/{item_id}/consume")
def consume(item_id:int,body:EventIn,db:Db,user:UserDep): return record_event(item_id,"consumed",body,db,user)
@app.post("/api/inventory/{item_id}/waste")
def waste(item_id:int,body:EventIn,db:Db,user:UserDep): return record_event(item_id,"wasted",body,db,user)

@app.get("/api/inventory/{item_id}/history")
def item_history(item_id:int,db:Db,user:UserDep):
    item=item_owned(db,user,item_id)
    return {"item":item_json(item),"events":[{"event":e.event,"quantity":e.quantity,"unit":item.unit,"value_inr":e.value_inr,"note":e.note,"created_at":iso_utc(e.created_at)} for e in db.scalars(select(FoodEvent).where(FoodEvent.item_id==item.id).order_by(FoodEvent.created_at.desc())).all()]}

@app.get("/api/intelligence/consume-first")
def consume_first(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    return {"items":sorted([item_json(i) for i in items],key=lambda x:x["freshness"]["days_remaining"])}
@app.get("/api/intelligence/waste-risk")
def waste_risk(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id)).all()
    # Judge each food by its own history: wasted spinach says nothing about the rice.
    names=dict(db.execute(select(FoodItem.id,FoodItem.name).where(FoodItem.household_id==user.household_id)).all());by_food:dict[str,list[FoodEvent]]={}
    for event in events:
        if event.item_id in names: by_food.setdefault(ingredient_key(names[event.item_id]),[]).append(event)
    return {"preliminary":len(events)<12,"items":sorted([score_item(i,by_food.get(ingredient_key(i.name),[])) for i in items],key=lambda x:x["risk_score"],reverse=True)}
@app.get("/api/intelligence/purchase-warnings")
def purchase_warnings(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all(); groups={}
    for i in items: groups.setdefault((ingredient_key(i.name),unit_family(i.unit)[0]),[]).append(i)
    return {"warnings":[{"name":group[0].name,"quantity":total_in(group,group[0].unit),"unit":group[0].unit,"reason":"Already recorded in your household inventory.","duplicate":len(group)>1} for group in groups.values()]}
@app.get("/api/intelligence/household-report")
def household_report(db:Db,user:UserDep):
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id).order_by(FoodEvent.created_at.desc())).all()
    wasted=[e for e in events if e.event=="wasted"];items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id)).all()
    by_id={i.id:i for i in items};grouped={}
    for event in events:
        item=by_id.get(event.item_id)
        if not item: continue
        row=grouped.setdefault((ingredient_key(item.name),unit_family(item.unit)[0]),{"name":item.name,"category":item.category,"subcategory":item.subcategory,"item_ids":set(),"wasted_quantity":0.0,"consumed_quantity":0.0,"waste_events":0,"consumed_events":0,"wasted_value_inr":0.0,"unit":item.unit})
        amount=convert(event.quantity,item.unit,row["unit"]) or 0
        if event.event in {"wasted","consumed"}: row["item_ids"].add(item.id)
        if event.event=="wasted": row["wasted_quantity"]+=amount;row["wasted_value_inr"]+=event.value_inr;row["waste_events"]+=1
        elif event.event=="consumed": row["consumed_quantity"]+=amount;row["consumed_events"]+=1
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
    foods=[{"name":row["name"],"subcategory":row["subcategory"],"times_bought":len(row["item_ids"]),"wasted_percent":round(row["wasted_quantity"]/total*100)} for row in grouped.values() if (total:=row["wasted_quantity"]+row["consumed_quantity"])>0]
    foods.sort(key=lambda food:(-food["wasted_percent"],-food["times_bought"],food["name"]))
    return {"foods":foods,"preliminary":preliminary,"recorded_events":len(events),"wasted_value_inr":round(sum(e.value_inr for e in wasted),2),"patterns":patterns,"note":note,"inventory_count":sum(i.status=="active" for i in items)}

HISTORY_DAYS = 180
def share_in_words(share: float) -> str:
    return "nearly all" if share>=.9 else "most" if share>=.65 else "about half" if share>=.4 else "about a third"
def advise_purchase(items: list[FoodItem], events: dict[int, list[FoodEvent]], ran_out: bool = False) -> dict | None:
    """How much of one food this household gets through. Items must be newest first and share a kind of unit."""
    latest=items[0];unit=latest.unit;today=local_today()
    finished=[i for i in items if i.status in {"consumed","wasted"} and events.get(i.id)]
    # One finished purchase could be a one-off, so wait for a second before suggesting anything.
    if len(finished)<2: return None
    # A row keeps only what is left, so what was bought is that plus everything recorded against it.
    typical=median(convert(i.quantity+sum(e.quantity for e in events[i.id]),i.unit,unit) for i in finished)
    recorded={kind:sum(convert(e.quantity,i.unit,unit) for i in finished for e in events[i.id] if e.event==kind) for kind in ("consumed","wasted")}
    share=recorded["wasted"]/((recorded["consumed"]+recorded["wasted"]) or 1)
    on_hand=0 if ran_out else total_in([i for i in items if i.status=="active" and freshness(i)["status"]!="use_by_passed"],unit)
    step={"g":50,"ml":50,"kg":.25,"l":.25}.get(unit.strip().casefold(),1)
    amount,kind,waste_note=typical,"usual",""
    if share>=.25:
        kind="less";waste_note=f"You threw away {share_in_words(share)} of the last {len(finished)} you bought."
        amount=max(step,int(typical*(1-share)/step+.5)*step)
        if amount>=typical: amount=max(step,typical-step)
        # One bunch or loaf cannot be halved, so the only smaller choice is the pack size.
        if amount>=typical: waste_note+=" Pick a small one."
    amount=round(amount,2)
    if on_hand>=amount: kind="skip";reason=f"You still have {on_hand:g} {unit}. {waste_note}".strip()
    elif waste_note: reason=waste_note
    elif share>=.1: reason="You use most of what you buy."
    else:
        days=round(median(max(1,(local_date(max(e.created_at for e in events[i.id]))-(i.purchased_on or local_date(i.created_at))).days) for i in finished))
        reason=f"You finish {typical:g} {unit} in about {days} day{'' if days==1 else 's'}."
    return {"name":latest.name,"category":latest.category,"subcategory":latest.subcategory,"dietary_type":latest.dietary_type,"location":latest.location,"unit":unit,"typical_quantity":round(typical,2),"suggested_quantity":0 if kind=="skip" else amount,"on_hand":on_hand,"wasted_percent":round(share*100),"times_finished":len(finished),"kind":kind,"reason":reason,"last_bought":(latest.purchased_on or local_date(latest.created_at)).isoformat()}

REMINDER_HOUR = 17
def bought_on(item: FoodItem) -> date: return item.purchased_on or local_date(item.created_at)
def predict_running_low(items: list[FoodItem], events: dict[int, list[FoodEvent]], still_have: date | None = None) -> dict | None:
    """Whether a regularly bought food will probably not cover tomorrow. Items must be newest first and share a kind of unit.

    Few people record every tomato, so the pace comes from how often the food is bought, and food
    nobody has touched in the app since the shop before last is assumed to have been eaten.
    """
    today=local_today();latest=items[0];unit=latest.unit
    bought:dict[date,float]={}
    for i in items:
        day=bought_on(i)
        if day<today-timedelta(days=HISTORY_DAYS) or day>today: continue
        eaten=i.quantity+sum(e.quantity for e in events.get(i.id,[]) if e.event!="wasted")
        bought[day]=bought.get(day,0)+convert(eaten,i.unit,unit)
    days=sorted(bought)[-6:]
    gaps=[(later-earlier).days for earlier,later in zip(days,days[1:])]
    # Two gaps are needed to see a rhythm at all, and uneven gaps mean there is no rhythm to go on.
    if len(gaps)<2 or max(gaps)>3*min(gaps): return None
    weights=[.7**age for age in reversed(range(len(gaps)))]
    pace=sum(w*bought[day] for w,day in zip(weights,days))/sum(w*gap for w,gap in zip(weights,gaps))
    usual_gap=sum(w*gap for w,gap in zip(weights,gaps))/sum(weights)
    last=days[-1];since=(today-last).days
    # Daily shops need no reminder, and a long silence means the household has stopped buying it.
    if pace<=0 or usual_gap<1.5 or since>2.5*usual_gap: return None
    if still_have and (today-still_have).days<max(2,round(usual_gap/3)): return None
    used=[local_date(e.created_at) for i in items for e in events.get(i.id,[])]
    active=[i for i in items if i.status=="active" and freshness(i)["status"]!="use_by_passed"]
    counted=[i for i in active if bought_on(i)==last or any(local_date(e.created_at)>=last for e in events.get(i.id,[]))]
    recorded=total_in(counted,unit);checked=max([last,*used])
    # Recording a use shows the amount was right that day. Everything after it is an estimate, today included.
    unrecorded=(today-checked).days+(0 if today in used else 1)
    tonight=max(0,recorded-pace*unrecorded)
    if tonight>=.95*pace*max(1,round(usual_gap/10)): return None
    advice=advise_purchase(items,events,ran_out=True)
    amount=advice["suggested_quantity"] if advice else round(median(sum(convert(i.quantity+sum(e.quantity for e in events.get(i.id,[])),i.unit,unit) for i in items if bought_on(i)==day) for day in days),2)
    every=round(usual_gap)
    ago="today" if since==0 else "yesterday" if since==1 else f"{since} days ago"
    if today in used and recorded and pace>=1: reason=f"{recorded:g} {unit} left, and you use about {pace:.0f} a day."
    else: reason=f"Usually bought every {every} days or so, last bought {ago}."
    return {"name":latest.name,"category":latest.category,"subcategory":latest.subcategory,"unit":unit,"certain":not active,"every_days":every,"suggested_quantity":amount,"reason":reason}

def food_history(db: Session, user: User) -> tuple[list[tuple[str, list[FoodItem]]], dict[int, list[FoodEvent]]]:
    """Every food worth learning from, grouped by ingredient and kind of unit, with what was recorded against it."""
    since=utcnow()-timedelta(days=HISTORY_DAYS)
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status!="deleted",FoodItem.subcategory!="Leftovers",(FoodItem.status=="active")|(FoodItem.created_at>=since)).order_by(FoodItem.id.desc())).all()
    events:dict[int,list[FoodEvent]]={};groups:dict[tuple[str,str],list[FoodItem]]={}
    for event in db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id)): events.setdefault(event.item_id,[]).append(event)
    for item in items: groups.setdefault((ingredient_key(item.name),unit_family(item.unit)[0]),[]).append(item)
    return [(key,group) for (key,_),group in groups.items()],events

def running_low(db: Session, user: User) -> list[dict]:
    groups,events=food_history(db,user)
    still_have={key:local_date(moment) for key,moment in db.execute(select(StockCheck.food_key,func.max(StockCheck.created_at)).where(StockCheck.household_id==user.household_id).group_by(StockCheck.food_key))}
    listed={ingredient_key(name) for name in db.scalars(select(ShoppingItem.name).where(ShoppingItem.household_id==user.household_id,ShoppingItem.checked.is_(False)))}
    rows=[row|{"on_list":key in listed} for key,group in groups if (row:=predict_running_low(group,events,still_have.get(key)))]
    return sorted(rows,key=lambda row:(row["on_list"],not row["certain"],row["every_days"],row["name"]))

@app.get("/api/intelligence/running-low")
def running_low_foods(db:Db,user:UserDep): return {"items":running_low(db,user)}

@app.post("/api/intelligence/running-low/still-have",status_code=201)
def still_have_food(body:StillHaveIn,db:Db,user:UserDep):
    db.add(StockCheck(household_id=user.household_id,food_key=ingredient_key(body.name)));db.commit()
    return {"name":body.name}

@app.get("/api/intelligence/buying-advice")
def buying_advice(db:Db,user:UserDep):
    groups,events=food_history(db,user)
    low={row["name"] for row in running_low(db,user)}
    advice=[row|{"running_low":group[0].name in low} for _,group in groups if (row:=advise_purchase(group,events,ran_out=group[0].name in low))]
    return {"items":sorted(advice,key=lambda row:(("less","usual","skip").index(row["kind"]),-row["times_finished"],row["name"]))}

@app.get("/api/recipes")
def get_recipes(): return {"recipes":RECIPES}
@app.post("/api/recipes/recommend")
def recommend_recipes(db:Db,user:UserDep,meal:str|None=None,maximum_minutes:int|None=Query(None,ge=1,le=240),dietary_preference:Literal["veg","non_veg","egg","any"]="any",exclude:list[str]=Query(default=[])):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    available={}
    for item in sorted(items,key=lambda i:freshness(i)["days_remaining"]):
        if freshness(item)["status"]!="use_by_passed": available.setdefault(cooking_key(item.name),item)
    excluded={key for key in map(ingredient_key,exclude) if key};out=[]
    for recipe in RECIPES:
        if meal and recipe["meal"].casefold()!=meal.casefold():continue
        if maximum_minutes and recipe["time_minutes"]>maximum_minutes:continue
        if dietary_preference=="veg" and recipe.get("dietary_type")!="veg":continue
        if dietary_preference in {"non_veg","egg"} and recipe.get("dietary_type") not in {dietary_preference,"veg"}:continue
        if any(recipe_uses(recipe,key) for key in excluded):continue
        wants=recipe["ingredients"]
        have=[n for n in wants if cooking_key(n) in available];missing=[n for n in wants if cooking_key(n) not in available]
        risk_uses=[n for n in have if freshness(available[cooking_key(n)])["days_remaining"]<=2]
        out.append({**recipe,"available":have,"missing":missing,"uses_first":risk_uses,"match_percent":round(len(have)/max(len(wants),1)*100),"why":recipe["why"]})
    return {"recipes":sorted(out,key=lambda r:(-len(r["uses_first"]),-r["match_percent"],r["time_minutes"]))}

def recipe_named(name: str) -> dict:
    recipe=next((r for r in RECIPES if r["name"]==name),None)
    if not recipe: raise HTTPException(404,"That recipe was not found.")
    return recipe
def cookable(db: Session, user: User, lock: bool = False) -> dict[str, list[FoodItem]]:
    """Food that may be cooked with, by ingredient, soonest to go first."""
    query=select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active").order_by(FoodItem.id)
    groups:dict[str,list[FoodItem]]={}
    for item in db.scalars(query.with_for_update() if lock else query):
        if freshness(item)["status"]!="use_by_passed": groups.setdefault(cooking_key(item.name),[]).append(item)
    for group in groups.values(): group.sort(key=lambda item:(freshness(item)["days_remaining"],item.id))
    return groups

@app.get("/api/recipes/amounts")
def recipe_amounts(name:str,db:Db,user:UserDep):
    """What this household has for a recipe, and about how much one person's share takes."""
    recipe=recipe_named(name);stock=cookable(db,user);foods=[];missing=[]
    for ingredient in recipe["ingredients"]:
        rows=stock.get(cooking_key(ingredient))
        if not rows: missing.append(ingredient);continue
        unit=rows[0].unit
        share=next((amount for known,quantity in PER_PERSON[name][ingredient].items() if (amount:=convert(quantity,known,unit)) is not None),None)
        # A pack or a jar could be any size, so the amount is left for the person to fill in.
        foods.append({"name":ingredient,"unit":unit,"on_hand":total_in([r for r in rows if convert(1,r.unit,unit)],unit),"per_person":share})
    return {"recipe":name,"foods":foods,"missing":missing}

@app.post("/api/recipes/cooked",status_code=201)
def cooked_recipe(body:CookedIn,db:Db,user:UserDep):
    """Take everything a dish used in one step: if any amount is wrong, nothing is recorded."""
    recipe=recipe_named(body.recipe);wanted={cooking_key(n) for n in recipe["ingredients"]};stock=cookable(db,user,lock=True);seen=set();events=[]
    if not body.used: raise HTTPException(422,"Enter how much you used of at least one food.")
    for line in body.used:
        key=cooking_key(line.name)
        if key not in wanted or key in seen: raise HTTPException(422,f"{line.name} is not in this recipe, or was sent twice.")
        seen.add(key)
        rows=[(row,convert(row.quantity,row.unit,line.unit)) for row in stock.get(key,[])]
        rows=[(row,have) for row,have in rows if have is not None];on_hand=round(sum(have for _,have in rows),3)
        if line.quantity>on_hand+.0005: raise HTTPException(422,f"Only {on_hand:g} {line.unit} of {line.name} is recorded in the kitchen.")
        left=line.quantity
        for row,have in rows:
            if left<=.0005: break
            part=min(left,have);left-=part
            events.append(take_from(db,row,"consumed",row.quantity if have-part<.0005 else round(convert(part,line.unit,row.unit),3),f"Cooked {recipe['name']}"))
    leftovers=None
    if body.leftover_portions:
        # Worth nothing here because the ingredients already carried the money.
        leftovers=FoodItem(household_id=user.household_id,name=recipe["name"],category="Leftovers",subcategory="Leftovers",dietary_type=recipe["dietary_type"],quantity=body.leftover_portions,unit="portion" if body.leftover_portions==1 else "portions",location="Fridge",purchased_on=local_today(),freshness_days=DEFAULT_DAYS["Leftovers"],price_inr=0)
        db.add(leftovers)
    db.commit()
    return {"recipe":recipe["name"],"foods_updated":len(body.used),"leftovers":item_json(leftovers) if leftovers else None,"undo":{"event_ids":[event.id for event in events],"leftovers_id":leftovers.id if leftovers else None}}

UNDO_WITHIN = timedelta(minutes=15)
@app.post("/api/recipes/cooked/undo")
def undo_cooked(body:UndoCookedIn,db:Db,user:UserDep):
    """Put back what one cooking took, or change nothing if the food has moved on since."""
    ids=set(body.event_ids)
    events=db.scalars(select(FoodEvent).where(FoodEvent.id.in_(ids),FoodEvent.household_id==user.household_id,FoodEvent.event=="consumed",FoodEvent.note.startswith("Cooked "),FoodEvent.created_at>utcnow()-UNDO_WITHIN)).all()
    if len(events)!=len(ids): raise HTTPException(409,"This can no longer be undone. Correct the amounts in My food instead.")
    wanted={event.item_id for event in events}|({body.leftovers_id} if body.leftovers_id else set())
    items={item.id:item for item in db.scalars(select(FoodItem).where(FoodItem.id.in_(wanted),FoodItem.household_id==user.household_id).order_by(FoodItem.id).with_for_update())}
    leftovers=items.get(body.leftovers_id) if body.leftovers_id else None
    if body.leftovers_id:
        touched=db.scalar(select(func.count()).select_from(FoodEvent).where(FoodEvent.item_id==body.leftovers_id))
        if not leftovers or leftovers.category!="Leftovers" or leftovers.status!="active" or touched: raise HTTPException(409,"The leftovers were already used, so this can no longer be undone.")
        leftovers.status="deleted"
    if any(items[event.item_id].status=="deleted" for event in events): raise HTTPException(409,"Some of this food was removed since, so this can no longer be undone.")
    # Deleting reports how many rows went, so two taps on Undo cannot put the food back twice.
    if db.execute(delete(FoodEvent).where(FoodEvent.id.in_(ids)).execution_options(synchronize_session=False)).rowcount!=len(ids): raise HTTPException(409,"This was already undone.")
    for event in events:
        item=items[event.item_id];item.quantity=round(item.quantity+event.quantity,3);item.price_inr=round(item.price_inr+event.value_inr,2);item.status="active"
    db.commit()
    return {"foods_restored":len(items)-(1 if leftovers else 0)}

@app.get("/api/shopping-list")
def shopping_list(db:Db,user:UserDep):
    items=db.scalars(select(ShoppingItem).where(ShoppingItem.household_id==user.household_id).order_by(ShoppingItem.created_at)).all()
    return {"items":[{"id":i.id,"name":i.name,"quantity":i.quantity,"unit":i.unit,"checked":i.checked} for i in items]}
@app.post("/api/shopping-list",status_code=201)
def add_shopping(body:ShoppingIn,db:Db,user:UserDep):
    known=same_food(db,user,body.name);same=[x for x in known if x.status=="active"]
    on_hand=total_in(same,body.unit);units={x.id:x.unit for x in known};now=utcnow()
    recent=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.event=="consumed",FoodEvent.item_id.in_(units),FoodEvent.created_at>=now-timedelta(days=60))).all()
    consumed=sum(convert(e.quantity,units[e.item_id],body.unit) or 0 for e in recent)
    # Average over the time this food has actually been tracked, not a full 60 days for a new household.
    tracked_days=min(60,max([7,*((now-x.created_at).days for x in known)]))
    coverage_days=round(on_hand*tracked_days/consumed,1) if consumed>0 and on_hand>0 else None
    duplicate=bool(same)
    row=ShoppingItem(household_id=user.household_id,name=body.name,quantity=body.quantity,unit=body.unit);db.add(row);db.commit();db.refresh(row)
    enough=coverage_days is not None and coverage_days>=7
    message=(f"You have {describe_amounts(same)} recorded."+(f" Recent use suggests about {coverage_days:g} days on hand." if coverage_days is not None else " There is not enough recorded use to say how long it will last.") if duplicate else None)
    return {"item":{"id":row.id,"name":row.name,"quantity":row.quantity,"unit":row.unit,"checked":row.checked},"purchase_warning":{"duplicate":duplicate,"sufficient_for_week":enough,"on_hand":on_hand,"unit":body.unit,"estimated_days_on_hand":coverage_days,"consumed_in_last_60_days":round(consumed,2),"message":message}}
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
    on_hand=[x for x in same_food(db,user,row.name) if x.status=="active"]
    if not on_hand: raise HTTPException(409,"No matching food is currently recorded in this household.")
    quantity=min(row.quantity,total_in(on_hand,row.unit) or row.quantity);unit_price=0.0
    for p in db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.price_inr>0).order_by(PurchaseRecord.purchased_at.desc(),PurchaseRecord.id.desc())):
        bought=convert(p.quantity,p.unit,row.unit)
        if bought and ingredient_key(p.item_name)==ingredient_key(row.name): unit_price=p.price_inr/bought;break
    estimated=round(quantity*unit_price,2);name,unit=row.name,row.unit
    db.add(PurchaseAvoidance(household_id=user.household_id,name=name,quantity=quantity,unit=unit,estimated_value_inr=estimated))
    db.delete(row);db.commit()
    return {"name":name,"quantity":quantity,"unit":unit,"estimated_value_inr":estimated,"measured_saving":False,"message":"Recorded as a purchase you chose to avoid. Any value shown is based on your latest recorded unit price."}

@app.post("/api/shopping-list/{item_id}/purchase",status_code=201)
def confirm_shopping_purchase(item_id:int,body:PurchaseConfirmIn,db:Db,user:UserDep):
    row=db.scalar(select(ShoppingItem).where(ShoppingItem.id==item_id,ShoppingItem.household_id==user.household_id))
    if not row: raise HTTPException(404,"Shopping-list item not found.")
    known=next(iter(same_food(db,user,row.name)),None) or body
    category,subcategory,diet,location=known.category,known.subcategory,known.dietary_type,known.location
    item=FoodItem(household_id=user.household_id,name=row.name,category=category,subcategory=subcategory,dietary_type=diet,quantity=row.quantity,unit=row.unit,location=location,purchased_on=local_today(),freshness_days=DEFAULT_DAYS.get(subcategory,5),price_inr=body.price_inr)
    db.add(item);db.flush();db.add(PurchaseRecord(household_id=user.household_id,item_name=item.name,quantity=item.quantity,unit=item.unit,price_inr=item.price_inr,purchased_at=local_today()));row.checked=True;db.commit();db.refresh(item)
    return {"item":item_json(item),"purchase":{"name":item.name,"quantity":item.quantity,"unit":item.unit,"price_inr":item.price_inr,"purchased_at":local_today().isoformat()}}

@app.get("/api/purchases")
def purchases(db:Db,user:UserDep,days:int=Query(180,ge=1,le=730),limit:int=Query(100,ge=1,le=300)):
    since=local_today()-timedelta(days=days)
    rows=db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.purchased_at>=since).order_by(PurchaseRecord.purchased_at.desc(),PurchaseRecord.id.desc()).limit(limit)).all()
    return {"items":[{"id":p.id,"name":p.item_name,"quantity":p.quantity,"unit":p.unit,"price_inr":p.price_inr,"purchased_at":p.purchased_at.isoformat(),"receipt_id":p.receipt_id} for p in rows]}

def receipt_price(value: str) -> float:
    """Read 1,250.00 and 1,25,000 as grouped rupees, but 12,50 as twelve and a half."""
    if re.fullmatch(r"[0-9]+,[0-9]{1,2}",value): return float(value.replace(",","."))
    return float(value.replace(",",""))

RECEIPT_UNITS = {"kg":"kg","kgs":"kg","g":"g","gm":"g","gms":"g","gram":"g","grams":"g","ml":"ml","l":"L","lt":"L","ltr":"L","ltrs":"L","litre":"L","litres":"L","liter":"L","liters":"L","pc":"pieces","pcs":"pieces","piece":"pieces","pieces":"pieces","bunch":"bunch","bunches":"bunch","pack":"pack","packs":"pack","pkt":"pack","pkts":"pack","dozen":"dozen"}
RECEIPT_NUMBER = r"\d{1,5}(?:[.,]\d{1,3})?"
RECEIPT_UNIT = "(?:"+"|".join(sorted(RECEIPT_UNITS,key=len,reverse=True))+r")\b"
RECEIPT_SIZE = re.compile(rf"(?<![\w.,])({RECEIPT_NUMBER})\s*({RECEIPT_UNIT})\.?",re.IGNORECASE)
RECEIPT_RATE = re.compile(rf"(?:(?<![\w.,])({RECEIPT_NUMBER})\s*(?:{RECEIPT_UNIT})?\s*)?(?:(?<!\w)[x×*]|(@))?\s*(?:₹|rs\.?|inr)?\s*(?<!\d)(?<!\d[.,])({RECEIPT_NUMBER})\s*(?:/\s*{RECEIPT_UNIT})?$",re.IGNORECASE)
def receipt_amount(text: str, price: float) -> tuple[str, float, str]:
    """Split "Milk 500ml x 2" into its name, amount and unit. Anything unclear stays in the name as one piece."""
    number=lambda value: float(value.replace(",","."))
    rest=text.strip();priced=False
    # "1.5 kg @ 40.00" and "2 36.00" also print the price of one. Amount times rate has to give the line's price.
    if (rate:=RECEIPT_RATE.search(rest)):
        count,at,each=rate.groups();count=number(count) if count else 1
        priced=price>0 and abs(count*number(each)-price)<=max(.5,price*.01) and (rate.group(1) is not None or number(each)==price)
        if priced or at: rest=re.sub(r"(?:[\s@×*₹]|(?<!\w)(?:x|rs\.?|inr))+$","",rest[:rate.start(3)],flags=re.IGNORECASE)
    size,unit=1.0,"pieces"
    sizes=list(RECEIPT_SIZE.finditer(rest))
    if sizes:
        found=sizes[-1];size=number(found.group(1));unit=RECEIPT_UNITS[found.group(2).lower()]
        if unit=="dozen": size,unit=size*12,"pieces"
        rest=re.sub(r"\s+"," ",f"{rest[:found.start()]} {rest[found.end():]}").strip()
    elif (weight:=re.search(r"(?<![\w.,])(\d{1,2}[.,]\d{3}|\d{1,2}[.,]\d{1,2})$",rest)) and (priced or len(re.split(r"[.,]",weight.group(1))[1])==3):
        # Shops weigh loose food in kilograms, and print the weight without a unit.
        size,unit,rest=number(weight.group(1)),"kg",rest[:weight.start()].strip()
    times=1
    for pattern in (r"^(\d{1,2})\s*[x×*](?!\w)\s*",r"\s*(?<!\w)[x×*]\s*(\d{1,2})$",r"(?:^|\s+)(\d{1,2})\s*[x×*]$",r"(?:^|\s+)(\d{1,2})$"):
        if (match:=re.search(pattern,rest,re.IGNORECASE)) and 1<=int(match.group(1))<=24:
            times=int(match.group(1));rest=(rest[:match.start()]+rest[match.end():]).strip();break
    amount=round(size*times,3)
    return (rest.strip(" .:-,()"),amount,unit) if amount>0 else (text,1,"pieces")

@app.post("/api/receipts/upload",status_code=201)
def upload_receipt(file:UploadFile|None=File(default=None),extracted_text:str=Form(default=""),original_name:str=Form(default="receipt-image"),db:Session=Depends(db_session),user:User=Depends(get_user)):
    """The browser normally reads the text itself and sends only that, so the image is optional."""
    raw=file.file.read(10*1024*1024+1) if file else b""
    if len(raw)>10*1024*1024: raise HTTPException(413,"Receipt images must be 10 MB or smaller.")
    valid=(raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG\r\n\x1a\n") or (raw[:4]==b"RIFF" and raw[8:12]==b"WEBP"))
    if file and not valid: raise HTTPException(415,"Upload a JPG, PNG, or WebP receipt image.")
    text_out=extracted_text.strip()[:30000];ocr_status="ocr_needs_review" if text_out else "manual_review"
    if raw and not text_out:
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
    row=ReceiptUpload(household_id=user.household_id,uploaded_by=user.id,stored_path="not-retained",original_name=(Path((file.filename if file else None) or original_name).name or "receipt-image")[:180],ocr_text=text_out,status=ocr_status)
    db.add(row);db.commit();db.refresh(row)
    suggestions=[]
    if text_out:
        waiting=""
        for line in text_out.splitlines():
            # A nought before a point is often read as one of these.
            line=re.sub(r"[©@](?=[.,]\d)","0",line)
            match=re.match(r"^\s*(.+?)\s+(?:₹\s*|INR\s*)?([0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]{1,2})?|[0-9]{1,6}(?:[.,][0-9]{1,2})?)\s*$",line.strip(),re.IGNORECASE)
            if not match:
                waiting="" if RECEIPT_NON_ITEM.search(line) else re.sub(r"\s+"," ",line).strip(" .:-");continue
            price=receipt_price(match.group(2))
            # Six plain digits are a postcode or a bill number.
            if RECEIPT_NON_ITEM.search(match.group(1)) or re.fullmatch(r"\d{6}",match.group(2)): waiting="";continue
            name,quantity,unit=receipt_amount(re.sub(r"\s+"," ",match.group(1)).strip(" .:-"),price)
            # Some shops print the name on one line and the weight and price under it.
            if not name: name=waiting
            waiting=""
            if len(name)<2 or len(name)>80 or not re.search(r"[A-Za-z]",name) or RECEIPT_NON_ITEM.search(name): continue
            suggestions.append({"name":name,"quantity":quantity,"unit":unit,"price_inr":price,"category":"Other","subcategory":"Other","dietary_type":"unspecified","location":"Pantry","confidence":"low","requires_review":True})
    return {"id":row.id,"status":row.status,"ocr_text":row.ocr_text,"suggested_items":suggestions,"message":"OCR suggestions are low-confidence drafts. Check the name, quantity, group, and price before adding anything." if text_out else "No local OCR engine is available. Enter receipt items manually for review; no product details were guessed."}

@app.get("/api/receipts/{receipt_id}")
def receipt_detail(receipt_id:int,db:Db,user:UserDep):
    row=db.scalar(select(ReceiptUpload).where(ReceiptUpload.id==receipt_id,ReceiptUpload.household_id==user.household_id))
    if not row: raise HTTPException(404,"Receipt not found in this household.")
    return {"id":row.id,"original_name":row.original_name,"status":row.status,"ocr_text":row.ocr_text,"created_at":iso_utc(row.created_at)}

@app.post("/api/receipts/{receipt_id}/confirm",status_code=201)
def confirm_receipt(receipt_id:int,body:ReceiptConfirmIn,db:Db,user:UserDep):
    receipt=db.scalar(select(ReceiptUpload).where(ReceiptUpload.id==receipt_id,ReceiptUpload.household_id==user.household_id))
    if not receipt: raise HTTPException(404,"Receipt not found in this household.")
    claimed=db.execute(update(ReceiptUpload).where(ReceiptUpload.id==receipt.id,ReceiptUpload.status!="confirmed").values(status="confirmed").execution_options(synchronize_session=False)).rowcount
    if not claimed: raise HTTPException(409,"This receipt was already added.")
    for line in body.items:
        if line.category not in FOOD_TAXONOMY or line.subcategory not in FOOD_TAXONOMY[line.category]: raise HTTPException(422,f"Choose a valid food group for {line.name}.")
        item=FoodItem(household_id=user.household_id,name=line.name,category=line.category,subcategory=line.subcategory,dietary_type=line.dietary_type,quantity=line.quantity,unit=line.unit,location=line.location,purchased_on=body.purchased_on,freshness_days=DEFAULT_DAYS.get(line.subcategory,5),price_inr=line.price_inr)
        db.add(item);db.flush()
        db.add(PurchaseRecord(household_id=user.household_id,receipt_id=receipt.id,item_name=line.name,quantity=line.quantity,unit=line.unit,price_inr=line.price_inr,purchased_at=body.purchased_on))
    db.commit()
    return {"receipt_id":receipt.id,"added_items":len(body.items),"purchased_on":body.purchased_on.isoformat(),"message":"Reviewed receipt items were added to inventory and purchase history."}

@app.get("/api/analytics/overview")
def analytics(db:Db,user:UserDep,days:int=Query(30,ge=1,le=365)):
    since=utcnow()-timedelta(days=days);events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.created_at>=since)).all()
    active=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    used=[e for e in events if e.event=="consumed"];wasted=[e for e in events if e.event=="wasted"]
    # Grams and pieces cannot be added together, so work out each food's wasted share and average those.
    used_by_item:dict[int,float]={};wasted_by_item:dict[int,float]={}
    for e in used: used_by_item[e.item_id]=used_by_item.get(e.item_id,0)+e.quantity
    for e in wasted: wasted_by_item[e.item_id]=wasted_by_item.get(e.item_id,0)+e.quantity
    shares=[wasted_by_item.get(i,0)/(wasted_by_item.get(i,0)+used_by_item.get(i,0)) for i in used_by_item.keys()|wasted_by_item.keys()]
    loss=sum(e.value_inr for e in wasted)
    avoided=db.scalars(select(PurchaseAvoidance).where(PurchaseAvoidance.household_id==user.household_id,PurchaseAvoidance.created_at>=since)).all()
    purchases_rows=db.scalars(select(PurchaseRecord).where(PurchaseRecord.household_id==user.household_id,PurchaseRecord.purchased_at>=local_date(since))).all()
    return {"days":days,"inventory_count":len(active),"inventory_value_inr":round(sum(i.price_inr for i in active),2),"purchased_quantity":round(sum(p.quantity for p in purchases_rows),2),"purchase_spend_inr":round(sum(p.price_inr for p in purchases_rows),2),"consumed_quantity":round(sum(e.quantity for e in used),2),"wasted_quantity":round(sum(e.quantity for e in wasted),2),"waste_percentage":round(sum(shares)/len(shares)*100,1) if shares else None,"foods_purchased":len(purchases_rows),"foods_consumed":len(used_by_item),"foods_wasted":len(wasted_by_item),"recorded_waste_value_inr":round(loss,2),"avoided_purchase_count":len(avoided),"recorded_avoided_purchase_value_inr":round(sum(a.estimated_value_inr for a in avoided),2),"estimated_savings_inr":None,"savings_note":"Waste value uses recorded purchase prices. Avoided-purchase value is an estimate from prior unit prices, not verified savings.","events_recorded":len(events)}

@app.get("/api/analytics/waste-trends")
def waste_trends(db:Db,user:UserDep,days:int=Query(365,ge=30,le=730)):
    since=utcnow()-timedelta(days=days)
    events=db.scalars(select(FoodEvent).where(FoodEvent.household_id==user.household_id,FoodEvent.created_at>=since).order_by(FoodEvent.created_at)).all()
    grouped:dict[str,dict[str,float]]={};category:dict[str,float]={};age_days=[]
    for event in events:
        key=local_date(event.created_at).strftime("%Y-%m")
        bucket=grouped.setdefault(key,{"consumed_quantity":0,"wasted_quantity":0,"wasted_value_inr":0,"consumed_events":0,"waste_events":0})
        if event.event=="consumed": bucket["consumed_quantity"]+=event.quantity;bucket["consumed_events"]+=1
        elif event.event=="wasted":
            bucket["wasted_quantity"]+=event.quantity;bucket["wasted_value_inr"]+=event.value_inr;bucket["waste_events"]+=1
            item=db.get(FoodItem,event.item_id)
            if item: category[item.category]=category.get(item.category,0)+event.value_inr
        item=db.get(FoodItem,event.item_id)
        if item and item.purchased_on: age_days.append(max(0,(local_date(event.created_at)-item.purchased_on).days))
    first=local_date(since);cursor=date(first.year,first.month,1);end=local_today();months=[]
    # Seven-day blocks counted back from today, so the newest one is always a full week.
    weeks=[{"start":(end-timedelta(days=7*back+6)).isoformat(),"consumed_events":0,"waste_events":0} for back in reversed(range(-(-days//7)))]
    for event in events:
        week=weeks[max(0,len(weeks)-1-(end-local_date(event.created_at)).days//7)]
        if event.event=="consumed": week["consumed_events"]+=1
        elif event.event=="wasted": week["waste_events"]+=1
    while cursor<=end:
        val=grouped.get(cursor.strftime("%Y-%m"),{"consumed_quantity":0,"wasted_quantity":0,"wasted_value_inr":0,"consumed_events":0,"waste_events":0})
        months.append({"month":cursor.strftime("%Y-%m"),**{k:round(v,2) for k,v in val.items()}})
        cursor=date(cursor.year+1,1,1) if cursor.month==12 else date(cursor.year,cursor.month+1,1)
    return {"days":days,"months":months,"weeks":weeks,"waste_by_category":[{"category":k,"recorded_waste_value_inr":round(v,2)} for k,v in sorted(category.items(),key=lambda pair:pair[1],reverse=True)],"average_days_to_outcome":round(sum(age_days)/len(age_days),1) if age_days else None,"events_recorded":len(events),"preliminary":len(events)<12}

@app.get("/api/notifications")
def notifications(db:Db,user:UserDep):
    items=db.scalars(select(FoodItem).where(FoodItem.household_id==user.household_id,FoodItem.status=="active")).all()
    known=set(db.scalars(select(AppNotification.fingerprint).where(AppNotification.household_id==user.household_id)).all())
    current=[]
    # Another request may be saving the same reminder right now, so let the database skip duplicates.
    insert=postgresql.insert if db.get_bind().dialect.name=="postgresql" else sqlite.insert
    for item in items:
        f=freshness(item)
        if f["days_remaining"]<=2 or f["status"]=="use_by_passed":
            kind="use_by" if f["status"]=="use_by_passed" else "freshness"
            fp=f"{user.household_id}:{item.id}:{kind}:{f['estimate_date']}"
            current.append(fp)
            if fp not in known:
                title="Use-by date reached" if kind=="use_by" else "Worth checking soon"
                message=f"The use-by date for {item.name} has passed. Do not use this reminder to decide whether food is safe." if kind=="use_by" else f"Check {item.name}; its use-by date is close." if f["basis"]=="use_by" else f"Check {item.name}; its estimated freshness window is ending."
                db.execute(insert(AppNotification).values(household_id=user.household_id,item_id=item.id,kind=kind,title=title,message=message,fingerprint=fp).on_conflict_do_nothing(index_elements=["fingerprint"]))
    # One message each evening for everything that is low, so the reminders stay worth reading.
    low=[row["name"] for row in running_low(db,user) if not row["on_list"]] if (utcnow()+UTC_OFFSET).hour>=REMINDER_HOUR else []
    if low:
        fp=f"{user.household_id}:running_low:{local_today().isoformat()}";current.append(fp)
        names=low[:4]+([f"{len(low)-4} more"] if len(low)>4 else [])
        message=f"You may not have enough {', '.join(names[:-1])+' and ' if names[1:] else ''}{names[-1]} for tomorrow."
        statement=insert(AppNotification).values(household_id=user.household_id,item_id=None,kind="running_low",title="Running low",message=message,fingerprint=fp)
        db.execute(statement.on_conflict_do_update(index_elements=["fingerprint"],set_={"message":message}))
    db.commit()
    notifications_rows=db.scalars(select(AppNotification).where(AppNotification.fingerprint.in_(current),AppNotification.dismissed_at.is_(None)).order_by(AppNotification.created_at.desc()).limit(100)).all()
    return {"items":[{"id":n.id,"item_id":n.item_id,"kind":n.kind,"title":n.title,"message":n.message,"read":bool(n.read_at),"created_at":iso_utc(n.created_at)} for n in notifications_rows],"unread_count":sum(1 for n in notifications_rows if not n.read_at)}

@app.patch("/api/notifications/{notification_id}/read")
def read_notification(notification_id:int,db:Db,user:UserDep):
    row=db.scalar(select(AppNotification).where(AppNotification.id==notification_id,AppNotification.household_id==user.household_id))
    if not row: raise HTTPException(404,"Reminder not found.")
    row.read_at=utcnow();db.commit();return {"id":row.id,"read":True}

@app.delete("/api/notifications/{notification_id}",status_code=204)
def dismiss_notification(notification_id:int,db:Db,user:UserDep):
    row=db.scalar(select(AppNotification).where(AppNotification.id==notification_id,AppNotification.household_id==user.household_id))
    if not row: raise HTTPException(404,"Reminder not found.")
    row.dismissed_at=utcnow();db.commit()

def seed_demo():
    with SessionLocal() as db:
        u=db.scalar(select(User).where(User.email=="demo@kitchloop.local"))
        if u:
            household_id=u.household_id
        else:
            h=Household(name="Kapoor household");db.add(h);db.flush()
            u=User(email="demo@kitchloop.local",display_name="Arjun Kapoor",password_hash=pw_hash("LoopDemo!2026"),household_id=h.id);db.add(u);db.flush()
            household_id=h.id
        today=local_today()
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
            ("Cucumbers","Produce","Vegetables","veg",6,"pieces","Fridge · crisper",2,36,8),
        ]
        for name,cat,subcat,diet,qty,unit,loc,remaining,price,window in sample:
            if db.scalar(select(FoodItem.id).where(FoodItem.household_id==household_id,FoodItem.name==name)): continue
            item=FoodItem(household_id=household_id,name=name,category=cat,subcategory=subcat,dietary_type=diet,quantity=qty,unit=unit,location=loc,purchased_on=today-timedelta(days=max(0,window-remaining)),freshness_days=window,price_inr=price,created_at=utcnow());db.add(item)
        if not db.scalar(select(func.count()).select_from(FoodEvent).where(FoodEvent.household_id==household_id)):
            # (name, unit, amount bought, days kept, share thrown away) for each past purchase, newest first.
            past=[("Baby spinach","bunch",1,4,.5),("Baby spinach","bunch",1,5,.6),("Baby spinach","bunch",1,4,.4),("Whole milk","L",1,4,0),("Whole milk","L",1,4,0),("Whole milk","L",1,5,0),("Sourdough bread","slices",12,5,0),("Sourdough bread","slices",12,6,0),("Tomatoes","pieces",6,6,0),("Tomatoes","pieces",6,5,.1),("Oranges","pieces",8,9,.4),("Oranges","pieces",8,10,.35),("Cucumbers","pieces",6,7,0),("Cucumbers","pieces",6,7,0),("Oats","pack",1,20,0),("Oats","pack",1,22,0)]
            details={"Oranges":("Produce","Fruit","Fridge · crisper"),"Oats":("Pantry","Rice & grains","Pantry")}|{n:(c,sub,loc) for n,c,sub,_,_,_,loc,*_ in sample}
            for index,(name,unit,bought,kept,wasted) in enumerate(past):
                category,subcategory,place=details[name];ended=utcnow()-timedelta(days=5+7*[p[0] for p in past[:index]].count(name))
                item=FoodItem(household_id=household_id,name=name,category=category,subcategory=subcategory,dietary_type="veg",quantity=0,unit=unit,location=place,purchased_on=local_date(ended)-timedelta(days=kept),freshness_days=DEFAULT_DAYS.get(subcategory,5),status="wasted" if wasted else "consumed",created_at=ended-timedelta(days=kept));db.add(item);db.flush()
                for kind,share in (("consumed",1-wasted),("wasted",wasted)):
                    if share: db.add(FoodEvent(household_id=household_id,item_id=item.id,event=kind,quantity=round(bought*share,2),note="Sample history",created_at=ended))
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
