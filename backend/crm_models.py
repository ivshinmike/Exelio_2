from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ClientStatus(StrEnum):
    active = "active"
    archived = "archived"


class DealStatus(StrEnum):
    new = "new"
    in_progress = "in_progress"
    won = "won"
    lost = "lost"
    archived = "archived"


class TaskStatus(StrEnum):
    open = "open"
    done = "done"


class ClientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: Optional[str] = Field(default=None, max_length=254)
    phone: Optional[str] = Field(default=None, max_length=50)
    note: Optional[str] = Field(default=None, max_length=10_000)
    status: ClientStatus = ClientStatus.active


class ClientUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    email: Optional[str] = Field(default=None, max_length=254)
    phone: Optional[str] = Field(default=None, max_length=50)
    note: Optional[str] = Field(default=None, max_length=10_000)
    status: Optional[ClientStatus] = None


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: Optional[str]
    phone: Optional[str]
    note: Optional[str]
    status: ClientStatus
    created_at: str
    updated_at: str


class DealCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=10_000)
    amount: Optional[float] = None
    currency: str = Field(default="RUB", max_length=8)
    status: DealStatus = DealStatus.new
    client_id: Optional[int] = None


class DealUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=10_000)
    amount: Optional[float] = None
    currency: Optional[str] = Field(default=None, max_length=8)
    status: Optional[DealStatus] = None
    client_id: Optional[int] = None


class DealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: Optional[str]
    amount: Optional[float]
    currency: str
    status: DealStatus
    client_id: Optional[int]
    created_at: str
    updated_at: str


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=10_000)
    status: TaskStatus = TaskStatus.open
    due_at: Optional[datetime] = None
    client_id: Optional[int] = None
    deal_id: Optional[int] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=10_000)
    status: Optional[TaskStatus] = None
    due_at: Optional[datetime] = None
    client_id: Optional[int] = None
    deal_id: Optional[int] = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: Optional[str]
    status: TaskStatus
    due_at: Optional[str]
    client_id: Optional[int]
    deal_id: Optional[int]
    created_at: str
    updated_at: str

