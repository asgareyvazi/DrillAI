"""Dependency boundary tests for reusable product/core packages."""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE_ROOT = Path(__file__).parents[2] / "src" / "drillai"
CORE_PACKAGES = ("ai", "rag", "engines", "units", "documents", "ingestion", "assistant")
FORBIDDEN_ROOTS = (
    "api",
    "security",
    "observability",
    "telemetry",
    "twin",
    "workflow",
    "operations",
    "engineering",
    "drilling",
)


def _absolute_imports(source: str, package: str) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                module = node.module or ""
                prefix = "drillai." + package
                if node.level > 1:
                    prefix = "drillai." + ".".join(package.split(".")[: max(0, len(package.split(".")) - node.level + 1)])
                imported = f"{prefix}.{module}" if module else prefix
            else:
                imported = node.module or ""
            found.append((node.lineno, imported))
    return found


def test_core_packages_do_not_import_frozen_areas() -> None:
    violations: list[str] = []
    for package in CORE_PACKAGES:
        package_root = SOURCE_ROOT / package
        for path in sorted(package_root.rglob("*.py")):
            if package == "ingestion" and path.name.startswith("ocr"):
                continue
            for line, imported in _absolute_imports(path.read_text(encoding="utf-8"), package):
                for forbidden in FORBIDDEN_ROOTS:
                    if imported in {f"drillai.{forbidden}", f"drillai.{forbidden}."} or imported.startswith(
                        f"drillai.{forbidden}."
                    ):
                        violations.append(f"{path.relative_to(SOURCE_ROOT)}:{line}: {imported}")
    assert not violations, "core packages import frozen areas:\n" + "\n".join(violations)


def test_assistant_contract_imports_without_api_or_frozen_packages() -> None:
    import subprocess
    import sys

    code = (
        "import sys; from drillai.assistant import Answer; "
        "forbidden = ('drillai.api', 'drillai.security', 'drillai.observability', "
        "'drillai.telemetry', 'drillai.twin', 'drillai.workflow', 'drillai.operations', "
        "'drillai.engineering', 'drillai.drilling'); "
        "loaded = sorted(name for name in sys.modules if any(name == root or name.startswith(root + '.') "
        "for root in forbidden)); "
        "print(loaded); raise SystemExit(bool(loaded))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=SOURCE_ROOT.parents[1],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "[]"
