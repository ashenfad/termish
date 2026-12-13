import pytest

from termish import execute
from termish.fs import MemoryFS


def test_find_never_lists_pruned_directories_or_beyond_maxdepth():
    listings = []

    class RecordingFS(MemoryFS):
        def list_detailed(self, path=".", recursive=False):
            listings.append((path, recursive))
            return super().list_detailed(path, recursive)

    fs = RecordingFS()
    fs.makedirs("/d/skip/sub")
    fs.makedirs("/d/keep/sub")
    fs.write("/d/keep/file", b"")
    out = execute("find d -maxdepth 2 -name skip -prune -o -type f -print", fs)
    assert out == "d/keep/file\n"
    assert listings == [("d", False), ("d/keep", False)]


def test_find_with_prune_does_not_follow_links_to_ancestor(tmp_path):
    monkeyfs = pytest.importorskip("monkeyfs")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "file").write_text("content")
    (tmp_path / "a" / "up").symlink_to(tmp_path, target_is_directory=True)
    fs = monkeyfs.IsolatedFS(str(tmp_path))
    cmd = "find . -maxdepth 5 -name skip -prune -o -type f -print"
    assert execute(cmd, fs) == "./a/file\n"
