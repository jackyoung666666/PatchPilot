"""测试公共 fixture：构造一个含真实缺陷的最小仓库。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def buggy_repo(tmp_path: Path) -> Path:
    """一个计算折扣的小仓库，存在两个缺陷：
    1) 折扣上限未封顶（>1 返回负价）
    2) 边界 0 处理错误
    """
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "pricing.py").write_text(
        "def discounted_price(price: float, rate: float) -> float:\n"
        "    \"\"\"返回折后价，rate 为折扣比例(0~1)。\"\"\"\n"
        "    return price * (1 - rate)\n",
        encoding="utf-8",
    )
    (tmp_path / "test_pricing.py").write_text(
        "from pricing import discounted_price\n\n\n"
        "def test_half():\n"
        "    assert discounted_price(100.0, 0.5) == 50.0\n\n\n"
        "def test_full():\n"
        "    assert discounted_price(100.0, 1.0) == 0.0\n\n\n"
        "def test_rate_capped():\n"
        "    # 折扣比例超过 1 时应按 1 处理，价格不能为负\n"
        "    assert discounted_price(100.0, 1.5) == 0.0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t.com", "-c", "user.name=t", "commit", "-qm", "init"],
        cwd=tmp_path,
        check=True,
    )
    return tmp_path
