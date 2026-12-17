"""Flask-PyMongo extension object + a helper that returns the active database."""
from flask_pymongo import PyMongo

mongo = PyMongo()  # initialised in app.py with mongo.init_app(app)


def get_db():
    """Return the database named in MONGO_URI (falls back to 'portfolio_vault')."""
    return mongo.db if mongo.db is not None else mongo.cx["portfolio_vault"]
