"""仓库理解：扫描结构、识别语言与测试入口、生成仓库摘要供 Agent 规划。"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}

LANG_BY_EXT = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".go": "Go",
    ".rs": "Rust", ".java": "Java", ".cpp": "C++", ".c": "C", ".rb": "Ruby",
}

TEST_HINTS = ("test_", "_test.", "tests/", "spec/")


@dataclass
class RepoSummary:
    root: Path
    file_count: int
    languages: dict[str, int]
    tree: str
    entry_files: list[str]
    test_files: list[str]
    build_files: list[str]

    def render(self) -> str:
        lang_str = ", ".join(f"{k}:{v}" for k, v in self.languages.items()) or "未识别"
        return (
            f"仓库路径: {self.root}\n"
            f"文件总数: {self.file_count}\n"
            f"主要语言: {lang_str}\n"
            f"入口文件: {', '.join(self.entry_files) or '未识别'}\n"
            f"测试文件: {', '.join(self.test_files[:20]) or '未识别'}\n"
            f"构建文件: {', '.join(self.build_files) or '未识别'}\n\n"
            f"目录结构:\n{self.tree}"
        )


def scan_repo(root: Path, max_files: int = 400) -> RepoSummary:
    root = Path(root).resolve()
    languages: Counter[str] = Counter()
    entry_files: list[str] = []
    test_files: list[str] = []
    build_files: list[str] = []
    tree_lines: list[str] = []
    count = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel_dir = Path(dirpath).relative_to(root)
        depth = len(rel_dir.parts) if rel_dir.parts else 0
        if depth <= 3:
            prefix = "  " * depth
            tree_lines.append(f"{prefix}{rel_dir.name if rel_dir.parts else '.'}/")
            for name in sorted(filenames)[:40]:
                tree_lines.append(f"{prefix}  {name}")

        for name in filenames:
            count += 1
            ext = Path(name).suffix.lower()
            if ext in LANG_BY_EXT:
                languages[LANG_BY_EXT[ext]] += 1
            rel = (rel_dir / name).as_posix()
            low = rel.lower()
            if any(hint in low for hint in TEST_HINTS):
                test_files.append(rel)
            if name in {"pyproject.toml", "setup.py", "requirements.txt", "package.json",
                        "Cargo.toml", "go.mod", "Makefile", "CMakeLists.txt", "pom.xml"}:
                build_files.append(rel)
            if name in {"main.py", "app.py", "__main__.py", "index.js", "index.ts", "main.go"}:
                entry_files.append(rel)
            if count >= max_files:
                break
        if count >= max_files:
            break

    return RepoSummary(
        root=root,
        file_count=count,
        languages=dict(languages.most_common()),
        tree="\n".join(tree_lines[:250]),
        entry_files=entry_files,
        test_files=test_files,
        build_files=build_files,
    )
