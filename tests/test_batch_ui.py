"""End-to-end Streamlit controls for batch output and in-app deficiency repair."""
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from test_streamlit_smoke import FakeCaseStore, FakeLegalIndex, app_test, ITEM


class EditableStore(FakeCaseStore):
    changes=[]
    def record_correction(self,sha,product,field,value,reviewer):
        if not reviewer.strip():
            raise ValueError('missing reviewer')
        self.changes.append((product.sku,field,value,reviewer))
    def apply_corrections(self,analysis):
        for sku,field,value,_ in self.changes:
            for product in analysis.products:
                if product.sku==sku:
                    setattr(product,field,value)
        return analysis


def test_batch_export_user_flow_on_streamlit_page():
    with patch('packproof.cloud_backend.CloudCaseStore',FakeCaseStore), \
         patch('packproof.cloud_backend.CloudLegalIndex',FakeLegalIndex):
        at=app_test('產生文件').run()
        assert not at.exception
        modes=[x for x in at.radio if x.label=='報告產生方式']
        assert len(modes)==1
        modes[0].set_value('批次產品').run()
        assert not at.exception
        buttons=[x for x in at.button if x.label=='開始批次檢驗並產生報告']
        assert len(buttons)==1 and not buttons[0].disabled
        buttons[0].click().run()
        assert not at.exception,[e.message for e in at.exception]
        selection,blob,rows=at.session_state['batch_export_result']
        assert len(rows)==1
        with ZipFile(BytesIO(blob)) as archive:
            assert any(name.endswith('.xlsx') for name in archive.namelist())
            assert sum(name.endswith('.docx') for name in archive.namelist())>=6
            assert any('customer_packet.docx' in name for name in archive.namelist())
            assert any('EPR_data.xlsx' in name for name in archive.namelist())


def test_missing_fields_can_be_entered_and_saved_from_review_screen():
    EditableStore.changes=[]
    with patch('packproof.cloud_backend.CloudCaseStore',EditableStore), \
         patch('packproof.cloud_backend.CloudLegalIndex',FakeLegalIndex):
        at=app_test('商品覆核').run()
        assert not at.exception
        reviewer=[x for x in at.text_input if x.label=='覆核人員（必填）']
        assert len(reviewer)==1
        missing_fields=[x for x in at.text_input if x.label=='尺寸']
        assert len(missing_fields)==1
        reviewer[0].input('品保測試員')
        missing_fields[0].input('120 mm')
        confirm=[x for x in at.checkbox if '根據供應商資料' in x.label]
        assert len(confirm)==1
        confirm[0].check()
        submit=[x for x in at.button if x.label=='儲存已填寫的缺漏欄位']
        assert len(submit)==1
        submit[0].click().run()
        assert not at.exception,[e.message for e in at.exception]
        assert ('SKU-101','dimensions','120 mm','品保測試員') in EditableStore.changes
