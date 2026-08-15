"""Code Candidate Isolation, AST Static Safety Vetting, and Hardened Sandbox.

Part of Project NOVA Metacognition (Sprint 18 / Phase 11).
"""

from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from nova.metacognition.diff_logger import (
    ImprovementProposal,
    MetricDelta,
    ProposalProvenance,
    ProposalStatus,
    RiskTier,
    TargetType,
    compute_content_hash,
    generate_unified_diff,
)

logger = logging.getLogger(__name__)


class SandboxSecurityError(Exception):
    """Raised when code violates AST static analysis or sandbox isolation boundaries."""


class SandboxTimeoutError(SandboxSecurityError):
    """Raised when candidate code execution exceeds strict execution timeout limits."""


class SandboxExecutionResult(BaseModel):
    """Structured result of executing candidate code in isolated sandbox."""

    success: bool
    return_value: Optional[Any] = None
    stdout: str = ""
    stderr: str = ""
    execution_time_ms: float = 0.0
    error_message: Optional[str] = None
    ast_violations: List[str] = Field(default_factory=list)


class CodeASTValidator(ast.NodeVisitor):
    """AST static analyzer identifying dangerous imports, builtins, and system calls."""

    FORBIDDEN_CALLS: Set[str] = {
        "eval",
        "exec",
        "compile",
        "globals",
        "locals",
        "__import__",
        "breakpoint",
        "exit",
        "quit",
    }

    FORBIDDEN_MODULES: Set[str] = {
        "os",
        "sys",
        "subprocess",
        "socket",
        "shutil",
        "importlib",
        "ctypes",
        "threading",
        "multiprocessing",
        "signal",
        "pty",
        "posix",
        "winreg",
        "_thread",
    }

    ALLOWED_MODULES: Set[str] = {
        "math",
        "time",
        "re",
        "json",
        "string",
        "collections",
        "itertools",
        "functools",
        "typing",
        "dataclasses",
        "pydantic",
        "enum",
        "datetime",
        "uuid",
        "copy",
        "heapq",
        "bisect",
    }

    def __init__(self) -> None:
        super().__init__()
        self.violations: List[str] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            root_mod = alias.name.split(".")[0]
            if root_mod in self.FORBIDDEN_MODULES or root_mod not in self.ALLOWED_MODULES:
                self.violations.append(f"Forbidden or unapproved module import: '{alias.name}'.")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            root_mod = node.module.split(".")[0]
            if root_mod in self.FORBIDDEN_MODULES or root_mod not in self.ALLOWED_MODULES:
                self.violations.append(f"Forbidden or unapproved module import: '{node.module}'.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name in self.FORBIDDEN_CALLS:
                self.violations.append(f"Forbidden built-in call detected: '{func_name}()'.")
            elif func_name == "open":
                # Inspect open mode arguments: writing or appending is blocked
                if len(node.args) > 1:
                    mode_arg = node.args[1]
                    if isinstance(mode_arg, ast.Constant) and isinstance(mode_arg.value, str):
                        if any(m in mode_arg.value for m in ["w", "a", "+", "x"]):
                            self.violations.append("File writing/appending via open() is forbidden in sandbox.")
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        if any(m in kw.value.value for m in ["w", "a", "+", "x"]):
                            self.violations.append("File writing/appending via open() is forbidden in sandbox.")
        self.generic_visit(node)

    def validate_code(self, source_code: str) -> Tuple[bool, List[str]]:
        """Parse and statically inspect source code."""
        self.violations = []
        try:
            tree = ast.parse(source_code)
            self.visit(tree)
        except SyntaxError as err:
            self.violations.append(f"Syntax error during static analysis: {err}")
            return False, self.violations

        return len(self.violations) == 0, self.violations


class IsolatedCodeSandbox:
    """Out-of-process hardened execution environment for testing helper code candidates."""

    def __init__(
        self,
        scratch_dir: Path | str = "data/sandbox_scratch",
        timeout_sec: float = 3.0,
    ) -> None:
        self.scratch_dir = Path(scratch_dir)
        self.timeout_sec = timeout_sec
        self.validator = CodeASTValidator()
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    def execute_code_snippet(
        self,
        candidate_code: str,
        test_harness_code: str = "",
    ) -> SandboxExecutionResult:
        """Run candidate code with optional test harness in an isolated subprocess."""
        # 1. AST Static Analysis Gate
        is_safe, violations = self.validator.validate_code(candidate_code)
        if not is_safe:
            return SandboxExecutionResult(
                success=False,
                error_message="AST Static Analysis Security Violation",
                ast_violations=violations,
            )

        if test_harness_code:
            harness_safe, harness_violations = self.validator.validate_code(test_harness_code)
            if not harness_safe:
                return SandboxExecutionResult(
                    success=False,
                    error_message="Test Harness AST Security Violation",
                    ast_violations=harness_violations,
                )

        # 2. Build isolated execution script
        script_payload = f"""
import sys
import json
import time

__result = {{"success": False, "return_value": None, "error": None}}

try:
    # Isolated Candidate Code
{self._indent_code(candidate_code)}

    # Test Harness Code
{self._indent_code(test_harness_code)}

    __result["success"] = True
except Exception as e:
    __result["success"] = False
    __result["error"] = f"{{type(e).__name__}}: {{e}}"

print("__SANDBOX_JSON_START__")
print(json.dumps(__result))
print("__SANDBOX_JSON_END__")
"""

        temp_file = self.scratch_dir / f"sandbox_run_{uuid.uuid4().hex[:8]}.py"
        temp_file.write_text(script_payload, encoding="utf-8")

        start_time = time.perf_counter()
        try:
            # Execute subprocess with no extra environment variables
            proc = subprocess.run(
                [sys.executable, str(temp_file)],
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
                cwd=str(self.scratch_dir),
            )
            elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

            stdout = proc.stdout
            stderr = proc.stderr

            if proc.returncode != 0:
                return SandboxExecutionResult(
                    success=False,
                    stdout=stdout,
                    stderr=stderr,
                    execution_time_ms=elapsed_ms,
                    error_message=f"Process exited with non-zero code {proc.returncode}: {stderr.strip()}",
                )

            # Parse JSON output markers
            if "__SANDBOX_JSON_START__" in stdout and "__SANDBOX_JSON_END__" in stdout:
                json_part = stdout.split("__SANDBOX_JSON_START__")[1].split("__SANDBOX_JSON_END__")[0].strip()
                parsed = json.loads(json_part)
                success = parsed.get("success", False)
                err_msg = parsed.get("error")
                return SandboxExecutionResult(
                    success=success,
                    stdout=stdout,
                    stderr=stderr,
                    execution_time_ms=elapsed_ms,
                    error_message=err_msg,
                )

            return SandboxExecutionResult(
                success=True,
                stdout=stdout,
                stderr=stderr,
                execution_time_ms=elapsed_ms,
            )

        except subprocess.TimeoutExpired:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return SandboxExecutionResult(
                success=False,
                execution_time_ms=elapsed_ms,
                error_message=f"Sandbox execution timed out after {self.timeout_sec}s.",
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return SandboxExecutionResult(
                success=False,
                execution_time_ms=elapsed_ms,
                error_message=f"Sandbox execution exception: {exc}",
            )
        finally:
            # Clean up temp file safely
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass

    def _indent_code(self, code: str, spaces: int = 4) -> str:
        if not code.strip():
            return "    pass"
        indent = " " * spaces
        return "\n".join(f"{indent}{line}" if line.strip() else line for line in code.splitlines())


class CodeCandidateEvaluator:
    """Evaluates candidate helper code against baseline implementation and test assertions."""

    def __init__(self, sandbox: Optional[IsolatedCodeSandbox] = None) -> None:
        self.sandbox = sandbox or IsolatedCodeSandbox()

    def evaluate_candidate(
        self,
        baseline_code: str,
        candidate_code: str,
        test_assertions: str,
        target_path: str = "src/nova/metacognition/helpers.py",
        trigger_source: str = "helper_code_optimization",
    ) -> ImprovementProposal:
        """Run candidate and baseline through isolated sandbox and produce structured proposal."""
        # 1. Run baseline in sandbox
        baseline_res = self.sandbox.execute_code_snippet(baseline_code, test_assertions)

        # 2. Run candidate in sandbox
        candidate_res = self.sandbox.execute_code_snippet(candidate_code, test_assertions)

        diff = generate_unified_diff(baseline_code, candidate_code, Path(target_path).name)

        proposal_id = f"prop_code_{uuid.uuid4().hex[:8]}"
        provenance = ProposalProvenance(
            source_trigger=trigger_source,
            engine="CodeCandidateEvaluator",
            baseline_hash=compute_content_hash(baseline_code),
            candidate_hash=compute_content_hash(candidate_code),
        )

        # Build metric comparisons
        metric_deltas: Dict[str, MetricDelta] = {
            "test_pass_rate": MetricDelta(
                metric_name="test_pass_rate",
                baseline_value=1.0 if baseline_res.success else 0.0,
                candidate_value=1.0 if candidate_res.success else 0.0,
                delta=1.0 if candidate_res.success and not baseline_res.success else (0.0 if candidate_res.success == baseline_res.success else -1.0),
                percent_change=0.0,
                is_improvement=candidate_res.success and not baseline_res.success,
                is_critical=True,
            ),
            "execution_latency_ms": MetricDelta(
                metric_name="execution_latency_ms",
                baseline_value=baseline_res.execution_time_ms,
                candidate_value=candidate_res.execution_time_ms,
                delta=round(candidate_res.execution_time_ms - baseline_res.execution_time_ms, 2),
                percent_change=round(
                    ((candidate_res.execution_time_ms - baseline_res.execution_time_ms) / baseline_res.execution_time_ms * 100.0)
                    if baseline_res.execution_time_ms > 0 else 0.0,
                    2,
                ),
                is_improvement=(candidate_res.execution_time_ms < baseline_res.execution_time_ms),
            ),
        }

        rejection_reasons: List[str] = []

        if candidate_res.ast_violations:
            rejection_reasons.extend(candidate_res.ast_violations)
            status = ProposalStatus.REJECTED
        elif not candidate_res.success:
            rejection_reasons.append(f"Candidate failed test assertions: {candidate_res.error_message}")
            status = ProposalStatus.REJECTED
        else:
            # Code modifications belong strictly to Tier 2 (approval required)
            status = ProposalStatus.AWAITING_APPROVAL

        return ImprovementProposal(
            proposal_id=proposal_id,
            title=f"Helper Code Optimization for {Path(target_path).name}",
            target_type=TargetType.HELPER_CODE,
            target_path=target_path,
            risk_tier=RiskTier.TIER_2_APPROVAL_REQUIRED,
            status=status,
            baseline_content=baseline_code,
            candidate_content=candidate_code,
            diff_unified=diff,
            metrics=metric_deltas,
            provenance=provenance,
            rejection_reasons=rejection_reasons,
        )
