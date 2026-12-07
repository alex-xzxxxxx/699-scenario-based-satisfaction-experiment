import pytest

from harness.judge import read_text_any


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])
def test_read_text_any_removes_utf16_bom(tmp_path, encoding):
    path = tmp_path / "utf16.txt"
    encoded = "GEMINI_API_KEY=test".encode(encoding)
    if encoding == "utf-16-le":
        encoded = b"\xff\xfe" + encoded
    elif encoding == "utf-16-be":
        encoded = b"\xfe\xff" + encoded
    path.write_bytes(encoded)

    assert read_text_any(path) == "GEMINI_API_KEY=test"
