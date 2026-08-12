"""SQLite 数据库连接管理。

使用 SQLModel（SQLAlchemy + Pydantic）管理数据库。
"""

from pathlib import Path

from sqlalchemy.orm import sessionmaker as sa_sessionmaker
from sqlmodel import Session, SQLModel, create_engine

from config import settings


def _ensure_db_dir() -> None:
    db_file = Path(settings.db_file)
    db_file.parent.mkdir(parents=True, exist_ok=True)


_ensure_db_dir()
engine = create_engine(
    f"sqlite:///{settings.db_file}",
    echo=False,
    connect_args={"check_same_thread": False},
)

# 会话工厂：用 SQLAlchemy 的 sessionmaker，指定 class_=Session
SessionLocal = sa_sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


def init_db() -> None:
    """初始化数据库，创建所有表。提前导入 schemas 让 SQLModel 注册模型。"""
    from app.models import schemas  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session() -> Session:
    """获取数据库会话，用于依赖注入。"""
    with SessionLocal() as session:
        yield session
