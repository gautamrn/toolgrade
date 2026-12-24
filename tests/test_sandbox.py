import pytest

from toolgrade.sandbox import SandboxError, describe_files, fresh_copy


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "files"
    (folder / "notes").mkdir(parents=True)
    (folder / "notes" / "draft.txt").write_text("buy milk", encoding="utf-8")
    return folder


def test_changing_a_copy_leaves_the_original_and_the_next_copy_alone(folder):
    with fresh_copy(folder) as first:
        (first / "notes" / "draft.txt").rename(first / "final.txt")

    with fresh_copy(folder) as second:
        assert (second / "notes" / "draft.txt").read_text("utf-8") == "buy milk"
        assert not (second / "final.txt").exists()
    assert (folder / "notes" / "draft.txt").exists()


def test_the_copy_is_deleted_even_after_a_crash(folder):
    with pytest.raises(RuntimeError), fresh_copy(folder) as copy:
        assert copy.exists()
        raise RuntimeError("the case crashed")

    assert not copy.exists()


def test_a_missing_folder_is_reported(tmp_path):
    with pytest.raises(SandboxError, match="could not copy"):
        with fresh_copy(tmp_path / "nope"):
            pass
    with pytest.raises(SandboxError, match="is not a folder"):
        describe_files(tmp_path / "nope")


def test_describe_files_shows_text_but_not_images(folder):
    (folder / "photo.png").write_bytes(b"\x89PNG")

    assert describe_files(folder) == (
        "File notes/draft.txt:\nbuy milk\n\nFile photo.png (4 bytes, not text)"
    )


def test_describe_files_refuses_a_folder_that_is_too_big(folder):
    for number in range(3):
        (folder / f"{number}.txt").write_text("x" * 20_000, encoding="utf-8")

    with pytest.raises(SandboxError, match="too much in it"):
        describe_files(folder)
