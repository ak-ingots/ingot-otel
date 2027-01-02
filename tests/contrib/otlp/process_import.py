"""
Run by ``test_import``: ``BLOCKED MODULE`` imports MODULE with the package
BLOCKED missing, and prints the name of the import that failed, or ``ok``.
"""

import importlib
import sys
import typing as t
from importlib.abc import MetaPathFinder


class Missing(MetaPathFinder):
    def __init__(self, name: str) -> None:
        self.name = name

    @t.override
    def find_spec(self, fullname, path, target=None):  # type: ignore[no-untyped-def]
        if fullname == self.name or fullname.startswith(self.name + "."):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


if __name__ == "__main__":
    blocked, module = sys.argv[1:]
    sys.meta_path.insert(0, Missing(blocked))
    try:
        importlib.import_module(module)
    except ImportError as error:
        print(error.name)
    else:
        print("ok")
