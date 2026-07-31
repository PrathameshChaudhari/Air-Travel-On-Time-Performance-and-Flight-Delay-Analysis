from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from config.settings import POSTGRES

def get_postgres_engine() -> Engine:
    
    user = POSTGRES["USER"]
    password = POSTGRES["PASSWORD"]
    host = POSTGRES["HOST"]
    port = POSTGRES["PORT"]
    db_name = POSTGRES["DB"]

    connection_url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db_name}"
    return create_engine(connection_url, future=True)
