# PackProof｜AI 多供應商設定與操作

## 支援的 AI 供應商

- OpenAI（預設 GPT-4.1 mini） — https://platform.openai.com/api-keys
- Google Gemini（預設 Gemini 3.8 Flash） — https://aistudio.google.com/apikey
- Anthropic Claude（預設 Claude Haiku 5.5） — https://platform.claude.com/settings/keys

以上模型名稱與可用性以各供應商實際帳戶權限為準。系統也提供自訂模型 ID 欄位。

## 網站使用者自行啟用

1. 登入 PackProof Cloud，匯入產品文件。
2. 依畫面上的「下一步」完成商品覆核、目的市場法規預審與報告。
3. 開啟「AI 法遵稽核」頁面，勾選同一案件的關聯文件及商品 SKU。
4. 從下拉式選單選擇 OpenAI、Gemini 或 Claude，再選擇模型。
5. 輸入相應供應商的 API Key；勾選資料傳輸同意後點擊「開始 AI 案件稽核」。
6. 依原文證據檢視疑點，取得供應商補件函及 Word 稽核摘要。
7. AI 稽核頁面下方「下一步：產生文件」可直接切回報告頁面。

金鑰僅在當次 Streamlit 工作階段使用，不會寫入 GitHub、Supabase 或稽核底稿；登出會清除。不同供應商 API 獨立計費，請自行設定預算與額度。

## 管理員可在 Render 設定環境變數

- `OPENAI_API_KEY` / `OPENAI_MODEL`
- `GEMINI_API_KEY` / `GEMINI_MODEL`
- `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`

若管理員未設定某供應商的金鑰，使用者仍能在登入工作階段自行輸入；有管理員金鑰時也能切換使用自己的金鑰。金鑰不要貼在訊息或提交到 GitHub。

## 產品與法遵限制

- 規則型跨文件比對不需要 AI Key。
- AI 只會在使用者同意並按下分析時傳送選定案件 SKU 的必要欄位、引用文字、法規預審清單；不會直接上傳整份原始 PDF。
- AI 結論都需人工覆核；缺少證據不等於違規。
- 模擬 API 測試可以驗證串接格式，但不能證明實際帳號金鑰權限或模型執行成功。
