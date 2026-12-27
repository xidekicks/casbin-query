from importlib.metadata import version

from ._batch import batch_enforce
from .errors import UnsupportedPolicyError

__version__ = version("casbin-query")
__all__ = ["UnsupportedPolicyError", "batch_enforce"]
