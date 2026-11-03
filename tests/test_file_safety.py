"""ZIP and download filename hardening for untrusted product codes."""
from io import BytesIO
from zipfile import ZipFile
import pytest
from packproof.file_safety import safe_download_stem, safe_download_filename


@pytest.mark.parametrize("raw",[
    "../../etc/passwd", "..\\..\\danger", "C:\\Users\\Admin\\secret",
    "/tmp/foo", "...", "CON", "nul", "foo\nbar", "abc/def\\ghi",
])
def test_supplier_sku_never_produces_path_separator(raw):
    stem=safe_download_stem(raw)
    assert stem and stem not in (".","..")
    assert "/" not in stem and "\\" not in stem
    assert "\n" not in stem and "\x00" not in stem
    assert not stem.startswith(".")


def test_windows_and_unix_document_prefixes_are_removed():
    assert safe_download_filename(r"C:\Users\A\invoice.pdf")=="invoice.pdf"
    assert safe_download_filename("/home/user/contract.docx")=="contract.docx"
    assert safe_download_filename("../../../../evil.xlsx")=="evil.xlsx"


def test_protected_zip_entry_stays_inside_archive_root():
    sku=safe_download_stem("../../evil")
    stream=BytesIO()
    with ZipFile(stream,'w') as archive:
        archive.writestr(sku+"_pre_review.docx",b"document")
    stream.seek(0)
    with ZipFile(stream) as archive:
        for member in archive.namelist():
            assert ".." not in member
            assert "/" not in member
            assert "\\" not in member
