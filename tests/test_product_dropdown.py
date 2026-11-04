"""Verify the explicit per-SKU dropdown selects the right product across pages."""
from copy import deepcopy
from unittest.mock import patch

from test_streamlit_smoke import (
    FakeCaseStore, FakeLegalIndex, app_test, ANALYSIS, ITEM
)


class MultipleProductsStore(FakeCaseStore):
    def get_analysis(self, sha):
        result = super().get_analysis(sha)
        second = deepcopy(ITEM)
        second.sku = "SKU-202"
        second.name = "另一款包裝盒"
        second.material = "PET"
        result.products.append(second)
        return result

    def list_sources(self):
        rows = super().list_sources()
        rows[0]["products"] = 2
        return rows


def _dropdown(app):
    matches = [w for w in app.selectbox
               if w.label == "個別產品（SKU／品名／來源頁碼）"]
    assert len(matches) == 1
    return matches[0]


def test_individual_product_selector_visible_in_main_review():
    with patch("packproof.cloud_backend.CloudCaseStore", MultipleProductsStore), \
         patch("packproof.cloud_backend.CloudLegalIndex", FakeLegalIndex):
        at = app_test("商品覆核").run()
        assert not at.exception
        picker = _dropdown(at)
        assert picker.value == 0
        picker.select(1).run()
        assert not at.exception
        assert _dropdown(at).value == 1
        assert any("SKU-202" in x.value for x in at.subheader)
        assert "SKU-202" in str(at.session_state.get(
            "selected_product_index_" + at.session_state["_account_scope_user"] +
            "_" + ANALYSIS.sha256, "missing" )) or at.session_state[
                "selected_product_index_" +
                at.session_state["_account_scope_user"] + "_" + ANALYSIS.sha256
            ] == 1


def test_selected_sku_persists_into_market_review_and_document_generation():
    with patch("packproof.cloud_backend.CloudCaseStore", MultipleProductsStore), \
         patch("packproof.cloud_backend.CloudLegalIndex", FakeLegalIndex):
        at = app_test("商品覆核").run()
        _dropdown(at).select(1).run()
        assert not at.exception
        next_buttons = [b for b in at.button if b.label == "下一步：法規預審"]
        assert len(next_buttons) == 1
        next_buttons[0].click().run()
        assert not at.exception
        assert at.session_state["page"] == "法規預審"
        assert _dropdown(at).value == 1
        assert any("SKU-202" in x.value for x in at.caption)
        at.session_state["page"] = "產生文件"
        at.run()
        assert not at.exception
        assert _dropdown(at).value == 1
        assert any("SKU-202" in x.value for x in at.caption)


def test_ai_audit_page_uses_same_selected_sku():
    with patch("packproof.cloud_backend.CloudCaseStore", MultipleProductsStore), \
         patch("packproof.cloud_backend.CloudLegalIndex", FakeLegalIndex):
        at = app_test("商品覆核").run()
        _dropdown(at).select(1).run()
        assert not at.exception
        at.switch_page("pages/1_AI_法遵稽核.py").run()
        assert not at.exception
        assert _dropdown(at).value == 1
        assert any("SKU-202" in x.value for x in at.caption)
