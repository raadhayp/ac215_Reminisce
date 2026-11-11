"""The shared settings-file parser: comments, layering and empty values."""

from reminisce_common.envfile import parse_env_file, read_env_files


def test_parse_skips_comments_and_strips_inline_comments(tmp_path):
    f = tmp_path / "x.env"
    f.write_text("# header\nA=1\nB=two  # note\n\nC=\nD=has#hash\n")
    assert parse_env_file(f) == {"A": "1", "B": "two", "C": "", "D": "has#hash"}


def test_env_overrides_example_but_empty_values_do_not(tmp_path):
    (tmp_path / ".env.example").write_text("A=default\nB=default\nC=default\n")
    (tmp_path / ".env").write_text("A=local\nB=\n")
    assert read_env_files(tmp_path) == {"A": "local", "B": "default", "C": "default"}


def test_missing_env_file_uses_the_example(tmp_path):
    (tmp_path / ".env.example").write_text("A=1\n")
    assert read_env_files(tmp_path) == {"A": "1"}
