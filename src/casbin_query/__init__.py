"""Turn Casbin policies into database filters."""

from ._batch import batch_enforce
from .errors import UnsupportedPolicyError

__version__ = "0.1.0.dev0"
__all__ = ["UnsupportedPolicyError", "batch_enforce"]
