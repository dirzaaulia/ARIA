"""Pillar 1 & 2 Industry Harness tasks (SWE-bench + Terminal-Bench)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HarnessTask:
    task_id: str
    pillar: str
    title: str
    prompt: str
    files: dict[str, str]
    hidden_test_file: str
    hidden_test_code: str
    reference_patch: dict[str, str]
    max_steps: int = 10


CORE_HARNESS_TASKS: tuple[HarnessTask, ...] = (
    HarnessTask(
        task_id="swe-1",
        pillar="swe_bench",
        title="Multi-file cart discount clamp & rounding",
        prompt=(
            "Fix `pricing.py` and `cart.py` so `apply_discount(price, pct)` clamps pct to [0, 100] "
            "and rounds to 2 decimals, and `cart_total(items, pct)` never returns negative."
        ),
        files={
            "pricing.py": (
                "def apply_discount(price: float, pct: float) -> float:\n"
                "    return price - (price * pct / 100)\n"
            ),
            "cart.py": (
                "from pricing import apply_discount\n\n"
                "def cart_total(prices: list[float], pct: float) -> float:\n"
                "    return sum(apply_discount(p, pct) for p in prices)\n"
            ),
        },
        hidden_test_file="test_hidden_swe1.py",
        hidden_test_code=(
            "from cart import cart_total\nfrom pricing import apply_discount\n"
            "def test_clamp():\n"
            "    assert apply_discount(10.0, 150) == 0.0\n"
            "    assert apply_discount(10.0, -20) == 10.0\n"
            "    assert apply_discount(19.99, 15) == 16.99\n"
            "    assert cart_total([10.0, 20.0], 50) == 15.0\n"
        ),
        reference_patch={
            "pricing.py": (
                "def apply_discount(price: float, pct: float) -> float:\n"
                "    clamped = max(0.0, min(100.0, pct))\n"
                "    return round(max(0.0, price * (1.0 - clamped / 100.0)), 2)\n"
            ),
            "cart.py": (
                "from pricing import apply_discount\n\n"
                "def cart_total(prices: list[float], pct: float) -> float:\n"
                "    return round(max(0.0, sum(apply_discount(p, pct) for p in prices)), 2)\n"
            ),
        },
    ),
    HarnessTask(
        task_id="swe-2",
        pillar="swe_bench",
        title="Retry helper off-by-one attempts bug",
        prompt="Fix `retry.py` so `run_with_retries(fn, max_retries=2)` tries initial + 2 retries.",
        files={
            "retry.py": (
                "def run_with_retries(fn, max_retries: int = 2):\n"
                "    for _ in range(max_retries):\n"
                "        try:\n"
                "            return fn()\n"
                "        except RuntimeError:\n"
                "            pass\n"
                "    raise RuntimeError('exhausted')\n"
            ),
        },
        hidden_test_file="test_hidden_swe2.py",
        hidden_test_code=(
            "from retry import run_with_retries\n"
            "def test_attempts():\n"
            "    calls = 0\n"
            "    def f():\n"
            "        nonlocal calls\n"
            "        calls += 1\n"
            "        if calls < 3:\n"
            "            raise RuntimeError('fail')\n"
            "        return 'ok'\n"
            "    assert run_with_retries(f, 2) == 'ok'\n"
            "    assert calls == 3\n"
        ),
        reference_patch={
            "retry.py": (
                "def run_with_retries(fn, max_retries: int = 2):\n"
                "    for attempt in range(max_retries + 1):\n"
                "        try:\n"
                "            return fn()\n"
                "        except RuntimeError:\n"
                "            if attempt == max_retries:\n"
                "                raise\n"
                "    raise RuntimeError('exhausted')\n"
            ),
        },
    ),
    HarnessTask(
        task_id="swe-3",
        pillar="swe_bench",
        title="URL normalizer trailing slash & scheme bug",
        prompt="Fix `url_utils.py` so `normalize_base(url)` lowercases scheme+host and strips trailing `/`.",
        files={"url_utils.py": "def normalize_base(url: str) -> str:\n    return url.strip()\n"},
        hidden_test_file="test_hidden_swe3.py",
        hidden_test_code=(
            "from url_utils import normalize_base\n"
            "def test_norm():\n"
            "    assert normalize_base('HTTPS://Example.COM:8080///') == 'https://example.com:8080'\n"
        ),
        reference_patch={
            "url_utils.py": (
                "from urllib.parse import urlparse\n"
                "def normalize_base(url: str) -> str:\n"
                "    u = urlparse(url.strip())\n"
                "    return f'{u.scheme.lower()}://{u.netloc.lower()}'.rstrip('/')\n"
            ),
        },
    ),
    HarnessTask(
        task_id="term-1",
        pillar="terminal_bench",
        title="Fix broken Python package import path",
        prompt="Fix `appcore/__init__.py` & `appcore/calc.py` so `from appcore.calc import mul` returns a*b.",
        files={"appcore/calc.py": "def mul(a: int, b: int) -> int:\n    return a + b\n"},
        hidden_test_file="test_hidden_term1.py",
        hidden_test_code="from appcore.calc import mul\ndef test_mul():\n    assert mul(3, 4) == 12\n",
        reference_patch={
            "appcore/__init__.py": "",
            "appcore/calc.py": "def mul(a: int, b: int) -> int:\n    return a * b\n",
        },
    ),
    HarnessTask(
        task_id="term-2",
        pillar="terminal_bench",
        title="JSONL log aggregator & CLI output repair",
        prompt="Fix `summarize.py` so `summarize('events.jsonl', dst)` counts only `level == 'ERROR'`.",
        files={
            "events.jsonl": (
                '{"level":"INFO","msg":"ok"}\n'
                '{"level":"ERROR","msg":"db"}\n'
                '{"level":"ERROR","msg":"timeout"}\n'
            ),
            "summarize.py": (
                "import json\n"
                "def summarize(src: str, dst: str) -> None:\n"
                "    lines = open(src).read().splitlines()\n"
                "    open(dst, 'w').write(json.dumps({'errors': len(lines)}))\n"
            ),
        },
        hidden_test_file="test_hidden_term2.py",
        hidden_test_code=(
            "import json\nfrom summarize import summarize\n"
            "def test_sum(tmp_path):\n"
            "    out = tmp_path / 's.json'\n"
            "    summarize('events.jsonl', str(out))\n"
            "    assert json.loads(out.read_text()) == {'errors': 2}\n"
        ),
        reference_patch={
            "summarize.py": (
                "import json\n"
                "def summarize(src: str, dst: str) -> None:\n"
                "    lines = open(src).read().splitlines()\n"
                "    errs = sum(1 for ln in lines if ln.strip() and json.loads(ln).get('level') == 'ERROR')\n"
                "    open(dst, 'w').write(json.dumps({'errors': errs}))\n"
            ),
        },
    ),
    HarnessTask(
        task_id="term-3",
        pillar="terminal_bench",
        title="Syntax & runtime repair in CLI entrypoint",
        prompt="Fix `cli_tool.py` so `parse_port(['--port', '8765'])` returns integer `8765`.",
        files={
            "cli_tool.py": (
                "def parse_port(argv: list[str]) -> int:\n"
                "    idx = argv.index('--port')\n"
                "    return argv[idx]\n"
            ),
        },
        hidden_test_file="test_hidden_term3.py",
        hidden_test_code=(
            "from cli_tool import parse_port\ndef test_port():\n"
            "    assert parse_port(['--port', '8765']) == 8765\n"
        ),
        reference_patch={
            "cli_tool.py": (
                "def parse_port(argv: list[str]) -> int:\n"
                "    return int(argv[argv.index('--port') + 1])\n"
            ),
        },
    ),
)
