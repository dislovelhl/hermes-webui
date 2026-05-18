"""Baseline-harness usercustomize.

Loaded by Python's site.py at interpreter init when this directory is on
PYTHONPATH. Registers a MetaPathFinder that fires when api.streaming is
first imported and patches:
  - api.streaming._get_ai_agent  -> returns MockAIAgent
  - api.streaming.AIAgent        -> MockAIAgent

This is the only seam needed to redirect the real run_agent.AIAgent
reference (which api.streaming aliases via a lazy re-import indirection
at module load).
"""
import importlib.machinery  # noqa: F401  (kept for explicit dependency intent)
import sys

_REPO_ROOT = "/apptoo"
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


_DONE = False


def _install_mock(streaming_module) -> None:
    global _DONE
    try:
        from tests.baseline.mock_adapter import MockAIAgent  # noqa: PLC0415

        def _mock_get_ai_agent():
            return MockAIAgent

        streaming_module._get_ai_agent = _mock_get_ai_agent
        streaming_module.AIAgent = MockAIAgent
        _DONE = True
        sys.stderr.write(
            "[baseline-mock] api.streaming patched: _get_ai_agent -> MockAIAgent\n"
        )
        sys.stderr.flush()
    except Exception as exc:
        sys.stderr.write(f"[baseline-mock] patch failed: {exc!r}\n")
        sys.stderr.flush()


class _BaselinePatchFinder:
    """One-shot wrapping finder. Lets the real loader run, then patches."""

    def find_spec(self, fullname, path=None, target=None):
        if _DONE or fullname != "api.streaming":
            return None
        for finder in sys.meta_path:
            if finder is self:
                continue
            real_find = getattr(finder, "find_spec", None)
            if real_find is None:
                continue
            try:
                spec = real_find(fullname, path, target)
            except Exception:
                spec = None
            if spec is None or spec.loader is None:
                continue
            real_loader = spec.loader
            real_exec = real_loader.exec_module

            def _patched_exec(module, _re=real_exec):
                _re(module)
                _install_mock(module)

            real_loader.exec_module = _patched_exec
            return spec
        return None


if not any(isinstance(f, _BaselinePatchFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _BaselinePatchFinder())
    sys.stderr.write("[baseline-mock] usercustomize hook registered\n")
    sys.stderr.flush()
