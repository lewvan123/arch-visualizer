"""测试项目扫描器"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from arch_visualizer.scanner import scan_project, summarize_scan


def test_scan_simple_project():
    """测试扫描一个临时项目目录"""
    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建一些假文件
        os.makedirs(os.path.join(tmpdir, "src"))
        with open(os.path.join(tmpdir, "README.md"), "w") as f:
            f.write("# Test Project\nA simple test project.")
        with open(os.path.join(tmpdir, "src", "main.py"), "w") as f:
            f.write("def main():\n    print('hello')\n\nif __name__ == '__main__':\n    main()\n")
        with open(os.path.join(tmpdir, "src", "utils.py"), "w") as f:
            f.write("def helper():\n    return 42\n")

        scan = scan_project(tmpdir)
        assert scan.name == os.path.basename(tmpdir)
        assert scan.total_files >= 3
        assert ".py" in scan.language_stats
        assert scan.language_stats[".py"] == 2
        assert "README.md" in scan.key_files_content
        assert "Test Project" in scan.key_files_content["README.md"]

        summary = summarize_scan(scan)
        assert "Test Project" in summary
        assert ".py" in summary
        print("✅ test_scan_simple_project PASSED")


def test_scan_real_project():
    """可选：扫描 ARCHVIZ_TEST_PROJECT 指定的真实项目。"""
    project_path = os.environ.get("ARCHVIZ_TEST_PROJECT")
    if not project_path or not os.path.isdir(project_path):
        print("⏭ test_scan_real_project SKIPPED (未设置 ARCHVIZ_TEST_PROJECT)")
        return

    scan = scan_project(project_path)
    assert scan.name == os.path.basename(os.path.abspath(project_path))
    assert scan.total_files > 0

    summary = summarize_scan(scan)
    assert summary
    print(f"✅ test_scan_real_project PASSED ({scan.total_files} files, languages: {list(scan.language_stats.keys())})")


def test_ignore_patterns():
    """测试忽略模式"""
    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "node_modules", "pkg"))
        os.makedirs(os.path.join(tmpdir, "__pycache__"))
        os.makedirs(os.path.join(tmpdir, ".git", "objects"))
        os.makedirs(os.path.join(tmpdir, "src"))
        with open(os.path.join(tmpdir, "node_modules", "pkg", "index.js"), "w") as f:
            f.write("module.exports = {}")
        with open(os.path.join(tmpdir, "__pycache__", "main.cpython-310.pyc"), "wb") as f:
            f.write(b"\x00")
        with open(os.path.join(tmpdir, "src", "app.py"), "w") as f:
            f.write("print('app')")

        scan = scan_project(tmpdir)
        # node_modules, __pycache__, .git 应该被忽略
        all_paths = [cf.relative_path for cf in scan.code_files]
        assert not any("node_modules" in p for p in all_paths)
        assert not any("__pycache__" in p for p in all_paths)
        assert any("app.py" in p for p in all_paths)
        print("✅ test_ignore_patterns PASSED")


if __name__ == "__main__":
    test_scan_simple_project()
    test_ignore_patterns()
    test_scan_real_project()
    print("\n🎉 All tests passed!")
