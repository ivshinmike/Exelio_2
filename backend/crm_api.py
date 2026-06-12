from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

# Позволяем запускать файл напрямую: `python backend/crm_api.py`
_proj_root = Path(__file__).resolve().parents[1]
if str(_proj_root) not in sys.path:
    sys.path.insert(0, str(_proj_root))

from backend.crm_db import MiniCRMDatabase
from backend.crm_models import (
    ClientCreate,
    ClientOut,
    ClientStatus,
    ClientUpdate,
    DealCreate,
    DealOut,
    DealStatus,
    DealUpdate,
    TaskCreate,
    TaskOut,
    TaskStatus,
    TaskUpdate,
)


def get_db() -> MiniCRMDatabase:
    db_path = os.getenv("CRM_DB_PATH", "minicrm.sqlite3")
    return MiniCRMDatabase(db_path=db_path)


app = FastAPI(title="miniCRM API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# -----------------------
# Clients
# -----------------------
@app.post("/clients", response_model=ClientOut)
def create_client(payload: ClientCreate, db: MiniCRMDatabase = Depends(get_db)) -> ClientOut:
    return db.create_client(payload)


@app.get("/clients/{client_id}", response_model=ClientOut)
def get_client(client_id: int, db: MiniCRMDatabase = Depends(get_db)) -> ClientOut:
    client = db.get_client(client_id)
    if not client:
        raise HTTPException(status_code=404, detail="client not found")
    return client


@app.get("/clients", response_model=list[ClientOut])
def list_clients(
    status: Optional[ClientStatus] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: MiniCRMDatabase = Depends(get_db),
) -> list[ClientOut]:
    return db.list_clients(status=status, limit=limit, offset=offset)


@app.patch("/clients/{client_id}", response_model=ClientOut)
def update_client(client_id: int, payload: ClientUpdate, db: MiniCRMDatabase = Depends(get_db)) -> ClientOut:
    client = db.update_client(client_id, payload)
    if not client:
        raise HTTPException(status_code=404, detail="client not found")
    return client


@app.post("/clients/{client_id}/archive", response_model=ClientOut)
def archive_client(client_id: int, db: MiniCRMDatabase = Depends(get_db)) -> ClientOut:
    client = db.archive_client(client_id)
    if not client:
        raise HTTPException(status_code=404, detail="client not found")
    return client


@app.delete("/clients/{client_id}")
def delete_client(client_id: int, db: MiniCRMDatabase = Depends(get_db)) -> dict[str, bool]:
    ok = db.delete_client(client_id)
    if not ok:
        raise HTTPException(status_code=404, detail="client not found")
    return {"deleted": True}


@app.get("/clients/search", response_model=list[ClientOut])
def search_clients(
    q: str = Query(min_length=1),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: MiniCRMDatabase = Depends(get_db),
) -> list[ClientOut]:
    return db.search_clients(q, limit=limit, offset=offset)


# -----------------------
# Deals
# -----------------------
@app.post("/deals", response_model=DealOut)
def create_deal(payload: DealCreate, db: MiniCRMDatabase = Depends(get_db)) -> DealOut:
    return db.create_deal(payload)


@app.get("/deals/{deal_id}", response_model=DealOut)
def get_deal(deal_id: int, db: MiniCRMDatabase = Depends(get_db)) -> DealOut:
    deal = db.get_deal(deal_id)
    if not deal:
        raise HTTPException(status_code=404, detail="deal not found")
    return deal


@app.get("/deals", response_model=list[DealOut])
def list_deals(
    status: Optional[DealStatus] = None,
    client_id: Optional[int] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: MiniCRMDatabase = Depends(get_db),
) -> list[DealOut]:
    return db.list_deals(status=status, client_id=client_id, limit=limit, offset=offset)


@app.patch("/deals/{deal_id}", response_model=DealOut)
def update_deal(deal_id: int, payload: DealUpdate, db: MiniCRMDatabase = Depends(get_db)) -> DealOut:
    deal = db.update_deal(deal_id, payload)
    if not deal:
        raise HTTPException(status_code=404, detail="deal not found")
    return deal


@app.delete("/deals/{deal_id}")
def delete_deal(deal_id: int, db: MiniCRMDatabase = Depends(get_db)) -> dict[str, bool]:
    ok = db.delete_deal(deal_id)
    if not ok:
        raise HTTPException(status_code=404, detail="deal not found")
    return {"deleted": True}


@app.get("/deals/search", response_model=list[DealOut])
def search_deals(
    q: str = Query(min_length=1),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: MiniCRMDatabase = Depends(get_db),
) -> list[DealOut]:
    return db.search_deals(q, limit=limit, offset=offset)


# -----------------------
# Tasks
# -----------------------
@app.post("/tasks", response_model=TaskOut)
def create_task(payload: TaskCreate, db: MiniCRMDatabase = Depends(get_db)) -> TaskOut:
    try:
        return db.create_task(payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, db: MiniCRMDatabase = Depends(get_db)) -> TaskOut:
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@app.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    status: Optional[TaskStatus] = None,
    client_id: Optional[int] = None,
    deal_id: Optional[int] = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: MiniCRMDatabase = Depends(get_db),
) -> list[TaskOut]:
    return db.list_tasks(status=status, client_id=client_id, deal_id=deal_id, limit=limit, offset=offset)


@app.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, payload: TaskUpdate, db: MiniCRMDatabase = Depends(get_db)) -> TaskOut:
    try:
        task = db.update_task(task_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@app.post("/tasks/{task_id}/done", response_model=TaskOut)
def mark_task_done(task_id: int, done: bool = True, db: MiniCRMDatabase = Depends(get_db)) -> TaskOut:
    task = db.mark_task_done(task_id, done=done)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int, db: MiniCRMDatabase = Depends(get_db)) -> dict[str, bool]:
    ok = db.delete_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="task not found")
    return {"deleted": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.crm_api:app", host="127.0.0.1", port=8000, reload=True)

