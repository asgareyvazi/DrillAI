#!/usr/bin/env python3
"""Supply-chain, GitHub Actions SHA-pinning, and secret-leakage verification gate (CP24).

Executed in CI and locally to certify:
1. All GitHub Actions `uses:` directives in `.github/workflows/ci.yml` are pinned to full 40-char commit SHAs.
2. Zero `continue-on-error: true` directives exist in `.github/workflows/ci.yml`.
3. No private keys, cloud/API credentials, or frontend bundle tokens appear in tracked, untracked, or ignored workspace text files (excluding generated dependency/build/cache trees) or `frontend/dist`.
4. `pip-audit` reports zero known vulnerabilities in the Python environment.
5. Full frontend `npm audit --audit-level=moderate` and production `npm audit --omit=dev --audit-level=high` report no moderate-or-higher issues (including development tooling) and no high/critical production issues.
6. `SECURITY.md` and `docs/SECURITY_MODEL.md` are present and complete.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SHA_PIN_RE = re.compile(r"^\s*-?\s*uses:\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@([0-9a-f]{40})\s+#\s*v\d+")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*(.+)$")

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("pem_private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("aws_access_key_id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\b(?:ghp_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{50,})\b")),
    ("openai_live_key", re.compile(r"\bsk-proj-[0-9A-Za-z_-]{32,}\b")),
    ("anthropic_live_key", re.compile(r"\bsk-ant-api03-[0-9A-Za-z_-]{32,}\b")),
]

BUNDLE_FORBIDDEN_TOKENS = (
    "drillai-e2e-token",
    "VITE_API_TOKEN",
    "VITE_SECRET",
    "VITE_PRIVATE",
    "VITE_MASTER_KEY",
    "DRILLAI_SECRET_MASTER_KEY",
)

GENERATED_PATH_PARTS = {
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    "coverage",
    "htmlcov",
}


def verify_workflow_sha_pinning() -> list[str]:
    workflow_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    if not workflow_path.is_file():
        raise RuntimeError(f"Missing workflow file: {workflow_path}")
    pinned: list[str] = []
    for lineno, line in enumerate(workflow_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "continue-on-error:" in stripped and "true" in stripped.lower():
            raise RuntimeError(f"Forbidden continue-on-error: true at ci.yml:{lineno}: {line}")
        m_uses = USES_LINE_RE.match(line)
        if m_uses:
            m_pin = SHA_PIN_RE.match(line)
            if not m_pin:
                raise RuntimeError(
                    f"Unpinned or uncommented GitHub Action at ci.yml:{lineno}: {line.strip()} "
                    "(must use owner/repo@<40-char-sha> # vX.Y.Z)"
                )
            pinned.append(f"{m_pin.group(1)}@{m_pin.group(2)}")
    if not pinned:
        raise RuntimeError("No `uses:` directives found in .github/workflows/ci.yml")
    return pinned


def verify_no_leaked_secrets() -> int:
    tracked_and_unignored = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    ignored = subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard"],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    workspace_paths = set(tracked_and_unignored.stdout.splitlines()) | set(ignored.stdout.splitlines())
    workspace_files = []
    for rel in workspace_paths:
        if not rel.strip():
            continue
        relative_path = Path(rel)
        if GENERATED_PATH_PARTS.intersection(relative_path.parts):
            continue
        workspace_files.append(REPO_ROOT / relative_path)
    scanned = 0
    for path in workspace_files:
        if not path.is_file():
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".woff", ".woff2", ".ico", ".pdf"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        for rule_name, pattern in SECRET_PATTERNS:
            match = pattern.search(text)
            if match:
                raise RuntimeError(
                    f"Secret scan violation ({rule_name}) in workspace file {path.relative_to(REPO_ROOT)}"
                )

    dist_dir = REPO_ROOT / "frontend" / "dist"
    if dist_dir.is_dir():
        for asset in dist_dir.rglob("*"):
            if not asset.is_file() or asset.suffix.lower() not in {".js", ".mjs", ".css", ".html"}:
                continue
            content = asset.read_text(encoding="utf-8", errors="ignore")
            for forbidden in BUNDLE_FORBIDDEN_TOKENS:
                if forbidden in content:
                    raise RuntimeError(
                        f"Forbidden token {forbidden!r} found in production bundle {asset.relative_to(REPO_ROOT)}"
                    )
    return scanned


def verify_pip_audit() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "pip_audit", "--progress-spinner", "off"],
        cwd=str(REPO_ROOT / "backend"),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"pip-audit failed (exit={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )


def verify_npm_audit() -> None:
    npm_cmd = shutil.which("npm.cmd") if os.name == "nt" else shutil.which("npm")
    npm_bin = npm_cmd or "npm"
    audits = (
        ("npm audit --audit-level=moderate", [npm_bin, "audit", "--audit-level=moderate"]),
        (
            "npm audit --omit=dev --audit-level=high",
            [npm_bin, "audit", "--omit=dev", "--audit-level=high"],
        ),
    )
    for description, command in audits:
        proc = subprocess.run(
            command,
            cwd=str(REPO_ROOT / "frontend"),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"{description} failed (exit={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )


def verify_security_docs() -> None:
    for rel in ("SECURITY.md", "docs/SECURITY_MODEL.md"):
        p = REPO_ROOT / rel
        if not p.is_file() or p.stat().st_size < 200:
            raise RuntimeError(f"Required security documentation missing or incomplete: {rel}")


# Only standardized identifiers are allowed from tool output into public CI annotations. Audit
# output can contain registry-supplied text, paths, or credentials and is not safe as a workflow
# command. Bounds avoid annotation flooding. Failure never becomes success if diagnostics are absent.
AUDIT_ID_RE = re.compile(
    r"\b(?:CVE-\d{4}-\d{4,}|PYSEC-\d{4}-\d+|GHSA-[23456789cfghjmpqrvwx]{4}-"
    r"[23456789cfghjmpqrvwx]{4}-[23456789cfghjmpqrvwx]{4})\b",
    re.IGNORECASE,
)


def main() -> int:
    checks = (
        ("workflow_pinning", verify_workflow_sha_pinning),
        ("secret_scan", verify_no_leaked_secrets),
        ("security_docs", verify_security_docs),
        ("pip_audit", verify_pip_audit),
        ("npm_audit", verify_npm_audit),
    )
    results: dict[str, str] = {}
    observations: dict[str, object] = {}
    failed = False
    for name, check in checks:
        try:
            observations[name] = check()
            results[name] = "pass"
        except Exception as exc:
            failed = True
            results[name] = "fail"
            # IDs only, never free-form subprocess output or exception messages in annotations.
            identifiers = sorted(set(AUDIT_ID_RE.findall(str(exc))))[:20] if name in {"pip_audit", "npm_audit"} else []
            detail = f"{name} failed ({type(exc).__name__})"
            if identifiers:
                detail += "; reported identifiers: " + ", ".join(identifiers)
            print(detail, file=sys.stderr)
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print(f"::error title=Supply-chain check failed::{detail}")
    summary = {
        "status": "SUPPLY_CHAIN_AND_SECRET_SCAN_FAILED" if failed else "SUPPLY_CHAIN_AND_SECRET_SCAN_OK",
        "checks": results,
    }
    if results.get("workflow_pinning") == "pass":
        summary["pinned_actions_count"] = len(observations["workflow_pinning"])
    if results.get("secret_scan") == "pass":
        summary["scanned_workspace_files"] = observations["secret_scan"]
    if results.get("pip_audit") == "pass":
        summary["pip_audit"] = "pass"
    if results.get("npm_audit") == "pass":
        summary["npm_audit_all_moderate"] = "pass"
        summary["npm_audit_prod_high"] = "pass"
    print(json.dumps(summary, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
