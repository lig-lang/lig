"""lig 言語の処理系。

字句解析（lexer）・構文解析（parser）・実行（interpreter）を分けて置く。
"""

from .errors import LigError
from .interpreter import run_source

__all__ = ["LigError", "run_source"]
