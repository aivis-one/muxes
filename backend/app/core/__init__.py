"""The core of the backend: state, database, Redis, errors.

Nothing here is created at import time: ``app.main.create_app`` builds the
state and every request reaches it through FastAPI dependencies
(``app.core.state``).
"""
