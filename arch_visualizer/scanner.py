"""项目扫描器：扫描目录结构、读取关键文件摘要"""
import os
from pathlib import Path
from dataclasses import dataclass, field


# 默认忽略的目录和文件
IGNORE_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".tox",
    ".eggs", "*.egg-info", "dist", "build", ".venv", "venv", "env",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "target",
    ".next", ".nuxt", ".output", "coverage", ".idea", ".vscode",
}

IGNORE_FILES = {
    ".DS_Store", "Thumbs.db", "*.pyc", "*.pyo", "*.so", "*.dylib",
    "*.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
}

# 关键文件（优先读取来理解项目）
KEY_FILES = [
    "README.md", "README.rst", "README.txt", "README",
    "pyproject.toml", "setup.py", "setup.cfg",
    "package.json", "Cargo.toml", "go.mod", "pom.xml", "build.gradle",
    "Makefile", "Dockerfile", "docker-compose.yml",
]

# 代码文件扩展名
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java",
    ".rb", ".php", ".swift", ".kt", ".scala", ".c", ".cpp", ".h",
    ".cs", ".vue", ".svelte",
}


@dataclass
class FileInfo:
    path: str
    relative_path: str
    extension: str
    size: int
    first_lines: str = ""


@dataclass
class ProjectScan:
    root_path: str
    name: str
    tree_text: str = ""
    key_files_content: dict = field(default_factory=dict)
    code_files: list = field(default_factory=list)
    total_files: int = 0
    language_stats: dict = field(default_factory=dict)


def should_ignore_dir(dirname: str) -> bool:
    return dirname in IGNORE_DIRS or dirname.startswith(".")


def should_ignore_file(filename: str) -> bool:
    if filename in IGNORE_FILES:
        return True
    for pattern in IGNORE_FILES:
        if pattern.startswith("*") and filename.endswith(pattern[1:]):
            return True
    return False


def scan_project(project_path: str, max_depth: int = 5, max_files: int = 500) -> ProjectScan:
    """扫描项目目录，收集结构和关键文件内容"""
    root = Path(project_path).resolve()
    if not root.is_dir():
        raise ValueError(f"路径不存在或不是目录: {project_path}")

    scan = ProjectScan(
        root_path=str(root),
        name=root.name,
    )

    tree_lines = []
    code_files = []
    lang_stats = {}
    file_count = 0

    def walk_dir(current: Path, depth: int, prefix: str = ""):
        nonlocal file_count
        if depth > max_depth:
            return
        try:
            entries = sorted(current.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
        except PermissionError:
            return

        dirs = [e for e in entries if e.is_dir() and not should_ignore_dir(e.name)]
        files = [e for e in entries if e.is_file() and not should_ignore_file(e.name)]

        for i, d in enumerate(dirs):
            is_last = (i == len(dirs) - 1) and len(files) == 0
            connector = "└── " if is_last else "├── "
            tree_lines.append(f"{prefix}{connector}{d.name}/")
            next_prefix = prefix + ("    " if is_last else "│   ")
            walk_dir(d, depth + 1, next_prefix)

        for i, f in enumerate(files):
            if file_count >= max_files:
                return
            file_count += 1
            is_last = i == len(files) - 1
            connector = "└── " if is_last else "├── "
            tree_lines.append(f"{prefix}{connector}{f.name}")

            ext = f.suffix.lower()
            if ext in CODE_EXTENSIONS:
                lang_stats[ext] = lang_stats.get(ext, 0) + 1
                try:
                    size = f.stat().st_size
                    first_lines = ""
                    if size < 50000:  # 跳过超大文件
                        with open(f, "r", encoding="utf-8", errors="ignore") as fh:
                            lines = fh.readlines()[:30]
                            first_lines = "".join(lines)
                    code_files.append(FileInfo(
                        path=str(f),
                        relative_path=str(f.relative_to(root)),
                        extension=ext,
                        size=size,
                        first_lines=first_lines,
                    ))
                except (OSError, UnicodeDecodeError):
                    pass

    walk_dir(root, 0)

    scan.tree_text = f"{root.name}/\n" + "\n".join(tree_lines)
    scan.total_files = file_count
    scan.code_files = code_files
    scan.language_stats = lang_stats

    # 读取关键文件
    for key_file in KEY_FILES:
        key_path = root / key_file
        if key_path.is_file():
            try:
                content = key_path.read_text(encoding="utf-8", errors="ignore")[:8000]
                scan.key_files_content[key_file] = content
            except OSError:
                pass

    return scan


def summarize_scan(scan: ProjectScan) -> str:
    """生成扫描摘要文本，用于发送给 LLM"""
    parts = [
        f"# 项目: {scan.name}",
        f"路径: {scan.root_path}",
        f"总文件数: {scan.total_files}",
        "",
        "## 语言统计",
    ]
    for ext, count in sorted(scan.language_stats.items(), key=lambda x: -x[1]):
        parts.append(f"  {ext}: {count} 文件")

    parts.append("\n## 目录结构 (前100行)")
    tree_lines = scan.tree_text.split("\n")[:100]
    parts.append("\n".join(tree_lines))

    parts.append("\n## 关键文件内容")
    for fname, content in scan.key_files_content.items():
        parts.append(f"\n### {fname}")
        parts.append(content[:3000])

    return "\n".join(parts)
