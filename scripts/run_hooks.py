"""Optional integration hooks for `kda.py run`.

The operator run service knows only about stages, attempts, artifacts and
provenance. A caller outside the operator context (the RSI harness) may pass an
implementation of this interface to extend a run with its own validation and
bookkeeping. Hooks receive the raw run inputs/outputs and return plain
dictionaries merged into the attempt ledger and the printed summary.

The core must never import the implementation; the dependency arrow points
from the integration (rsi/) into the operator context.
"""
from __future__ import annotations


class HookError(Exception):
    """A hook rejected the run before the stage command started."""

    def __init__(self, message: str, exit_code: int = 2):
        super().__init__(message)
        self.exit_code = exit_code


class RunHooks:
    """No-op default. All methods are optional for an implementation."""

    def prepare(self, args, base_dir) -> None:
        """Validate/load integration state; raise HookError on failure."""

    def validate_task_contract(self, task_contract) -> list[str]:
        """Problems that make this task package invalid for the caller."""
        return []

    def aa_estimator(self) -> str | None:
        """A/A estimator the caller pre-registered, if any."""
        return None

    def inspect(self, result, args, task_contract, attempt,
                ledger_entry) -> dict:
        """Return {'ok': bool, 'ledger': dict, 'summary': dict}."""
        return {"ok": True, "ledger": {}, "summary": {}}

    def finalize(self, ledger_entry) -> bool:
        """Append integration-level records after the entry is built."""
        return True