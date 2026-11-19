"""離線法規檢索及有條件、可追溯的預審規則；不以關鍵字推斷法律合規。"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sqlite3
import pymupdf
from .offline_engine import Product
from .ppwr_review import classification_gaps, staged_requirements

PPWR_URL = 'https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng'
FCM_URL = 'https://eur-lex.europa.eu/eli/reg/2004/1935/oj/eng'
PLASTIC_URL = 'https://eur-lex.europa.eu/eli/reg/2011/10/oj/eng'

# 這裡是適用性核對清單，不是法律原文庫；原文必須獨立匯入官方 PDF。
REFERENCES = {
    'PPWR-DEFINITION': ('Regulation (EU) 2025/40', 'Article 3; Annex I', PPWR_URL),
    'PPWR-ROLES': ('Regulation (EU) 2025/40', 'Articles 15–21', PPWR_URL),
    'PPWR-SUBSTANCES': ('Regulation (EU) 2025/40', 'Article 5', PPWR_URL),
    'PPWR-DOCUMENTS': ('Regulation (EU) 2025/40', 'Articles 38–39; Annexes VII–VIII', PPWR_URL),
    'PPWR-PHASED': ('Regulation (EU) 2025/40', 'Articles 6, 10, 11 (dates/derogations to verify)', PPWR_URL),
    'FCM-FRAMEWORK': ('Regulation (EC) No 1935/2004', 'Article 3 (as applicable)', FCM_URL),
    'FCM-PLASTICS': ('Regulation (EU) No 10/2011', 'Articles 15–16; Annex IV (as applicable)', PLASTIC_URL),
}


@dataclass(frozen=True)
class CaseContext:
    target: str = 'unknown'  # yes, no, unknown
    is_packaging: str = 'unknown'  # yes, no, unknown
    food_contact: str = 'unknown'  # yes, no, unknown
    eu_state: str = ''
    market_date: str = ''
    actor: str = ''
    intended_use: str = ''
    market: str = 'EU'
    subregion: str = ''
    custom_market: str = ''
    packaging_level: str = 'unknown'
    integral_part: str = 'unknown'
    empty_packaging: str = 'unknown'
    annex_i_reference: str = ''
    market_supply_mode: str = ''
    classification_reason: str = ''


@dataclass(frozen=True)
class Finding:
    code: str
    status: str
    subject: str
    evidence: str
    conclusion: str
    action: str
    law: str
    legal_url: str
    law_version: str = '須核對分析日現行法規與適用時點'

    def asdict(self):
        return asdict(self)


def evaluate(product: Product, ctx: CaseContext) -> list[Finding]:
    """無客戶用途、法律角色及市場資訊時不宣稱違規或合規。"""
    checks = []

    def add(code, status, subject, evidence, conclusion, action, ref):
        law_name, clauses, url = REFERENCES[ref]
        checks.append(Finding(code, status, subject, evidence, conclusion,
                              action, f'{law_name} — {clauses}', url))

    # 敘述事實：與法規判定區分，未見資料只顯示未取得。
    for key, label in [('sku','產品識別'), ('name','品名'), ('material','材料名稱'),
                       ('dimensions','尺寸'), ('capacity','容量'), ('weight','重量'),
                       ('packing','供貨包裝量')]:
        value = getattr(product, key, '')
        if key == 'name' and value == '未能可靠辨識品名':
            value = ''
        proof = product.fields.get(key)
        if value:
            source = f'{proof.document} p.{proof.page}：「{proof.quote[:110]}」' if proof else '人工覆核值（無原文直接引句）'
            add('DATA-'+key.upper(), '資料已取得' if proof else '人工修正待佐證',label,source,
                f'記載值：{value}。目前已記錄文件內容；對應法規項目待查核。',
                '核對與供貨實物／最新規格是否一致。', 'PPWR-DOCUMENTS')
    if ctx.target == 'no':
        add('SCOPE', '不在本次歐盟預審範圍','銷售市場',ctx.eu_state or '非歐盟目的地',
            '本次案例未申報向歐盟市場提供。', '如市場變更，重新啟動歐盟法規適用性評估。','PPWR-DEFINITION')
        return checks
    if ctx.target == 'unknown':
        add('SCOPE','待確認適用性','歐盟出口／市場', '尚未指定歐盟銷售事實',
            '僅憑供應商規格書無法認定產品是否進入歐盟市場。',
            '確認是否投放／提供至歐盟、會員國及日期。','PPWR-DEFINITION')
        return checks
    for gap in classification_gaps(ctx):
        add(gap['code'],gap['status'],gap['subject'],gap['evidence'],
            '包裝法律分類仍須依商品功能、用途及交易情境人工確認。',
            gap['action'],'PPWR-DEFINITION')
    if ctx.is_packaging == 'no':
        add('CLASSIFY','人工分類結論待覆核','包裝定義',ctx.intended_use,
            '使用者標記非包裝；仍應留存基於設計、用途、銷售方式的分類理由。',
            '法遵人員確認 Article 3／Annex I 是否確實不適用。','PPWR-DEFINITION')
        return checks
    if ctx.is_packaging == 'unknown':
        add('CLASSIFY','待確認適用性','是否屬於 PPWR 包裝',ctx.intended_use or product.intended_use,
            '型錄名稱、空容器或材料本身均不足以直接確定法律分類。',
            '確認功能、實際裝填／銷售模式及不可分割性。','PPWR-DEFINITION')
        return checks
    # 只在明確 EU + 包裝的場景啟用與供應鏈、文件關聯的檢核。
    if not ctx.actor.strip():
        add('ROLE','待確認適用性','供應鏈法定身分','尚無交易角色／正式合約',
            '同一包材在不同交易鏈的供應商、製造商與進口商義務可能不同。',
            '取得供貨合約、製造商名稱與進口商／上市角色。','PPWR-ROLES')
    else:
        add('ROLE','已取得情境待法律核對','供應鏈法定身分',ctx.actor,
            '已記錄企業申報角色；下一步核對 PPWR 定義與責任分工。',
            '覆核合約及角色適用條文。','PPWR-ROLES')
    add('DOCS','待查核證據','技術文件與符合性評估',f'來源：{product.source} p.{product.page}',
        '目前上傳文件可作為技術文件的部分材料；尚未審查是否已有完整的 Annex VII 相關證據。',
        '依確認適用的 Articles 5–12 要求建立證據索引與風險評估，再由責任製造商核准。','PPWR-DOCUMENTS')
    for stage in staged_requirements(ctx):
        checks.append(Finding(stage['code'],stage['status'],stage['subject'],
                              stage['evidence'],stage['clause']+'：依上市日期進行適用性預審；'
                              '適用性預審結果已記錄，正式查核狀態依證據與日期更新。',
                              stage['action'],
                              'Regulation (EU) 2025/40 — '+stage['clause'],
                              stage['url']))
    # Food contact is conditional; the product name can suggest but not decide.
    if ctx.food_contact == 'unknown':
        add('FOOD','待確認適用性','食品接觸材料',product.name,
            '需依預定接觸食品的狀態、材質及使用條件判斷。',
            '確認是否直接／合理預期食品接觸，以及接觸條件。','FCM-FRAMEWORK')
    elif ctx.food_contact == 'yes':
        add('FOOD','需要依用途審核','食品接觸材料',ctx.intended_use or product.name,
            '確認適用食品接觸材料一般規定，不能把「食品級」商業宣稱當成檢驗證據。',
            '取得該產品及其使用條件對應之食品接觸證明與支持性資料。','FCM-FRAMEWORK')
        if re.search(r'(?<![A-Z])(?:PP|PET|PS|PE|C-PET)(?![A-Z])', product.material.upper()):
            add('FCM-PLASTIC','針對性查核','塑膠食品接觸材料',product.material,
                '塑膠材料需按材料、接觸條件及適用規定核對聲明與支持性證據。',
                '向責任製造商調閱適用的 DoC、遷移試驗或支持性文件。','FCM-PLASTICS')
        add('PFAS','針對性查核','食品接觸包裝 PFAS 相關限制',ctx.market_date or '市場日期未提供',
            '需核對 Article 5 相關限值、適用日期及支援檢驗／供應鏈資料。',
            '確認適用條件後，調閱相符產品／批次的物質證據。','PPWR-SUBSTANCES')
    return checks


class LegalIndex:
    """只匯入實際官方 PDF，保留來源網址、SHA、頁碼；FTS 不被當成法規結論。"""

    def __init__(self, directory: str | Path):
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / 'laws.sqlite3'
        with self._conn() as conn:
            conn.executescript('''
            CREATE TABLE IF NOT EXISTS legal_sources (
              sha TEXT PRIMARY KEY, title TEXT, official_url TEXT, revision TEXT,
              file_name TEXT, pages INTEGER, imported_at TEXT);
            CREATE VIRTUAL TABLE IF NOT EXISTS fragments USING fts5(
              source_sha UNINDEXED, page UNINDEXED, section UNINDEXED, content,
              tokenize='unicode61');
            ''')

    def _conn(self):
        return sqlite3.connect(self.path)

    def import_pdf(self, content: bytes, filename: str, official_url: str,
                   revision: str) -> dict:
        if not official_url.startswith(('https://eur-lex.europa.eu/', 'https://commission.europa.eu/')):
            raise ValueError('只接受 EU 官方網域的來源網址。')
        if not content.startswith(b'%PDF-'):
            raise ValueError('請上傳 EU 官方 PDF 全文。')
        pdf = pymupdf.open(stream=content, filetype='pdf')
        try:
            if len(pdf) < 3:
                raise ValueError('文件頁數過少；拒絕將摘要視為官方全文。')
            all_pages = [(i+1, pg.get_text('text', sort=True)) for i, pg in enumerate(pdf)]
        finally:
            pdf.close()
        combined = '\n'.join(t for _,t in all_pages).lower()
        if 'european union' not in combined[:30000] and 'europäische union' not in combined[:30000]:
            raise ValueError('無法從文字確認 EU 官方標記；請上傳文字層完整的官方 PDF。')
        if len(combined) < 4500:
            raise ValueError('沒有足夠可搜尋文字；掃描檔須先完成 OCR。')
        if '32025R0040' in official_url and '2025/40' not in combined:
            raise ValueError('檔案內容未找到 Regulation (EU) 2025/40，不能入庫為 PPWR 官方全文。')
        digest = sha256(content).hexdigest()
        section_re = re.compile(r'\b(?:Article|ANNEX)\s+(?:\d+|[IVX]+)', re.I)
        fragments = []
        for page, text in all_pages:
            section = '頁面未辨識條號'
            match = section_re.search(text)
            if match:
                section = match.group(0).strip()
            blocks = [text[i:i+1800] for i in range(0,len(text),1500)]
            for block in blocks:
                if block.strip():
                    fragments.append((digest,str(page),section,block))
        with self._conn() as conn:
            conn.execute('''INSERT OR REPLACE INTO legal_sources VALUES (?,?,?,?,?, ?, datetime('now'))''',
                         (digest,filename,official_url,revision,filename,len(all_pages)))
            conn.execute('DELETE FROM fragments WHERE source_sha=?',(digest,))
            conn.executemany('INSERT INTO fragments VALUES (?,?,?,?)',fragments)
        return {'sha256':digest, 'pages':len(all_pages),'fragments':len(fragments)}

    def sources(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute('SELECT sha,title,official_url,revision,pages FROM legal_sources ORDER BY imported_at DESC').fetchall()
        return [dict(sha=r[0],title=r[1],url=r[2],revision=r[3],pages=r[4]) for r in rows]

    def search(self, query: str, limit: int = 8) -> list[dict]:
        tokens = re.findall(r'[A-Za-z0-9]{2,}',query)
        if not tokens:
            return []
        safe = ' OR '.join('"'+t.replace('"','')+'"' for t in tokens[:10])
        with self._conn() as conn:
            results = conn.execute('''SELECT f.source_sha, f.page, f.section,
            snippet(fragments,3,'[',']','…',30), s.official_url,s.revision
            FROM fragments f JOIN legal_sources s ON f.source_sha=s.sha
            WHERE fragments MATCH ? ORDER BY bm25(fragments) LIMIT ?''', (safe,limit)).fetchall()
        return [dict(sha=r[0],page=r[1],section=r[2],quote=r[3],url=r[4],revision=r[5]) for r in results]
