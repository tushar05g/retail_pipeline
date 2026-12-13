from sqlalchemy import create_engine

from pipeline import config

engine = create_engine(config.DB_URL, pool_pre_ping=True, pool_size=5)


def get_conn():
    # one connection per request, closed afterwards
    with engine.connect() as conn:
        yield conn
