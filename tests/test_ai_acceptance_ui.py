"""User acceptance of evidence-backed AI suggestions stays human-controlled."""
import json
from unittest.mock import patch

from test_streamlit_smoke import FakeCaseStore, FakeLegalIndex, app_test


class CorrectionStore(FakeCaseStore):
    accepted=[]
    def record_correction(self,sha,product,field,value,reviewer):
        if not reviewer.strip():
            raise ValueError('missing reviewer')
        self.accepted.append((product.sku,field,value,reviewer))
    def _activity(self,sha,sku,action,payload):
        if action=='AI_SUGGESTION_ACCEPTED':
            assert payload['source_quote']
            assert payload['provider']=='openai'
            assert payload['reviewer']
        return None


def test_openai_suggestions_require_review_and_can_be_saved():
    raw=json.dumps({
        "products":[{"sku":"SKU-101","fields":{
            "material":{"value":"PP","quote":"材質 PP"}
        }}]
    },ensure_ascii=False)
    CorrectionStore.accepted=[]
    with patch("packproof.cloud_backend.CloudCaseStore",CorrectionStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex), \
         patch("packproof.ai_providers.generate_json",return_value=raw):
        at=app_test("AI 分析與稽核")
        at.session_state["ai_workspace_mode"] = "欄位辨識"
        at.run()
        assert not at.exception
        at.session_state["user_openai_api_key"]="local-fake-key"
        at.run()
        assert not at.exception
        consent=[c for c in at.checkbox if '我同意將目前這一頁的文字' in c.label]
        assert len(consent)==1
        consent[0].check().run()
        start=[b for b in at.button if b.label=='開始分析']
        assert len(start)==1 and not start[0].disabled
        start[0].click().run()
        assert not at.exception,[str(e.message) for e in at.exception]
        accept=[c for c in at.checkbox if c.label=='採用 AI 建議：PP']
        assert len(accept)==1
        accept[0].check()
        reviewer=[e for e in at.text_input if e.label=='採用人員（必填）']
        assert len(reviewer)==1
        reviewer[0].input('審核者 A')
        confirmed=[c for c in at.checkbox if '我已對照原始文件' in c.label]
        assert len(confirmed)==1
        confirmed[0].check()
        save=[b for b in at.button if b.label=='儲存已勾選的 AI 建議']
        assert len(save)==1
        save[0].click().run()
        assert not at.exception,[str(e.message) for e in at.exception]
        assert ('SKU-101','material','PP','審核者 A') in CorrectionStore.accepted
