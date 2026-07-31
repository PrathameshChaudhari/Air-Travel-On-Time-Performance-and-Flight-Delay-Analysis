from pymongo import MongoClient
from config.settings import MONGO

def get_mongo_client() -> MongoClient:
    host = MONGO["HOST"]
    port = MONGO["PORT"]
    connection_uri = f"mongodb://{host}:{port}"
    return MongoClient(connection_uri)


def get_mongo_db():
    client = get_mongo_client()
    return client[MONGO["DB"]]
