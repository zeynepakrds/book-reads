"""
Uç durum matrisi belgesi (docs/05_edge_case_matrix.md) ile testlerin senkron kalmasını denetler:
  * her satırın kimliği benzersizdir,
  * her test referansı (dosya::sınıf::test) gerçekten vardır,
  * test_edge_cases_*.py içindeki her test tabloda yer alır.
"""
import ast
import re
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
MATRIX = TEST_DIR.parents[1] / "docs" / "05_edge_case_matrix.md"
ROW = re.compile(r"^\| (EC-[A-Z]{2}-\d{2}) \|")
REF = re.compile(r"`([\w]+\.py)::(\w+)::(\w+)`")
CATEGORIES = {"XP", "LV", "ST", "TZ", "SM", "PK"}


def _rows():
    rows = []
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            rows.append((match.group(1), REF.findall(line)))
    return rows


def _defined_tests(filename):
    tree = ast.parse((TEST_DIR / filename).read_text(encoding="utf-8"))
    found = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, ast.FunctionDef):
                    found.add((node.name, member.name))
    return found


class TestMatrixDocumentIsInSyncWithTests:
    def test_matrix_file_exists_and_has_rows(self):
        assert MATRIX.exists()
        assert len(_rows()) >= 100

    def test_row_ids_are_unique_and_cover_all_categories(self):
        ids = [row_id for row_id, _ in _rows()]
        assert len(ids) == len(set(ids))
        assert {row_id.split("-")[1] for row_id in ids} == CATEGORIES

    def test_every_row_points_to_at_least_one_existing_test(self):
        for row_id, refs in _rows():
            assert refs, f"{row_id}: test referansı yok"
            for filename, class_name, test_name in refs:
                assert (class_name, test_name) in _defined_tests(filename), \
                    f"{row_id}: {filename}::{class_name}::{test_name} bulunamadı"

    def test_every_edge_case_test_is_listed_in_the_matrix(self):
        listed = {ref for _, refs in _rows() for ref in refs}
        for path in sorted(TEST_DIR.glob("test_edge_cases_*.py")):
            for class_name, test_name in _defined_tests(path.name):
                if test_name.startswith("test_"):
                    assert (path.name, class_name, test_name) in listed, \
                        f"{path.name}::{class_name}::{test_name} matriste yok"
