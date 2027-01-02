# PackFit

替出口商的每筆貨選出最省錢的紙箱，並備妥歐盟要求的包裝資料。2027 E 化系統創意應用競賽作品「PackFit 整合 ERP 的出口包裝選箱與換版管理系統」。

包裝人員在新品建檔時，依包裝 BOM 彙總材質與重量，試排外箱並計算空隙率，依 PPWR 檢核各方案，再比較包材費與海運費。主管核准後保留版本，客戶詢問時依出貨批號查到當時的規格與佐證。

## 功能

| 頁面 | 說明 |
|---|---|
| 總覽 | 品項搜尋與篩選、可回收占比、空隙率、佐證缺件與 PPWR 時程 |
| 方案比較 | 方案並列比較、3D 裝箱、PPWR 初步檢核、節省來源、裝載檢驗、核准與版本紀錄 |
| 包裝 BOM | 依銷售、集合與運輸用途登錄包材、版本、供應商與材質證明 |
| 混裝選箱 | 試排混裝訂單，從候選外箱找出放得下且運費最低的一種 |
| 換料影響 | 從包材料號反查受影響的方案，重算重量、占比與成本 |
| 出貨批號查詢 | 依出貨日對應當時生效的核准版本，匯出客戶包材資料表 |
| 合規文件 | 材質證明、測試報告、技術文件與符合性聲明的編號、效期與缺件 |
| 匯入匯出 | Excel 範本匯入、ERP 寫回用 CSV、客戶包材資料表，Odoo 交換程式見 `blood/odoo` |
| 參數設定 | 運費、檢核門檻、外箱規格、材質屬性與 EPR 費率 |
| 操作紀錄、成員 | 伺服器端紀錄、歷史版本還原、四種角色 |

「拍照量尺寸」可在首頁、混裝選箱、包裝 BOM 與新增品項使用。A4 紙平放在貨品前拍一張照，點紙的四個角與貨品的四個角，就會算出長寬高。照片只在瀏覽器內計算，不會上傳或儲存。

試用模式不需註冊，資料存在使用者的瀏覽器。登入公司帳號後，資料由同一家公司的成員共用。

## 架構

程式以 [Blood](https://github.com/anomalyco/blood) 0.0.30 撰寫。計算、頁面與操作流程編譯成 WebAssembly，在瀏覽器執行。

- `blood/packfit/`：全部的規則與畫面，不接觸主機
  - `engine` 計算與檢核、`packing` 混裝試排、`records` 核准與換料、`data` 情境資料、`erp` 與 `xlsx` 資料交換、`measure` 由照片計算尺寸
  - `app` 程式狀態與重畫、`actions` 按鈕與欄位、`questions` 對話框、`start` 首頁與登入、`camera` 拍照、`sync` 與 `cloud` 公司資料的存取與衝突處理
  - `pages`、`pages2`、`ui`、`state`、`draw` 畫面，介面規則見 [DESIGN.md](DESIGN.md)
- `blood/web/`：瀏覽器呼叫的入口，編譯成 `web/packfit.wasm`
- `blood/site/`：網站伺服器，附安全標頭與 `/config.json`
- `blood/odoo/`：與 Odoo 交換資料，說明見 [blood/odoo/README.md](blood/odoo/README.md)
- `blood/study/`：重算投稿書表 13
- `web/js/host.js`：WebAssembly 不能直接操作網頁，由這個檔案代為更新畫面、開相機、存檔與連線。沒有計算，也沒有業務規則。
- `supabase/migrations/`：資料表、存取規則與寫入函式，維持 SQL。瀏覽器只能讀取自己公司的資料，所有寫入都經過函式檢查角色、版本衝突與核准紀錄。

Blood 還在 1.0 之前，新版可能不相容，所以編譯器版本與雜湊固定在 `deploy/build.sh`，套件版本固定在 `blood/package.lock`。

## 計算方法

- 空隙率 =（外箱體積 − 銷售包裝體積總和）÷ 外箱體積，上限 50%（PPWR 第 24 條）。
- 可回收材質重量占比 = 可回收材料重量 ÷ 銷售包裝總重，內部篩選門檻 80%。
- 每台成本 = 單台包材費 ＋ 每櫃運費 ÷ 每櫃裝載台數，EPR 費用另計。
- 箱內長、寬、高各留 2 公分。混裝試排時每件商品底部須有完整支撐。一筆超過 30 件時先以整塊相同商品堆疊，再補試少數隨機順序，避免畫面停住。
- 拍照量尺寸：以 A4 紙的四個角推算相機位置，再以最小平方法把長方體貼合照片中的邊線。結果取到 0.5 公分，小誤差時取到 0.1 公分，並顯示預估誤差。適用方形的盒子。
- 門檻可在「參數設定」修改，核准版本會保留核准當時的門檻與結果。

`blood/packfit/engine_tests.blood` 逐項核對投稿書表 8 至表 12、表 14、表 16、表 23 至表 25 與圖 6。`deploy/build.sh study && blood/target/study` 重算表 13 的三種選箱做法、該備的外箱，並檢查建議外箱是否真的最省。修改情境資料時，投稿書要一起更新。

情境資料的公開來源列在 `blood/packfit/data.blood` 的 `SOURCES`，網站「參數設定」頁會顯示。

## 開發

```bash
deploy/build.sh test          # 計算、照片量測、Excel 交換與 Odoo 協定的測試，需要 clang 16 以上與 lld
npm ci && npm test            # 編譯後的程式與資料庫權限（內嵌 Postgres）
npm start                     # http://localhost:8080，試用模式
node test/devserver.mjs       # http://localhost:8600，含公司帳號，資料只存在記憶體
```

第一次執行會下載 Blood 編譯器（約 130 MB）並核對雜湊，放在 `~/.cache/packfit`。已安裝的話，用 `BLOOD=路徑` 指定。

改寫前的 JavaScript 與 Python 版本在提交 `8b9380a`。下面三支程式拿它和 Blood 版比對，需要完整的 git 歷史：

```bash
deploy/build.sh web bridge odoo
node test/compare.mjs         # 計算、檔案、量測與頁面逐項比對
node test/pages.mjs           # 在瀏覽器同步操作兩個版本，需要 Playwright
python3 test/odoo.py          # Odoo 交換，需要 openpyxl
```

部署步驟見 `DEPLOYMENT.md`。請勿把 `service_role` 金鑰或客戶資料放進 repository。

## 介面文字與外觀

- 頁名四個字以內，標題不加標點，按鈕用動詞。能用連結帶過去的，不寫「請到某頁」。
- 說明只留使用者不看就會做錯的那一句。錯誤訊息直接寫怎麼處理。
- 黑底、細字、細框，白色只用在選取與主要按鈕，彩色只用在品項與狀態。
- 左下角可切換淺色。列印一律使用淺色。
