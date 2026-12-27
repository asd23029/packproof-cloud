# 與 Odoo 交換資料

`exchange.py` 用 Odoo 的外部 API 讀寫資料，PackFit 端只用網站現成的匯入檔與 ERP 寫回檔。

```bash
pip install openpyxl
export ODOO_URL=https://公司的Odoo ODOO_DB=資料庫 ODOO_USER=帳號 ODOO_KEY=API金鑰
python3 exchange.py pull from_odoo.xlsx     # 讀出料號、包材與現行 BOM，在「匯入匯出」匯入
python3 exchange.py push packfit_ERP寫回.csv # 核准後寫回，建立新版 BOM，舊版保留
python3 exchange.py check packfit_ERP寫回.csv DF-12 2948   # 逐項比對，並開一張製令展開用料
```

| PackFit | Odoo |
|---|---|
| 料號、品名、單價 | `default_code`、`name`、`standard_price` |
| 單重（公克） | `weight`（公斤）與自訂欄位 `x_gram` |
| 尺寸、材質、包裝層級、每批出貨量 | 自訂欄位 `x_len`、`x_wid`、`x_hei`、`x_material`、`x_layer`、`x_lot` |
| 核准版次 | `mrp.bom` 的編號，新版排第一 |
| 每箱件數 | BOM 數量，用量因此都是整數 |

寫入前會檢查兩件事：Stock Weight 的小數位數要有 4 位以上，否則公克級的包材會被進位；同一料號只能有一種規格。

2026 年 12 月 27 日以 Odoo 19.0 社群版測試。`seed.py` 會在空白的測試公司建立 A 公司的現況，請勿對正式資料庫執行；`check` 會開一張製令，重跑時沿用同一張。`push` 重跑時，已寫回的版次會略過。
