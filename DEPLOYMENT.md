# 部署 PackFit

推送到 `packfit` 分支後，Render 會重新建置兩個網站，測試沒有全部通過就不會換版。

| 網站 | 類型 | 用途 |
|---|---|---|
| `packfit` | 靜態站 | 正式網址。不休眠，由 `deploy/static.mjs` 產生 `dist/` |
| `packfit-cloud` | Docker 網頁服務 | 備用。免費方案閒置 15 分鐘會休眠，喚醒時可能出現 502 |

靜態站的建置指令是 `npm ci && npm test && node deploy/static.mjs`，發布目錄是 `dist`。建置時會下載固定版本的 Blood 編譯器，產生 `packfit.wasm`，不需要 clang。Docker 映像會另外跑完計算與交換的測試，並編譯網站伺服器。

Blood 版合併前，先在 Render 用這個分支開一個測試用的靜態站，確認建置成功再合併到 `packfit`。

## 開啟公司帳號

1. **建立資料表**：在 Supabase 的 SQL Editor 依檔名順序執行 `supabase/migrations/` 的兩個檔案。可以重複執行，不影響其他資料表。
2. **設定登入**（Authentication）
   - URL Configuration：把網站網址加入 Redirect URLs。
   - Email：開啟 Confirm email，密碼至少 10 個字元，並開啟外洩密碼檢查。
   - SMTP：同事開始註冊前，先設定公司自己的寄信服務。Supabase 內建寄信只寄給專案團隊成員的信箱，其他人收不到確認信，會看到「Email address not authorized」。每小時的寄信數量也有限制。
3. **設定 Render 環境變數**：`SUPABASE_URL` 與 `SUPABASE_ANON_KEY`（publishable 或 anon 金鑰，不可使用 `service_role`）。兩個網站都要設定。儲存後重新部署，登入頁就會出現「建立帳號」。

## 正式使用前

- 對外一律使用靜態站的網址。
- Supabase 免費專案一週沒有使用會暫停，也沒有每日備份。正式資料請用付費方案，並定期測試還原。
- 管理者可在「匯入匯出」下載全部資料，在「成員」永久刪除公司資料。
- 綁定公司網域後，記得更新 Supabase 的 Redirect URLs。

## 上線後檢查

1. 首頁選訂單甲，外箱 66×46×50 的空隙率為 58.9%，60×40×42 為 38.2%。
2. 立即體驗 → 方案比較：方案 C 每台合計 72.5 元，全年約省 600,818 元。
3. 出貨批號查詢 → 載入換料案例：B03 對應 V1，B04 對應 V2。
4. 以兩個帳號登入同一家公司，編輯者看不到核准按鈕，主管可以核准。

## 退回前一版

在 Render 的 Events 選擇前一次部署並按 Rollback，或對分支執行 `git revert` 後推送。改版前的 Streamlit 版本在提交 `a369d7f`。

## 示範帳號

登入頁預先填入的 `admin`／`admin` 是公開的示範帳號，開啟 A 公司情境資料，資料只存在使用者的瀏覽器，不會連到資料庫。它沒有任何公司資料的權限，也不要在 Supabase 建立同名帳號。
