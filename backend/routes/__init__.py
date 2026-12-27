from typing import Annotated

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import session_dependency

DB = Annotated[Session, Depends(session_dependency)]


def write_lock(db):
    db.execute(text("BEGIN IMMEDIATE"))
