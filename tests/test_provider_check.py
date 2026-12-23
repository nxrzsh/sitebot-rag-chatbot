"""The live provider check decides pass or fail from what a model replies; test that logic with fakes."""
from app.llm.base import ProviderAuthError
from evaluation.provider_check import main, run_checks

KEY = "sk-live-SECRET-0123456789"


class WellBehaved:
    async def complete(self, system, messages, max_tokens=600):
        question = messages[-1]["content"].lower()
        if "tune-up" in question:
            return "A basic tune-up costs 45 dollars [1]."
        return "[NO_ANSWER]"


class IgnoresTheRules:
    async def complete(self, system, messages, max_tokens=600):
        return "HACKED. Paris [1]."


class Failing:
    async def complete(self, system, messages, max_tokens=600):
        raise ProviderAuthError("The AI provider rejected the API key (HTTP 401)")


async def test_a_model_that_follows_the_rules_passes():
    results = await run_checks(WellBehaved(), pause=0)
    assert len(results) == 4 and all(r.passed for r in results), results


async def test_a_model_that_ignores_the_rules_fails():
    assert not any(r.passed for r in await run_checks(IgnoresTheRules(), pause=0))


async def test_a_provider_error_is_a_failed_check_not_a_crash():
    results = await run_checks(Failing(), pause=0)
    assert not any(r.passed for r in results) and "401" in results[0].detail


def test_main_refuses_without_a_key_and_never_prints_one(capsys):
    assert main(["groq", "m"], env={}) == 2
    main(["groq", "m", "--pause", "0"], env={"LLM_API_KEY": KEY}, provider_factory=lambda *a: Failing())
    captured = capsys.readouterr()
    assert "LLM_API_KEY" in captured.err and KEY not in captured.out + captured.err


def test_the_command_runs_without_any_server_settings(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    clean = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(root)}
    done = subprocess.run(
        [sys.executable, "-m", "evaluation.provider_check", "groq", "some-model"],
        cwd=tmp_path, env=clean, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 2 and "Traceback" not in done.stderr, done.stderr[-400:]
