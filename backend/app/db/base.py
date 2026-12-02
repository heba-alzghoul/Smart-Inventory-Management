"""Shared SQLAlchemy declarative base.

ORM models will inherit from this base in a later backend phase.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
