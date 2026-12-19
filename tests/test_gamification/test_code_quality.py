"""
SonarQube Kalite Kapısı (Quality Gate) ve Karmaşıklık Testleri (Hafta 6).

Bu testler, tüm oyunlaştırma kaynak dosyalarındaki fonksiyonların:
  1. Bilişsel karmaşıklığının (Cognitive Complexity) <= 10 olmasını
     (SonarQube varsayılan sınırı 15'tir; daha sıkı eşik uygulanır),
  2. Döngüsel karmaşıklığının (Cyclomatic Complexity) <= 10 olmasını,
  3. `sonar-project.properties` dosyasının doğru yapılandırılmış olmasını
otomatik olarak denetler.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIRS = (
    ROOT / "app" / "core" / "gamification",
    ROOT / "app" / "services" / "gamification",
    ROOT / "app" / "api" / "v1",
)
MAX_COGNITIVE_COMPLEXITY = 10
MAX_CYCLOMATIC_COMPLEXITY = 10


def _cognitive_complexity(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """SonarQube bilişsel karmaşıklık (Cognitive Complexity) hesaplayıcısı."""
    score = 0

    def _visit(node: ast.AST, nesting: int) -> None:
        nonlocal score
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            score += 1 + nesting
            for child in ast.iter_child_nodes(node):
                is_elif = (
                    isinstance(node, ast.If)
                    and child in node.orelse
                    and len(node.orelse) == 1
                    and isinstance(node.orelse[0], ast.If)
                )
                if is_elif:
                    score += 1
                    for sub in ast.iter_child_nodes(child):
                        _visit(sub, nesting + 1)
                else:
                    _visit(child, nesting + 1)
            has_plain_else = (
                isinstance(node, ast.If)
                and bool(node.orelse)
                and not (len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If))
            )
            if has_plain_else:
                score += 1
            return
        if isinstance(node, ast.BoolOp):
            score += 1
        elif isinstance(node, ast.IfExp):
            score += 1 + nesting
        for child in ast.iter_child_nodes(node):
            _visit(child, nesting)

    for child in ast.iter_child_nodes(func_node):
        _visit(child, 0)
    return score


def _cyclomatic_complexity(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """McCabe döngüsel karmaşıklık (Cyclomatic Complexity) hesaplayıcısı."""
    complexity = 1
    for node in ast.walk(func_node):
        if isinstance(
            node,
            (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension),
        ):
            complexity += 1
        elif isinstance(node, ast.BoolOp):
            complexity += len(node.values) - 1
    return complexity


def _iter_source_functions():
    for directory in SOURCE_DIRS:
        for path in sorted(directory.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield path.relative_to(ROOT), node


class TestSonarQualityGate:
    def test_cognitive_complexity_within_limit(self):
        violations = []
        for rel_path, fn in _iter_source_functions():
            score = _cognitive_complexity(fn)
            if score > MAX_COGNITIVE_COMPLEXITY:
                violations.append(f"{rel_path}:{fn.lineno} {fn.name}() -> {score}")
        assert violations == [], f"Bilişsel karmaşıklık > {MAX_COGNITIVE_COMPLEXITY}: {violations}"

    def test_cyclomatic_complexity_within_limit(self):
        violations = []
        for rel_path, fn in _iter_source_functions():
            score = _cyclomatic_complexity(fn)
            if score > MAX_CYCLOMATIC_COMPLEXITY:
                violations.append(f"{rel_path}:{fn.lineno} {fn.name}() -> {score}")
        assert violations == [], f"Döngüsel karmaşıklık > {MAX_CYCLOMATIC_COMPLEXITY}: {violations}"

    def test_sonar_project_properties_configured(self):
        props_file = ROOT / "sonar-project.properties"
        assert props_file.is_file(), "sonar-project.properties bulunamadı"
        content = props_file.read_text(encoding="utf-8")
        props = dict(
            line.split("=", 1)
            for line in content.splitlines()
            if "=" in line and not line.lstrip().startswith("#")
        )
        # Analiz tüm projeyi kapsar; oyunlaştırma klasörleri app/ altında kalır.
        assert props["sonar.projectKey"] == "zeynepakrds_book-reads"
        assert "app" in props["sonar.sources"].split(",")
        assert "tests" in props["sonar.tests"].split(",")
        assert props["sonar.python.coverage.reportPaths"] == "coverage.xml"
