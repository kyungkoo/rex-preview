"""Load a fresh copy of the extensionless CLI with isolated module caches."""
import importlib.machinery
import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(REPO, "rex-preview")


def load_rex_preview():
    loader = importlib.machinery.SourceFileLoader("rex_preview", BIN)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod
