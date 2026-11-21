"""A new user sees a single clear next action on every beginner screen."""
from pathlib import Path
from streamlit.testing.v1 import AppTest
from packproof.quickstart_ui import valid_date, STAGES

ROOT = Path(__file__).resolve().parents[1]


def beginner_test():
    test = AppTest.from_file(ROOT / "app.py", default_timeout=15)
    test.secrets["SUPABASE_URL"] = "https://test.invalid.supabase.co"
    test.secrets["SUPABASE_ANON_KEY"] = "test-key"
    test.session_state["guest_mode"] = True
    return test


def test_simple_mode_is_default_and_has_one_primary_action():
    at = beginner_test().run()
    assert not at.exception, [str(x.message) for x in at.exception]
    assert at.session_state["interface_mode"] == "簡易模式"
    assert [b.label for b in at.button] == ["開始建立文件"]
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["simple_stage"] == "upload"
    assert [b.label for b in at.button] == ["辨識文件"]


def test_simple_steps_are_real_and_dates_verified():
    assert STAGES == ("welcome", "upload", "product", "details", "export")
    assert valid_date("") and valid_date("2027-05-20")
    assert not valid_date("2027-02-30")
    assert not valid_date("2027-5-20")


def test_quick_mode_cannot_render_all_advanced_actions():
    source=(ROOT / "app.py").read_text(encoding="utf-8")
    assert "render_quickstart(s, analyze_upload, validate_upload, ocr_ready)" in source
    assert "if st.session_state['interface_mode'] == '簡易模式':" in source
    assert "    st.stop()" in source



def test_beginner_guest_can_go_from_csv_to_multilingual_download():
    """The simple journey works end-to-end without opening the full workbench."""
    at = beginner_test().run()
    assert not at.exception
    at.button[0].click().run()
    assert at.session_state["simple_stage"] == "upload"
    at.file_uploader[0].set_value(
        ("supplier.csv", b"sku,name,material\nTW-PP-11,Food container,PP\n", "text/csv")
    ).run()
    assert not at.exception, [str(x.message) for x in at.exception]
    at.button[0].click().run()
    assert not at.exception, [str(x.message) for x in at.exception]
    assert at.session_state["simple_stage"] == "product"
    assert len(at.button) == 1
    at.button[0].click().run()
    assert not at.exception, [str(x.message) for x in at.exception]
    assert at.session_state["simple_stage"] == "details"
    assert len(at.button) == 1
    for widget in at.text_input:
        if widget.label == "製造商名稱":
            widget.input("Sample Maker Ltd")
        elif widget.label == "製造商完整地址":
            widget.input("Taiwan 1")
        elif widget.label == "包裝識別碼／版本":
            widget.input("TW-PACK-11-v1")
        elif widget.label == "聲明編號":
            widget.input("DOC-11")
        elif widget.label == "歐盟目的國":
            widget.input("Germany")
        elif widget.label == "預計提供歐盟市場的日期":
            widget.input("2027-05-20")
    at.selectbox[list(x.label for x in at.selectbox).index("包裝種類")].set_value("銷售包裝")
    at.button[0].click().run()
    assert not at.exception, [str(x.message) for x in at.exception]
    assert at.session_state["simple_stage"] == "export"
    assert len(at.download_button) == 1
    assert at.download_button[0].label == "下載多語言聲明 ZIP"
    assert "完整工作台" not in [b.label for b in at.button]
