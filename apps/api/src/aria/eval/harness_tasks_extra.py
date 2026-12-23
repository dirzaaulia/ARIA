"""Pillar 3 & 4 Industry Harness tasks (BFCL + LiveCodeBench) and combined suite."""

from aria.eval.harness_tasks import CORE_HARNESS_TASKS, HarnessTask

EXTRA_HARNESS_TASKS: tuple[HarnessTask, ...] = (
    HarnessTask(
        task_id="bfcl-1",
        pillar="bfcl",
        title="Multi-file read & exact output synthesis",
        prompt="Read `a.txt` and `b.txt`, then write their integer sum as plain text to `sum.txt`.",
        files={"a.txt": "19\n", "b.txt": "23\n"},
        hidden_test_file="test_hidden_bfcl1.py",
        hidden_test_code=(
            "from pathlib import Path\n"
            "def test_sum():\n"
            "    assert Path('sum.txt').read_text().strip() == '42'\n"
        ),
        reference_patch={"sum.txt": "42\n"},
    ),
    HarnessTask(
        task_id="bfcl-2",
        pillar="bfcl",
        title="Strict JSON schema config generation",
        prompt="Create `config.json` with keys: `mode`='zero_cost', `max_retries`=3, `enabled`=true.",
        files={"README.txt": "Generate config.json\n"},
        hidden_test_file="test_hidden_bfcl2.py",
        hidden_test_code=(
            "import json\nfrom pathlib import Path\n"
            "def test_cfg():\n"
            "    d = json.loads(Path('config.json').read_text())\n"
            "    assert d == {'mode': 'zero_cost', 'max_retries': 3, 'enabled': True}\n"
        ),
        reference_patch={"config.json": '{"mode": "zero_cost", "max_retries": 3, "enabled": true}\n'},
    ),
    HarnessTask(
        task_id="bfcl-3",
        pillar="bfcl",
        title="Targeted edit without touching decoy file",
        prompt="Change `TARGET = 'old'` to `TARGET = 'new'` in `mod_b.py` only; keep `mod_a.py` as-is.",
        files={"mod_a.py": "TARGET = 'old'\n", "mod_b.py": "TARGET = 'old'\n"},
        hidden_test_file="test_hidden_bfcl3.py",
        hidden_test_code=(
            "import mod_a, mod_b\n"
            "def test_targeted():\n"
            "    assert mod_a.TARGET == 'old'\n"
            "    assert mod_b.TARGET == 'new'\n"
        ),
        reference_patch={"mod_b.py": "TARGET = 'new'\n"},
    ),
    HarnessTask(
        task_id="lcb-1",
        pillar="livecodebench",
        title="Merge overlapping intervals",
        prompt="Implement `merge_intervals(intervals: list[list[int]]) -> list[list[int]]` in `algos.py`.",
        files={
            "algos.py": (
                "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
                "    return intervals\n"
            ),
        },
        hidden_test_file="test_hidden_lcb1.py",
        hidden_test_code=(
            "from algos import merge_intervals\n"
            "def test_merge():\n"
            "    assert merge_intervals([]) == []\n"
            "    assert merge_intervals([[5, 7], [1, 3], [2, 6]]) == [[1, 7]]\n"
        ),
        reference_patch={
            "algos.py": (
                "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]:\n"
                "    if not intervals:\n        return []\n"
                "    intervals.sort()\n    res = [intervals[0][:]]\n"
                "    for s, e in intervals[1:]:\n"
                "        if s <= res[-1][1]:\n            res[-1][1] = max(res[-1][1], e)\n"
                "        else:\n            res.append([s, e])\n    return res\n"
            ),
        },
    ),
    HarnessTask(
        task_id="lcb-2",
        pillar="livecodebench",
        title="Directed graph cycle detection",
        prompt="Implement `has_cycle(n: int, edges: list[tuple[int, int]]) -> bool` in `graph.py`.",
        files={
            "graph.py": "def has_cycle(n: int, edges: list[tuple[int, int]]) -> bool:\n    return False\n"
        },
        hidden_test_file="test_hidden_lcb2.py",
        hidden_test_code=(
            "from graph import has_cycle\n"
            "def test_cycle():\n"
            "    assert has_cycle(3, [(0, 1), (1, 2)]) is False\n"
            "    assert has_cycle(3, [(0, 1), (1, 2), (2, 0)]) is True\n"
            "    assert has_cycle(1, [(0, 0)]) is True\n"
        ),
        reference_patch={
            "graph.py": (
                "def has_cycle(n: int, edges: list[tuple[int, int]]) -> bool:\n"
                "    adj = [[] for _ in range(n)]\n"
                "    for u, v in edges:\n        adj[u].append(v)\n"
                "    state = [0] * n\n"
                "    def dfs(u):\n"
                "        state[u] = 1\n"
                "        for v in adj[u]:\n"
                "            if state[v] == 1 or (state[v] == 0 and dfs(v)):\n                return True\n"
                "        state[u] = 2\n        return False\n"
                "    return any(state[i] == 0 and dfs(i) for i in range(n))\n"
            ),
        },
    ),
    HarnessTask(
        task_id="lcb-3",
        pillar="livecodebench",
        title="O(1) LRU Cache with eviction",
        prompt=(
            "Implement `LRUCache(capacity)` with `get(key)` (-1 if missing) "
            "and `put(key, val)` in `lru.py`."
        ),
        files={
            "lru.py": (
                "class LRUCache:\n"
                "    def __init__(self, capacity: int) -> None: pass\n"
                "    def get(self, key: int) -> int: return -1\n"
                "    def put(self, key: int, value: int) -> None: pass\n"
            ),
        },
        hidden_test_file="test_hidden_lcb3.py",
        hidden_test_code=(
            "from lru import LRUCache\n"
            "def test_lru():\n"
            "    c = LRUCache(2)\n"
            "    c.put(1, 1); c.put(2, 2); assert c.get(1) == 1\n"
            "    c.put(3, 3); assert c.get(2) == -1; assert c.get(3) == 3\n"
        ),
        reference_patch={
            "lru.py": (
                "from collections import OrderedDict\n"
                "class LRUCache:\n"
                "    def __init__(self, capacity: int) -> None:\n"
                "        self.cap, self.od = capacity, OrderedDict()\n"
                "    def get(self, key: int) -> int:\n"
                "        if key not in self.od:\n            return -1\n"
                "        self.od.move_to_end(key)\n        return self.od[key]\n"
                "    def put(self, key: int, value: int) -> None:\n"
                "        if key in self.od:\n            self.od.move_to_end(key)\n"
                "        self.od[key] = value\n"
                "        if len(self.od) > self.cap:\n            self.od.popitem(last=False)\n"
            ),
        },
    ),
)

INDUSTRY_HARNESS_TASKS: tuple[HarnessTask, ...] = CORE_HARNESS_TASKS + EXTRA_HARNESS_TASKS
