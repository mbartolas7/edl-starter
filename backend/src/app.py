"""
TaskFlow Backend - FastAPI Task Management Service

A RESTful API for task management with TDD approach.

TP 1 & 2: Uses in-memory storage for simplicity
TP 3: Will introduce PostgreSQL database (see migration guide)
"""

from typing import List, Optional, Dict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import logging

import uuid
from fastapi import Depends
from pydantic import ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy import text

from fastapi.middleware.cors import CORSMiddleware
import os

from .database import get_db, init_db
from .models import TaskModel, TaskStatus, TaskPriority

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("taskflow")


# =============================================================================
# ENUMS & MODELS
# =============================================================================

# class TaskStatus(str, Enum):
#     """Task status enum - simpler than SQLAlchemy version."""
#     TODO = "todo"
#     IN_PROGRESS = "in_progress"
#     DONE = "done"


# class TaskPriority(str, Enum):
#     """Task priority enum - simpler than SQLAlchemy version."""
#     LOW = "low"
#     MEDIUM = "medium"
#     HIGH = "high"

class TaskCreate(BaseModel):
    """Model for creating a new task."""
    title: str = Field(..., min_length=1, max_length=200, description="Task title")
    description: Optional[str] = Field(None, max_length=1000, description="Task description")
    status: TaskStatus = Field(default=TaskStatus.TODO, description="Task status")
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Task priority")
    assignee: Optional[str] = Field(None, max_length=100, description="Assigned user")
    due_date: Optional[datetime] = Field(None, description="Due date")


class TaskUpdate(BaseModel):
    """Model for updating a task - all fields optional for partial updates."""
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None, max_length=1000)
    status: Optional[TaskStatus] = None
    priority: Optional[TaskPriority] = None
    assignee: Optional[str] = Field(None, max_length=100)
    due_date: Optional[datetime] = None


# class Task(TaskCreate):
#     """Model for a task with ID and timestamps."""
#     id: int  # Integer ID instead of UUID string - simpler!
#     created_at: datetime
#     updated_at: datetime

class Task(BaseModel):
    """Model for task response."""
    id: str  # ← Changé en str pour UUID
    title: str
    description: Optional[str] = None
    status: TaskStatus
    priority: TaskPriority
    assignee: Optional[str] = None
    due_date: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)  # Permet la conversion depuis SQLAlchemy


# =============================================================================
# IN-MEMORY STORAGE (for TP 1 & 2)
# =============================================================================

# Simple dictionary to store tasks
# In TP 3, this will be replaced with PostgreSQL database
# tasks_db: Dict[int, Task] = {}
# next_id = 1


# def get_next_id() -> int:
#     """Get next available task ID."""
#     global next_id
#     current_id = next_id
#     next_id += 1
#     return current_id


# def clear_tasks():
#     """Clear all tasks - useful for testing."""
#     global tasks_db, next_id
#     tasks_db = {}
#     next_id = 1


# =============================================================================
# FASTAPI APP
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at startup (before yield) and once at shutdown (after yield)."""
    logger.info("🚀 TaskFlow backend starting up...")
    init_db()  # ← Nouveau : crée les tables si elles n'existent pas
    logger.info("✅ Database initialized")  # ← remplace "Using in-memory storage"
    # logger.info("Using in-memory storage (no database)")
    yield
    logger.info("🛑 TaskFlow backend shutting down...")


app = FastAPI(
    title="TaskFlow API",
    description="Simple task management API for learning unit testing and CI/CD",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Configuration CORS pour le frontend
cors_origins_str = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")
# strip() enlève les espaces, rstrip("/") enlève un éventuel "/" final
cors_origins = [origin.strip().rstrip("/") for origin in cors_origins_str.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# ENDPOINTS
# =============================================================================

@app.get("/")
async def root():
    """API root endpoint."""
    return {
        # "message": "Welcome to TaskFlow API",
        "message": "Welcome to TaskFlow API - déployé automatiquement !",
        "version": "1.0.0",
        "docs": "/docs"
    }


# @app.get("/health")
# async def health_check():
#     """Simple health check endpoint."""
#     return {
#         "status": "healthy",
#         "tasks_count": len(tasks_db)
#     }

@app.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """Health check with database status."""
    try:
        db.execute(text("SELECT 1"))
        tasks_count = db.query(TaskModel).count()
        return {
            "status": "healthy",
            "database": "connected",
            "tasks_count": tasks_count
        }
    except Exception as e:
        return {"status": "unhealthy", "database": str(e)}

@app.get("/tasks", response_model=List[Task])
async def get_tasks(
    status: Optional[TaskStatus] = None,
    priority: Optional[TaskPriority] = None,
    assignee: Optional[str] = None,
    db: Session = Depends(get_db)
) -> List[Task]:
    """
    Get all tasks with optional filtering.

    Query parameters:
    - status: Filter by task status (todo, in_progress, done)
    - priority: Filter by priority (low, medium, high)
    - assignee: Filter by assignee email
    """
    query = db.query(TaskModel)

    # Apply filters
    if status:
        query = query.filter(TaskModel.status == status)
    if priority:
        query = query.filter(TaskModel.priority == priority)
    if assignee:
        query = query.filter(TaskModel.assignee == assignee)

    return query.all()


@app.get("/tasks/{task_id}", response_model=Task)
async def get_task(task_id: str, db: Session = Depends(get_db)) -> Task:
    """Get a single task by ID."""
    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return task


@app.post("/tasks", response_model=Task, status_code=201)
async def create_task(task_data: TaskCreate, db: Session = Depends(get_db)) -> Task:
    """Create a new task."""
    # Validate title is not empty
    if not task_data.title or not task_data.title.strip():
        raise HTTPException(status_code=422, detail="Title cannot be empty")

    # Create new task with auto-generated UUID
    task_id = str(uuid.uuid4())

    task = TaskModel(
        id=task_id,
        title=task_data.title,
        description=task_data.description,
        status=task_data.status,
        priority=task_data.priority,
        assignee=task_data.assignee,
        due_date=task_data.due_date,
    )

    db.add(task)
    db.commit()
    db.refresh(task)
    logger.info(f"Task created successfully: {task_id}")
    return task


@app.put("/tasks/{task_id}", response_model=Task)
async def update_task(
    task_id: str,
    updates: TaskUpdate,
    db: Session = Depends(get_db)
) -> Task:
    """
    Update an existing task (partial update supported).

    TODO (TP 1 - Exercice 2) : écrire cette fonction.

    Comportement attendu (c'est ce que vos tests test_update_* doivent vérifier) :
    - 404 si la tâche n'existe pas (même message que get_task) ;
    - seuls les champs envoyés par le client sont modifiés, les autres restent identiques ;
    - created_at ne change pas, updated_at prend la date actuelle ;
    - renvoie la tâche mise à jour.

    Indices :
    - create_task() montre comment construire une Task ;
    - updates.model_dump(exclude_unset=True) renvoie un dictionnaire contenant
        uniquement les champs envoyés, par exemple {"status": "done"}.
    """
    # TODO: Votre code ici
    # raise HTTPException(status_code=501, detail="Update not implemented yet - complete this function!")
    
    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")

    update_values = updates.model_dump(exclude_unset=True)
    for field, value in update_values.items():
        setattr(task, field, value)

    task.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(task)
    return task


@app.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: str, db: Session = Depends(get_db)):
    """Delete a task by ID."""
    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")

    db.delete(task)
    db.commit()


if __name__ == "__main__":  # pragma: no cover (lancement manuel, pas testé)
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)