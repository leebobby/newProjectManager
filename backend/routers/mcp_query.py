"""Dedicated authenticated, bounded, database-enforced read-only business API."""
from fastapi import APIRouter, Depends, Query as URLQuery
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from auth import get_current_user
from database import engine
from mcp_query import Query, catalog, execute, fail


router = APIRouter(prefix="/api/mcp-query", tags=["mcp-query"])


def read_session():
    with engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("PRAGMA query_only=ON")
        session = Session(bind=connection, autoflush=False)
        try:
            yield session
        finally:
            session.close()
            connection.rollback()
            if connection.dialect.name == "sqlite":
                try:
                    connection.exec_driver_sql("PRAGMA query_only=OFF")
                    connection.rollback()
                except SQLAlchemyError:
                    connection.invalidate()


@router.get("/catalog")
def get_catalog(module: str = URLQuery("", max_length=64), source: str = URLQuery("", max_length=64),
                user=Depends(get_current_user)):
    return catalog(user, module, source)


@router.post("/query")
def query(payload: Query, db: Session = Depends(read_session), user=Depends(get_current_user)):
    try:
        return execute(db, payload, user)
    except SQLAlchemyError:
        fail("QUERY_UNAVAILABLE", "数据库查询失败，请检查后端版本、迁移和服务日志。", 503)
