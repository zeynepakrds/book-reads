"""
Paket standardı testleri (Hafta 3 hedefi):
  * Saf Python: çekirdek modüller yalnızca standart kütüphaneyi kullanır
    (FastAPI, SQLAlchemy vb. yok).
  * Dışa açılan tüm fonksiyon ve sınıflarda docstring ve tam tip ipuçları vardır.
"""
import ast
import inspect
import os
import sys

import app.core.gamification as gamification
from app.core.gamification import (
    badge_evaluator,
    config_loader,
    constants,
    level_engine,
    streak_engine,
    xp_engine,
)

MODULES = [
    config_loader,
    constants,
    xp_engine,
    streak_engine,
    level_engine,
    badge_evaluator,
    gamification,
]
PACKAGE_DIR = os.path.dirname(gamification.__file__)


def _imported_top_level_names(module):
    tree = ast.parse(inspect.getsource(module))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


class TestDomainPurity:
    def test_core_modules_only_import_standard_library(self):
        for module in MODULES:
            for name in _imported_top_level_names(module):
                assert name in sys.stdlib_module_names, f"{module.__name__} -> {name}"

    def test_simulator_only_imports_standard_library_too(self):
        from app.core.gamification import simulator
        for name in _imported_top_level_names(simulator):
            assert name in sys.stdlib_module_names, name


class TestPublicApiStandards:
    def test_all_exports_exist(self):
        for name in gamification.__all__:
            assert hasattr(gamification, name), name

    def test_every_export_has_a_docstring(self):
        for name in gamification.__all__:
            obj = getattr(gamification, name)
            if inspect.isfunction(obj) or inspect.isclass(obj):
                assert inspect.getdoc(obj), f"{name} için docstring yok"

    def test_every_public_function_has_complete_type_hints(self):
        for name in gamification.__all__:
            obj = getattr(gamification, name)
            if not inspect.isfunction(obj):
                continue
            signature = inspect.signature(obj)
            assert signature.return_annotation is not inspect.Signature.empty, f"{name}: dönüş tipi yok"
            for param in signature.parameters.values():
                assert param.annotation is not inspect.Parameter.empty, f"{name}({param.name}): tip yok"

    def test_documented_functions_describe_arguments_and_errors(self):
        """Hata fırlatabilen fonksiyonların docstring'inde 'Raises' bölümü bulunur."""
        for name in gamification.__all__:
            obj = getattr(gamification, name)
            if not inspect.isfunction(obj):
                continue
            source = inspect.getsource(obj)
            if "raise ValueError" in source:
                assert "Raises:" in inspect.getdoc(obj), f"{name}: Raises bölümü yok"

    def test_modules_have_docstrings(self):
        for module in MODULES:
            assert inspect.getdoc(module), module.__name__
