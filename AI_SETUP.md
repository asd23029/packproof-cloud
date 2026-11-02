# PackProof AI 設定

## 方法 A：在網站輸入自己的 API Key
1. 登入 PackProof Cloud，前往「AI 輔助」。
2. 在密碼輸入框貼上自己建立的 OpenAI API Key。
3. 選取已匯入的 PDF 商品，閱讀資料傳輸說明並勾選同意。
4. 點擊「開始分析」，查看附原文引句的候選資料並進行人工覆核。

金鑰只保留於當次 Streamlit 工作階段的記憶體中，不寫入 Supabase、程式碼或 GitHub。登出將清空工作階段。建議在 OpenAI Platform 為金鑰設定專案、使用額度及適當的權限。

## 方法 B：Render 管理員一次設定
1. 開啟 Render Dashboard → packproof-cloud → Environment。
2. 增加 `OPENAI_API_KEY`，值為你自己建立的 API Key；這是私密環境變數，不可提交到 GitHub。
3. 儲存並重新部署；網站會優先使用 Render 上的金鑰，無須使用者另外輸入。

OpenAI 金鑰建立：https://platform.openai.com/api-keys
OpenAI API 用量：https://platform.openai.com/usage

## 範圍與限制
- AI 僅在已登入使用者手動勾選同意並按下「開始分析」時呼叫。
- 傳送選中 PDF 頁面的擷取文字，不會直接上傳整份原始 PDF。
- AI 回傳欄位必須附能在本頁文字中逐字對應的引句；不保證準確，需人工覆核。
- 每帳號每天最多 10 次，另有全站使用額度限制。
- API 服務與 ChatGPT 訂閱獨立計費。建立 API Key 可能需要開通 API 帳務；請先設定花費上限。
- 未持有 API 金鑰時，OCR、規則預審和 Word 輸出仍可使用。
