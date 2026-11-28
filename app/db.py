import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session
from collections.abc import Iterator

load_dotenv()

database_url = os.environ["DATABASE_URL"]
engine = create_engine(database_url)


class Base(DeclarativeBase):
    pass

def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session