"""PackProof Annex VII / Annex VIII bilingual official-format draft generator.

Output is always two separate Word documents. Unverified or missing items
are marked in red. Packaging compliance is NEVER asserted automatically.
Local-only: no external API or network requests.
"""
from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import re

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

EU_URL = 'https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng'
SHA = '[NOT PROVIDED]'

T={
'en':{
    'font':'Times New Roman',
    'header':'REGULATION (EU) 2025/40  |  ANNEX VII / ANNEX VIII',
    'footer':'PPWR Annex VII / Annex VIII  •  LCD010  •  Draft for manufacturer verification  •  02 November 2026',
    'intro':'PREPARATION STATUS',
    'warning':'',
    'basis':'Legal basis: Regulation (EU) 2025/40, Articles 15, 16, 38 and 39; Annex VII (Module A) and Annex VIII. Source: '+EU_URL,
    'source':'Source material: TEHMAG FOODS, 德麥包材 2020 product catalogue, p. 23.',
    'ann7':'ANNEX VII',
    'subtitle7':'Conformity assessment procedure — Module A — Internal production control',
    'one':'1. Internal production control',
    'one_content':'The manufacturer applies internal production control to the packaging in accordance with Annex VII, point 1. Product classification, intended EU use and economic-operator role: [TO BE CONFIRMED].',
    'two':'2. Technical documentation',
    'two_content':'Technical documentation pursuant to Annex VII, point 2(a)–(f).',
    'a':'(a) General description of the packaging and its intended use',
    'a_body':'Product: Yokohama Cup (橫濱杯), catalogue reference LCD010. Claimed material: PP (polypropylene). Nominal capacity: 100 cc. Dimensions: diameter 6.6 cm × height 4.7 cm. Pack size: 65 pieces per sleeve; 780 pieces per carton. Catalogue-described use: dessert/food cup, water-bath heating, claimed heat resistance of 120 °C. Source: product catalogue p. 23.\nLegal packaging status and classification (sales packaging, service packaging or not packaging) are NOT DETERMINED: verify the actual purpose, manner of sale/filling, destination Member State, whether the item is sold empty to the final consumer, and the entity placing it on the EU market.',
    'b':'(b) Conceptual design, manufacturing drawings and materials of components',
    'b_body':'Catalogue image and dimensions are available as descriptive information (p. 23). Production drawing, bill of materials, polymer grade, additives, pigments, food-contact layers, component weights, and supplier batch identifiers: NOT PROVIDED. The separate PET lid LCD01102 appearing on the same catalogue page must not be attributed to the PP cup LCD010.',
    'c':'(c) Descriptions and explanations for drawings, schemes and operation',
    'c_body':'The catalogue describes a water-bath heating use and a 120 °C temperature-resistance claim (p. 23). No documented test method, thermal test report, drawings or operational limits have been provided. Validate the food-contact use and temperature/time scenarios before relying on these statements.',
    'd':'(d) List of standards, common specifications and other technical specifications',
    'd_items':[
      '(i) Harmonised standards applied in full or in part: NOT IDENTIFIED in the supplied catalogue.',
      '(ii) Common specifications applied in full or in part: NOT IDENTIFIED in the supplied catalogue.',
      '(iii) Other relevant technical specifications used for measurement or calculation: NOT PROVIDED; only nominal catalogue dimensions and capacity are available.',
      '(iv) Parts of harmonised standards or common specifications applied only partially: NOT DETERMINED.',
      '(v) Solutions adopted when no such standards/specifications are applied: NOT DOCUMENTED.'
    ],
    'e':'(e) Qualitative description of assessments under Articles 6, 10 and 11',
    'e_body':'No documented recyclability assessment, packaging-minimisation assessment, or reusable-packaging assessment is supplied. Applicability and commencement dates must be checked for the actual packaging type and date of EU market placement; requirements that are not yet applicable must not be reported as present-day breaches. As relevant, assess Article 5 substance restrictions separately, including rules for food-contact packaging. Assessment records: [TO BE CONFIRMED].',
    'f':'(f) Test reports',
    'f_body':'NONE PROVIDED with the catalogue. Obtain only reports relevant to the verified classification and intended use. If food-contact plastic packaging is confirmed, seek applicable food-contact declaration/supporting evidence and use-condition / migration test information. The sales-catalogue statement “PP” or “120 °C” is not a test report.',
    'three':'3. Manufacturing',
    'three_body':'The manufacturing process and monitoring arrangements to ensure continuous conformity with technical documentation are NOT DOCUMENTED. Manufacturer identity, production controls, material change management, traceability and batch records remain to be verified.',
    'four':'4. Declaration of conformity',
    'four_body':'Declaration number: [NOT ASSIGNED]. Issue date: [NOT PROVIDED].',
    'five':'5. Authorised representative',
    'five_body':'Authorised representative and written mandate (where applicable): [TO BE CONFIRMED].',
    'ann8':'ANNEX VIII',
    'subtitle8':'EU declaration of conformity No (*) [NOT ASSIGNED]',
    'eight_fields':[
      ('1. No … (unique identification of the packaging):','LCD010 (catalogue product reference only); manufacturer-controlled unique identifier and version: [TO BE CONFIRMED].'),
      ('2. Name and address of the manufacturer and, where applicable, the manufacturer’s authorised representative:','[LEGAL MANUFACTURER NAME AND FULL ADDRESS NOT VERIFIED]. The catalogue publisher / distributor must not be presumed to be the PPWR manufacturer. Authorised representative: [IF APPLICABLE].'),
      ('3. This declaration of conformity is issued under the sole responsibility of the manufacturer.',''),
      ('4. Object of the declaration (identification of the packaging allowing traceability): description of the packaging:','Yokohama Cup / 橫濱杯, catalogue LCD010; PP; nominal capacity 100 cc; diameter 6.6 cm × height 4.7 cm; sleeve 65 pieces, carton 780 pieces. Intended EU packaging use, manufacturer product version and traceability data: [TO BE VERIFIED].'),
      ('5. The object of the declaration referred to point 4 is in conformity with the relevant Union harmonisation legislation:','[TO BE COMPLETED: applicable Union legislation and provisions]'),
      ('6. References to the relevant harmonised standards or the common specifications used or references to the other technical specifications in relation to which conformity is declared:','[NOT ESTABLISHED — enter only standards/specifications actually applied and documented].'),
      ('7. Where applicable, the notified body … (name, address, number) … performed … (description of intervention) … and issued the certificate(s):','[TO BE ASSESSED]. PPWR Annex VII Module A is an internal production control procedure. Do not invent a notified body or certificate.'),
      ('8. Additional information:','Document source: TEHMAG FOODS 2020 catalogue, p. 23. Destination Member State and document language: [TO BE CONFIRMED].')
    ],
    'signed':'Signed for and on behalf of: [MANUFACTURER — NOT VERIFIED]',
    'place':'(place and date of issue): [NOT ENTERED]',
    'sig':'(name, function) (signature): [NOT SIGNED]',
    'footnote':'(*) Identification number of the declaration.',
    'ref':'REFERENCE TO SOURCE / EVIDENCE CONTROL',
    'refbody':f'Original catalogue: dm_128-2_compressed.pdf; p. 23 / 60; SHA-256: {SHA}. Original article and Annex VII/VIII: {EU_URL}. Source page records catalogue claims; laboratory evidence is listed by test-report reference.',
},
'zh':{
    'font':'Noto Serif CJK TC',
    'header':'Regulation (EU) 2025/40  |  附件 VII / 附件 VIII',
    'footer':'PPWR 附件 VII / 附件 VIII  •  LCD010  •  台灣企業內部審閱譯本  •  2026 年 11 月 2 日',
    'intro':'文件狀態',
    'warning':'',
    'basis':'法源：Regulation (EU) 2025/40 第 15、16、38、39 條，以及附件 VII（Module A）與附件 VIII。官方原文：'+EU_URL,
    'source':'資料來源：TEHMAG FOODS《德麥包材 2020》產品型錄，第 23 頁。',
    'ann7':'附件 VII',
    'subtitle7':'符合性評估程序 — 模組 A — 內部生產管制',
    'one':'1. 內部生產管制',
    'one_content':'製造商依附件 VII 第 1 點執行內部生產管制。產品的包裝分類、預定歐盟用途及經濟營運者身分：[待確認]。',
    'two':'2. 技術文件',
    'two_content':'依附件 VII 第 2 點 (a) 至 (f) 整理技術文件。',
    'a':'(a) 包裝的一般說明及預定用途',
    'a_body':'產品：橫濱杯，型錄編碼 LCD010。宣稱材質：PP（聚丙烯）。標示容量：100 cc。尺寸：直徑 6.6 cm × 高 4.7 cm。包裝數量：每支 65 個、每箱 780 個。型錄所述用途及特性：甜點食品杯，可隔水加熱（水浴法），標示耐熱 120°C。出處：第 23 頁。\n是否屬銷售包裝、服務包裝或不屬 PPWR 包裝，尚無法認定；應依實際設計及銷售／填裝方式、是否空杯零售給最終消費者、歐盟目的國與首次提供市場的主體進一步確認。',
    'b':'(b) 概念設計、製造圖面及組件材料',
    'b_body':'型錄第 23 頁提供照片及尺寸作為描述資料；未提供正式製造圖、BOM、PP 樹脂牌號、添加劑、色料、食品接觸層、各組件重量及供應批號。同頁型錄編碼 LCD01102 的 PET 杯蓋另列為獨立產品，與 LCD010 杯身分開歸檔。',
    'c':'(c) 理解設計圖、示意圖及包裝運作所需的說明',
    'c_body':'型錄第 23 頁記載可採水浴法及耐熱 120°C 宣稱，但沒有提供試驗方法、熱性能報告、製造圖面或操作限制。正式使用前應確認預定食品接觸情境與實際溫度、接觸時間。',
    'd':'(d) 標準、共通規範及其他技術規格清單',
    'd_items':[
      '(i) 全部或部分採用之協調標準：型錄未載明。',
      '(ii) 全部或部分採用之共通規範：型錄未載明。',
      '(iii) 量測或計算所用其他技術規格：尚未提供，僅見型錄標示的尺寸與容量。',
      '(iv) 部分採用之標準或共通規範所涉及部分：未確認。',
      '(v) 未採用前述標準或規範時所使用之替代符合性解決方案：未建立文件。'
    ],
    'e':'(e) 第 6、10、11 條評估方式的定性說明',
    'e_body':'目前未取得回收性評估、包裝最小化評估或可重複使用包裝的評估文件。須先確認產品分類、真正適用的要求及各條款施行時點；各項義務依適用日期與例外條件列示查核狀態。若確認作為食品接觸包裝，另行評估第 5 條受限制物質要求。評估紀錄：[待確認]。',
    'f':'(f) 試驗報告',
    'f_body':'型錄未附任何試驗報告。確定產品分類與實際使用情境後，僅請求適用的檢驗及佐證文件。如屬食品接觸塑膠包裝，應調閱食品接觸適用的聲明、支持性資料及使用條件／遷移試驗資訊。型錄中的「PP」、「120°C」屬供應商宣稱；請用相應試驗報告核對。',
    'three':'3. 製造',
    'three_body':'未取得足以證明量產產品持續符合技術文件的製程及監督紀錄。須查明製造商、產品變更管理、原料追溯、生產批次與品質管制紀錄。',
    'four':'4. 符合性聲明',
    'four_body':'聲明編號：[尚未編配]。核發日期：[尚未提供]。',
    'five':'5. 授權代表',
    'five_body':'授權代表與書面授權（如適用）：[待確認]。',
    'ann8':'附件 VIII',
    'subtitle8':'歐盟符合性聲明編號 (*) [尚未編配]',
    'eight_fields':[
      ('1. 包裝唯一識別編號：','LCD010（僅型錄料號）；正式製造商管控的產品唯一識別碼及版本：[待確認]。'),
      ('2. 製造商名稱及地址；如有適用，並列製造商授權代表：','[法定製造商名稱與完整地址尚未驗證]。法定製造商以供貨合約及企業登記資料確認。授權代表：[如適用，待填]。'),
      ('3. 本符合性聲明由製造商負單獨責任簽發。',''),
      ('4. 聲明標的（足供追溯的包裝識別）及包裝描述：','橫濱杯（LCD010）；型錄標示 PP、100 cc、直徑 6.6 cm × 高 4.7 cm、每支 65 個／每箱 780 個。實際歐盟包裝用途、製造商產品版本與批次追溯資料：[待驗證]。'),
      ('5. 第 4 項聲明標的符合法定相關歐盟調和法規：','[待填：經完成評估確認的適用歐盟法規及條款]'),
      ('6. 聲明所引用之協調標準、共通規範或其他技術規格：','[尚未建立，僅可填入確實已使用並可提出證據之規格]。'),
      ('7. 如適用，公告機構名稱、地址、編號、執行工作及核發證書：','[待判斷是否適用]。PPWR 附件 VII 模組 A 原則採內部生產管制，公告機構及證書欄位依實際程序與正式文件填列。'),
      ('8. 其他資訊：','資料來源：TEHMAG FOODS《德麥包材 2020》型錄第 23 頁。目的會員國及文件語言：[待確認]。')
    ],
    'signed':'簽署所代表的製造商：[尚未驗證]',
    'place':'（簽署地點與日期）：[尚未填寫]',
    'sig':'（姓名、職稱及簽名）：[未簽署]',
    'footnote':'(*) 指符合性聲明的識別編號。',
    'ref':'資料來源與證據追溯',
    'refbody':f'原始型錄：dm_128-2_compressed.pdf；第 23/60 頁；SHA-256：{SHA}。歐盟官方條文及附件：{EU_URL}。型錄頁面記錄廠商刊載內容；實驗室佐證請參照相應試驗報告。'
}
}



# Flag missing, pending, unsigned and unverified segments in red; avoid changing
# confirmed catalogue values. Bracket placeholders are always marked red.
PENDING_RE = re.compile(
    r"\[[^\]\n]{1,160}\]"
    r"|\b(?:NOT\s+(?:YET\s+)?(?:PROVIDED|VERIFIED|CONFIRMED|"
    r"DETERMINED|DOCUMENTED|IDENTIFIED|ASSIGNED|ENTERED|SIGNED|ISSUED|"
    r"ESTABLISHED|ASSESSED|OPERATIVE|AVAILABLE)|NONE PROVIDED|"
    r"UNISSUED(?:\s+WORKING DRAFT)?|TO BE (?:CONFIRMED|VERIFIED|ASSESSED)|"
    r"NO CONFORMITY ASSERTION(?: IS MADE IN THIS DRAFT)?|"
    r"not yet (?:assessed|established|verified|available|issued|signed|determined)|"
    r"remain(?:s)? to be verified|not been (?:established|provided|verified|issued|assessed|identified)|"
    r"no documented|no authorised representative|no assigned declaration number)\b"
    r"|(?:尚未(?:確認|提供|驗證|取得|簽署|核發|載明|建立|編配|評估|記載|填寫|釐清|完成)|未提供|未確認|未取得|未載明|未簽署|未核發|"
    r"未編配|未建立文件|未能可靠辨識|待確認|待補|待填|待驗證|待查|"
    r"待判斷|待簽署|待覆核|未驗證|未核實|尚無法認定|無法證明|不能確認|不得直接作為正式|"
    r"不作任何已符合聲明)",
    re.IGNORECASE,
)
RED = RGBColor(191, 0, 0)


def add_colored_runs(paragraph, text: str, lang: str, bold: bool = False):
    """Split a paragraph so that only unknown/blank spans are highlighted."""
    last = 0
    for hit in PENDING_RE.finditer(text):
        if hit.start() > last:
            run = paragraph.add_run(text[last:hit.start()])
            set_font(run, lang)
            run.bold = bold
        run = paragraph.add_run(hit.group())
        set_font(run, lang)
        run.bold = bold
        run.font.color.rgb = RED
        last = hit.end()
    if last < len(text):
        run = paragraph.add_run(text[last:])
        set_font(run, lang)
        run.bold = bold


def set_font(run, language):
    font_name = T[language]['font']
    run.font.name = font_name
    run.font.size = Pt(9.6)
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.rFonts
    if fonts is None:
        fonts = OxmlElement('w:rFonts')
        rpr.insert(0, fonts)
    for attr in ('ascii', 'hAnsi', 'eastAsia', 'cs'):
        fonts.set(qn('w:' + attr), font_name)


def add_text(doc, content, lang):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = 1.10
    for pos, segment in enumerate(str(content).split('\n')):
        if pos:
            p.add_run().add_break()
        add_colored_runs(p, segment, lang)
    return p


def add_heading(doc, title, lang, level=2):
    p = doc.add_paragraph(style='Heading ' + str(level))
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(7 if level == 2 else 5)
    p.paragraph_format.space_after = Pt(2.5)
    add_colored_runs(p, str(title), lang, bold=True)
    return p


def _v(value, lang):
    if value and str(value).strip() not in ('未能可靠辨識品名', '未辨識', 'None'):
        return str(value).strip()
    return '[NOT PROVIDED IN SUPPLIED DOCUMENT]' if lang == 'en' else '[上傳文件未提供／待確認]'



# This glossary contains only terminology verified for the bundled catalogue
# demonstration. Other manufacturers' labels must not be silently translated.
EN_PRODUCT_GLOSSARY = {
    '橫濱杯': 'Yokohama Cup',
    '透明水晶杯': 'Clear Crystal Cup',
    'FM金字烘焙紙': 'FM Gold Print Baking Paper',
    'FM銀字烘焙紙': 'FM Silver Print Baking Paper',
    '六角果醬瓶(含蓋)': 'Hexagonal Jam Jar (with Lid)',
}


def english_rendering(value: str, kind: str) -> str:
    """Translate only supported short catalogue phrases without an external AI.

    Never invent a legal English name, material composition or declaration.
    If unfamiliar Chinese remains, highlight the translation uncertainty in red.
    """
    value = (value or '').strip()
    if not value or value.startswith('[NOT PROVIDED'):
        return value or '[NOT PROVIDED IN SUPPLIED DOCUMENT]'
    if kind == 'name':
        normalised = re.sub(r'\s+', '', value)
        if normalised in EN_PRODUCT_GLOSSARY:
            return EN_PRODUCT_GLOSSARY[normalised]
    if kind == 'material':
        water_bath = bool(re.search('水浴|隔水加熱', value))
        polymer = re.match(r'^\s*(C[- ]?PET|PET|PP|PS|PE|HDPE|LDPE|PVC)\b', value, re.I)
        if polymer:
            return (polymer.group(1).upper() +
                    (' (water-bath heating stated in source)' if water_bath else ''))
    if kind == 'dimensions':
        value = value.replace('直徑', 'diameter ')
        value = value.replace('內徑', 'inner diameter ')
        value = value.replace('寬', 'width ').replace('長', 'length ')
        value = value.replace('高', 'height ').replace('厚度', 'thickness ')
        value = value.replace('Ｘ', ' x ').replace('×', ' x ')
        value = re.sub(r'(?<=cm)[Xx](?=\s*(?:H|\d))', ' x ', value)
        value = re.sub(r'\bH(?=\s*\d)', 'height ', value)
    if kind == 'packing':
        value = value.replace('個/支', ' pcs/sleeve')
        value = value.replace('個/箱', ' pcs/carton')
        value = value.replace('張/包', ' sheets/pack')
        value = value.replace('片/包', ' pcs/pack')
        value = value.replace('個/包', ' pcs/pack')
    if kind == 'properties':
        value = value.replace('耐熱', 'claimed heat resistance ')
        value = value.replace('℃', ' °C')
        value = value.replace('不可直火', '; no direct flame (source claim)')
    if kind == 'intended_use':
        value = value.replace('裝茶葉', 'container for tea leaves')
    if re.search(r'[\u3400-\u9fff]', value):
        return '[ENGLISH TRANSLATION NOT VERIFIED] (original: ' + value + ')'
    return value

def _strings_for_product(lang, product=None, analysis=None, source_hash='', context=None):
    """Preserve the statutory headings while tailoring body to uploaded product."""
    s = deepcopy(T[lang])
    context = context if isinstance(context,dict) else {}
    workspace = context.get("workflow") if isinstance(context.get("workflow"),dict) else {}
    if product is None:
        raise ValueError('A selected uploaded product is required to generate a document')

    sku = _v(getattr(product, 'sku', ''), lang)
    name = _v(getattr(product, 'name', ''), lang)
    mat = _v(getattr(product, 'material', ''), lang)
    dim = _v(getattr(product, 'dimensions', ''), lang)
    weight = _v(getattr(product, 'weight', ''), lang)
    cap = _v(getattr(product, 'capacity', ''), lang)
    packing = _v(getattr(product, 'packing', ''), lang)
    use = _v(context.get('intended_use') or getattr(product, 'intended_use', ''), lang)
    claims = _v(getattr(product, 'properties', ''), lang)
    page = getattr(product, 'page', '') or '[TO BE CONFIRMED]'
    origin = Path(str(getattr(product, 'source', '') or 'uploaded_document')).name
    if analysis and hasattr(analysis, 'sha256'):
        source_hash = analysis.sha256
    digest = source_hash or ('[NOT PROVIDED]' if lang == 'en' else '[待確認]')
    s['footer'] = (f'PPWR Annex VII / Annex VIII  •  {sku}'
                   if lang == 'en' else
                   f'PPWR 附件 VII / 附件 VIII  •  {sku}')
    s['source'] = (
        f'Supplied file: {origin}, page {page}, product {sku} ({english_rendering(name, "name")}). '
        'Only documentary claims from the uploaded file are recorded; '
        'Manufacturer and market information: [TO BE CONFIRMED]. '
        f'Document SHA-256: {digest}.'
        if lang == 'en' else
        f'上傳文件：{origin}，第 {page} 頁，料號 {sku}（{name}）。'
        '法定製造商與歐盟市場資訊：[待確認]。'
        f'原始檔 SHA-256：{digest}。'
    )
    en_name = english_rendering(name, 'name')
    en_mat = english_rendering(mat, 'material')
    en_dim = english_rendering(dim, 'dimensions')
    en_weight = english_rendering(weight, 'weight')
    en_cap = english_rendering(cap, 'capacity')
    en_packing = english_rendering(packing, 'packing')
    en_use = english_rendering(use, 'intended_use')
    en_claims = english_rendering(claims, 'properties')
    desc_en = (f'Product: {en_name}; catalogue/SKU: {sku}; stated material: {en_mat}; '
               f'dimensions: {en_dim}; capacity: {en_cap}; unit weight: {en_weight}; '
               f'packing: {en_packing}; intended use: {en_use}; properties/claims: {en_claims}. '
               f'Source: {origin}, p. {page}.')
    desc_zh = (f'產品：{name}；來源料號：{sku}；原文件記載材質：{mat}；'
               f'尺寸：{dim}；容量：{cap}；單件重量：{weight}；'
               f'包裝數量：{packing}；預定用途：{use}；特性／商業宣稱：{claims}。'
               f'來源：{origin}，第 {page} 頁。')
    desc = desc_en if lang == 'en' else desc_zh
    if lang == 'en':
        s['one_content'] = (
            'Internal production control under Annex VII, Module A. '
            f'Product {sku}; packaging classification, operator role and applicable requirements: '
            '[TO BE CONFIRMED].')
        s['a_body'] = desc + ('\nPackaging classification, intended EU placing on the market, '
                             'destination Member State and economic-operator role: [TO BE CONFIRMED].')
        s['b_body'] = (f'Available supplier description: material {en_mat}, dimensions {en_dim}, '
                       f'unit weight {en_weight}. Conceptual design and manufacturing drawings, '
                       'complete bill of materials, additives, surface layers, batch identifiers '
                       'and component-level material/weight records: [NOT PROVIDED IN SUPPLIED DOCUMENT].')
        s['c_body'] = (f'Stated intended use: {en_use}. Other claims: {en_claims}. '
                       'Supporting manufacturing drawings, operating limits and test methods '
                       'for such claims: [NOT PROVIDED IN SUPPLIED DOCUMENT].')
        s['d_items'][2] = ('(iii) Technical specifications, measurements or calculation methods: '
                           f'described dimensions {en_dim} and weight {en_weight}; documented method: '
                           '[NOT PROVIDED].')
        s['f_body'] = ('Test reports that specifically substantiate the applicable PPWR or '
                       'food-contact conformity requirements: [NOT PROVIDED WITH UPLOADED DOCUMENTS]. '
                       'Source report references: [NOT PROVIDED].')
        s['eight_fields'] = [
            (s['eight_fields'][0][0], f'{sku} (supplier reference only); manufacturer-controlled '
              'unique identification number and version: [TO BE CONFIRMED].'),
            (s['eight_fields'][1][0], '[LEGAL MANUFACTURER NAME AND FULL ADDRESS NOT VERIFIED]; '
              'authorised representative: [IF APPLICABLE].'),
            (s['eight_fields'][2][0], ''),
            (s['eight_fields'][3][0], desc + ' Manufacturer product revision, batch traceability '
              'and actual EU packaging purpose: [TO BE CONFIRMED].'),
            (s['eight_fields'][4][0], '[TO BE COMPLETED: applicable Union legislation and provisions].'),
            (s['eight_fields'][5][0], '[NOT PROVIDED: standards and specifications actually applied].'),
            (s['eight_fields'][6][0], '[TO BE CONFIRMED IF APPLICABLE].'),
            (s['eight_fields'][7][0], f'Supplier source: {origin}, p. {page}. '
              f'Member State language requirements: [TO BE CONFIRMED]. SHA-256: {digest}.')
        ]
        s['refbody'] = (f'Original supplied file: {origin}; page {page}; '
                         f'SHA-256: {digest}. Official EU legal text: {EU_URL}. '
                         ''
                         'Specification evidence reference.')
    else:
        s['one_content'] = (
            '依附件 VII 模組 A 執行內部生產管制。'
            f'產品 {sku} 之包裝分類、經濟營運者身分及適用要求：[待確認]。')
        s['a_body'] = desc + ('\n包裝法律分類、歐盟首次投放市場方式、目的會員國及'
                             '經濟營運者身分：[待確認]。')
        s['b_body'] = (f'供應商文件已有材質 {mat}、尺寸 {dim}、單件重量 {weight} 等描述。'
                       '正式製造圖面、完整 BOM、添加劑、表面接觸層、批次編號及各組件'
                       '重量／材質明細：[上傳文件未提供／待確認]。')
        s['c_body'] = (f'原文件預定用途：{use}。其他宣稱：{claims}。'
                       '佐證上述用途及宣稱之試驗方法、操作限制或製造說明：'
                       '[上傳文件未提供／待確認]。')
        s['d_items'][2] = ('(iii) 計算與量測技術規格：原文件所載尺寸 '
                           f'{dim}、重量 {weight}；正式方法：[尚未提供]。')
        s['f_body'] = ('與實際適用之 PPWR／食品接觸法規相符的試驗報告：'
                       '[本次上傳文件未提供]；報告編號及適用測試條件：[待確認]。')
        s['eight_fields'] = [
            (s['eight_fields'][0][0], f'{sku}（供應商料號）；製造商正式識別碼與版次：[待確認]。'),
            (s['eight_fields'][1][0], '[法定製造商名稱與完整地址尚未驗證]；授權代表：[如適用，待填]。'),
            (s['eight_fields'][2][0], ''),
            (s['eight_fields'][3][0], desc + ' 製造商版本、批次追溯與歐盟用途：[待確認]。'),
            (s['eight_fields'][4][0], '[待填：經完成評估確認的適用歐盟法規及條款]。'),
            (s['eight_fields'][5][0], '[尚未提供實際採用之標準或技術規格]。'),
            (s['eight_fields'][6][0], '[如適用，待確認]。'),
            (s['eight_fields'][7][0], f'來源文件：{origin}，第 {page} 頁。'
              f'目的會員國語言要求：[待確認]；原始檔 SHA-256：{digest}。')
        ]
        s['refbody'] = (f'上傳原始檔案：{origin}；第 {page} 頁；'
                         f'SHA-256：{digest}。歐盟官方條文：{EU_URL}。'
                         '產品規格來源索引。')

    # Populate the technical file from the case workspace. A missing register
    # entry says nothing about whether a supplier's original document contains
    # that fact; avoid fixed "not provided" statements when records exist.
    components = [c for c in workspace.get('components', []) if isinstance(c, dict)]
    evidence_items = [e for e in workspace.get('evidence', []) if isinstance(e, dict)]
    tests = [e for e in evidence_items if str(e.get('type', '')).strip() in (
        '食品接觸 DoC', '遷移測試', '物質／PFAS')]
    test_names = [
        str(e.get('report_id') or e.get('document') or '').strip()
        for e in tests if (e.get('report_id') or e.get('document'))
    ]
    # A supporting document with an unclassified type is still a recorded
    # source. Keep its identifier visible without calling it a passed test.
    other_evidence = [
        e for e in evidence_items
        if e not in tests and (e.get('document') or e.get('report_id'))
    ]
    other_refs = [
        (str(e.get('report_id') or '') + ' / ' + str(e.get('document') or '')).strip(' /')
        for e in other_evidence
    ]
    component_refs = [
        str(c.get('name') or '—') + ' / ' + str(c.get('material') or '—') +
        ' / ' + str(c.get('supplier') or '—') +
        ' / ' + str(c.get('design_assessment') or c.get('document') or '—')
        for c in components
    ]

    recorded_standards = [
        str(item.get('reference') if isinstance(item, dict) else item).strip()
        for item in (context.get('applied_standards') or [])
        if isinstance(item, (dict, str))
    ]
    recorded_standards = [item for item in recorded_standards if item and item != 'None']
    known_classification = str(context.get('packaging_level') or '').strip()
    known_actor = str(context.get('actor') or '').strip()
    known_destination = str(context.get('eu_state') or '').strip()
    known_date = str(context.get('market_date') or '').strip()
    usage = str(workspace.get('packaging_use') or '').strip()
    if lang == 'en':
        s['one_content'] = (
            'Module A internal production control; SKU ' + sku + '. '
            'Recorded packaging level: ' + (known_classification or '[TO BE CONFIRMED]') +
            '; supply role: ' + (known_actor or '[TO BE CONFIRMED]') + '.')
        s['a_body'] = (desc + '\nEU destination: ' +
                        (known_destination or '[TO BE CONFIRMED]') + '; market date: ' +
                        (known_date or '[TO BE CONFIRMED]') + '; role: ' +
                        (known_actor or '[TO BE CONFIRMED]') + '.')
        s['b_body'] = (
            f'Supplier specification records material {en_mat}, dimensions {en_dim}, '
            f'and weight {en_weight}. '
            + (f'{len(components)} component BOM row(s) are registered in the case workspace; '
               'materials, weights, suppliers and batches are listed in section 2(b). '
               if components else
               'No component BOM rows are registered in the case workspace. ')
            + 'Relevant supplier source references: ' +
              ('; '.join(other_refs[:8]) if other_refs else 'not yet recorded in the case')
              + '. '
            + ('Registered component sources: ' + '; '.join(component_refs[:5]) + '.'
               if component_refs else '')
        )
        s['c_body'] = (
            f'Supplier-declared use: {en_use}; declared properties: {en_claims}. '
            + ('Recorded packaging supply scenario: ' + usage + '. ' if usage else '')
            + 'Test methods and operating limits: see recorded documents in section 2(f).'
        )
        s['d_items'][0] = (
            '(i) Standards referenced by the case: ' + '; '.join(recorded_standards[:15])
            + '. Applicability and harmonised status require review.'
            if recorded_standards else
            '(i) Standards register: no references entered for this case.')
        s['d_items'][1] = '(ii) Common specifications: no references entered for this case.'
        s['d_items'][2] = (
            f'(iii) Product dimensions {en_dim}; unit weight {en_weight}; '
            'measurement source: supplier document and case evidence register.')
        if tests:
            s['f_body'] = (
                f'{len(tests)} test/declaration-related evidence entry/entries recorded: ' +
                ('; '.join(test_names[:15]) or 'identifiers pending') + '. '
                'Each entry has its recorded review status and product/batch link in section 2(f); '
                'recorded document review statuses are shown with each report.')
        else:
            s['f_body'] = (
                'No test/declaration entries are registered under section 2(f). '
                + ('Other case references: ' + '; '.join(other_refs[:8]) + '; '
                   if other_refs else '') +
                'Verify whether any of the source documents constitute an applicable test report.')
    else:
        s['one_content'] = (
            '依附件 VII 模組 A 整理內部生產管制資料。產品料號：' + sku +
            '；包裝層級：' + (known_classification or '[待確認]') +
            '；交易角色：' + (known_actor or '[待確認]') + '。')
        s['a_body'] = (
            desc + '\n歐盟目的國：' + (known_destination or '[待確認]') +
            '；供貨／上市日期：' + (known_date or '[待確認]') +
            '；交易角色：' + (known_actor or '[待確認]') + '。')
        s['b_body'] = (
            f'供應商文件記錄材質 {mat}、尺寸 {dim}、重量 {weight}。'
            + (f'案件工作台已登錄 {len(components)} 筆包裝 BOM，組件材質、重量、供應商及批次見本節明細。'
               if components else '案件工作台尚未登錄包裝 BOM，可由供應商文件或人工覆核補入。')
            + '相關供應商來源文件：' +
              ('、'.join(other_refs[:8]) if other_refs else '案件尚未登錄') + '。'
            + ('組件來源：' + '；'.join(component_refs[:5]) + '。'
               if component_refs else ''))
        s['c_body'] = (
            f'供應商記載用途：{use}；特性／宣稱：{claims}。'
            + ('工作台登錄的實際供貨情境：' + usage + '。' if usage else '')
            + '試驗報告如有登錄，列於第 2(f) 點。')
        s['d_items'][0] = (
            '(i) 案件登錄的參考標準：' + '；'.join(recorded_standards[:15]) +
            '；適用性及標準性質待逐項覆核。' if recorded_standards
            else '(i) 本案件尚未登錄參考標準。')
        s['d_items'][1] = '(ii) 本案件尚未登錄共通規範編號。'
        s['d_items'][2] = (
            f'(iii) 產品尺寸 {dim}、單件重量 {weight}；來源以供應商文件及案件證據索引為準。')
        if tests:
            s['f_body'] = (
                f'案件已登錄 {len(tests)} 筆與檢測／聲明有關的證據：' +
                ('、'.join(test_names[:15]) or '報告編號待補') +
                '。對應 SKU、批次、有效日期及覆核狀態見本節報告索引。')
        else:
            s['f_body'] = (
                '本案件尚未登錄適用的檢測／聲明報告。' +
                ('其他來源文件：' + '、'.join(other_refs[:8]) + '；' if other_refs else '') +
                '依產品用途核對相關試驗及正式報告。')

    # Keep the assessment and manufacturing sections consistent with the evidence
    # register, rather than inheriting demo-specific missing-document statements.
    design_records = [e for e in evidence_items if str(e.get('type', '')).strip() in
                      ('回收性資料', '設計／減量')]
    process_records = [e for e in evidence_items if str(e.get('type', '')).strip() ==
                       '製程／追溯']
    if lang == 'en':
        s['e_body'] = (
            'Articles 6, 10 and 11: ' +
            (str(len(design_records)) + ' recycling/design evidence record(s) have been '
             'entered in the case register; see the supporting report IDs and review '
             'status in the case evidence register.' if design_records else
             'No recycling/design assessment records are entered in this case register.')
            + ' Applicable requirements and implementation dates are reviewed per packaging type.'
        )
        s['three_body'] = (
            'Recorded manufacturer: ' + (str(workspace.get('manufacturer') or '').strip()
            or '[TO BE CONFIRMED]') + '. ' +
            (str(len(process_records)) +
             ' manufacturing/traceability evidence record(s) are listed in section 2(f).'
             if process_records else
             'No manufacturing/traceability evidence is registered in this case.')
        )
        declared = str(context.get('declaration_reference') or '').strip()
        s['four_body'] = 'Declaration reference: ' + (declared or '[NOT ASSIGNED]') + '.'
    else:
        s['e_body'] = (
            '第 6、10、11 條評估資料：' +
            (f'案件已登錄 {len(design_records)} 筆回收性／設計評估證據，'
             '文件編號、覆核狀態及 SKU 關聯見本節報告索引。' if design_records else
             '案件工作台尚未登錄回收性／設計評估資料。')
            + '依產品包裝類型及適用時點進行條款對照。'
        )
        s['three_body'] = (
            '案件登錄的製造商：' +
            (str(workspace.get('manufacturer') or '').strip() or '[待確認]') + '。' +
            (f'製程／追溯類證據已登錄 {len(process_records)} 筆，見本節報告索引。'
             if process_records else '案件工作台尚未登錄製程／追溯類證據。')
        )
        declared = str(context.get('declaration_reference') or '').strip()
        s['four_body'] = '符合性聲明編號：' + (declared or '[尚未編配]') + '。'

    # Annex VII point 2 expressly requires a nonconformity risk assessment.
    # Record the most material *evidence gaps* without expanding into a
    # full internal checklist or implying that an unregistered document is absent.
    risk_gaps = []
    if not str(getattr(product, 'material', '') or '').strip():
        risk_gaps.append('material identification')
    if not components:
        risk_gaps.append('component specification and weight evidence')
    if not known_date:
        risk_gaps.append('applicability date')
    if not tests:
        risk_gaps.append('applicable test-report evidence')
    if lang == 'en':
        s['two_content'] = (
            'Applicable requirements and non-conformity risk review: '
            + ('case evidence gaps include ' + ', '.join(risk_gaps[:3]) + '. '
               if risk_gaps else 'key product identification and evidence fields are registered. ')
            + 'Risk evaluation is based on the selected packaging type and relevant '
              'requirements under Articles 5–12, with supporting documents in points (a)–(f).'
        )
    else:
        risk_names = {
            'material identification': '材料識別',
            'component specification and weight evidence': '組件規格與重量證據',
            'applicability date': '適用日期',
            'applicable test-report evidence': '適用檢測報告證據',
        }
        s['two_content'] = (
            '適用要求與不符合風險評估：'
            + ('案件資料尚需核對' + '、'.join(risk_names[x] for x in risk_gaps[:3]) + '。'
               if risk_gaps else '產品識別與主要證據欄位已登錄。')
            + '依實際包裝類型與第 5 至 12 條適用要求進行風險判定，'
              '相關設計、材料及測試證據分列於本節 (a) 至 (f)。'
        )

    # Surface recorded deal context instead of leaving already-entered values
    # as entirely unknown. These are USER-DECLARED until corroborated.
    maker=str(workspace.get('manufacturer','') or '').strip()
    address=str(workspace.get('manufacturer_address','') or '').strip()
    state=str(context.get('eu_state','') or '').strip()
    actor=str(context.get('actor','') or '').strip()
    date=str(context.get('market_date','') or '').strip()
    importer=str(workspace.get('importer','') or '').strip()
    addendum=(
        (('User-provided export context (subject to verification): ' if lang=='en'
          else '使用者填寫的出口情境（待核對）：')+
          '; '.join(
              (('EU destination: ' if lang=='en' else '歐盟目的國：')+state if state else '',
               ('Supply role: ' if lang=='en' else '交易角色：')+actor if actor else '',
               ('Placing on market date: ' if lang=='en' else '供應／上市日期：')+date if date else '',
               ('Importer: ' if lang=='en' else '進口商：')+importer if importer else '')
          ).strip('; ')))
    if any((state,actor,date,importer)):
        s['a_body'] += '\n'+addendum
        s['one_content'] += '\n'+addendum
        old_field=s['eight_fields'][7]
        s['eight_fields'][7]=(old_field[0],old_field[1]+'\n'+addendum)
    if maker or address:
        desc=(maker if maker else ('[MANUFACTURER NOT PROVIDED]' if lang=='en' else '[製造商待提供]'))
        desc+='; '+(address if address else
            ('[FULL ADDRESS TO BE CONFIRMED]' if lang=='en' else '[完整地址待確認]'))
        desc+=('; [USER-DECLARED — LEGAL IDENTITY TO BE VERIFIED]' if lang=='en'
               else '；[使用者提供，法定身分待確認]')
        s['eight_fields'][1]=(s['eight_fields'][1][0],desc)
    return s




def _annex_vii_materials(doc, language, context):
    """Show recorded components under Annex VII point 2(b) only."""
    ws = context.get('workflow', {}) if isinstance(context, dict) else {}
    if not isinstance(ws, dict):
        return
    components = [c for c in ws.get('components', []) if isinstance(c, dict)]
    if not components:
        return
    zh = language == 'zh'
    doc.add_paragraph('組件材質明細' if zh else 'Packaging components', style='Heading 3')
    rows = [
        [str(c.get('name') or '—'), str(c.get('material') or '—'),
         str(c.get('weight_g') or '—'), str(c.get('supplier') or '—'),
         str(c.get('batch') or '—')]
        for c in components
    ]
    _minimal_table(doc, language,
                   ['組件', '材質', '重量 g', '供應商', '批次'] if zh
                   else ['Component', 'Material', 'Weight g', 'Supplier', 'Batch'], rows)


def _annex_vii_test_reports(doc, language, context):
    """Present only registered tests under point 2(f)."""
    ws = context.get('workflow', {}) if isinstance(context, dict) else {}
    if not isinstance(ws, dict):
        return
    kinds = {'食品接觸 DoC', '遷移測試', '物質／PFAS', '回收性資料', '設計／減量'}
    records = [e for e in ws.get('evidence', []) if isinstance(e, dict)
               and e.get('type') in kinds]
    if not records:
        return
    zh = language == 'zh'
    doc.add_paragraph('檢測及評估報告索引' if zh else 'Test and assessment reports',
                      style='Heading 3')
    _minimal_table(doc, language,
                   ['文件類別', '報告編號／檔案', '適用批次', '覆核狀態'] if zh
                   else ['Type', 'Report / document', 'Batch', 'Review status'],
                   [[str(e.get('type') or '—'),
                     str(e.get('report_id') or '—') + ' / ' +
                     str(e.get('document') or '—'),
                     str(e.get('batch') or '—'), str(e.get('status') or '—')]
                    for e in records])


def _minimal_table(doc, lang, heads, rows):
    """Simple monochrome table embedded in a mandatory Annex VII section."""
    if not rows:
        return
    tab = doc.add_table(rows=1, cols=len(heads))
    tab.style = 'Table Grid'
    tab.autofit = True
    for cell, head in zip(tab.rows[0].cells, heads):
        cell.text = head
    for row in rows:
        for cell, value in zip(tab.add_row().cells, row):
            cell.text = value[:140]
    for idx, row in enumerate(tab.rows):
        for cell in row.cells:
            if idx == 0:
                shd = OxmlElement('w:shd')
                shd.set(qn('w:fill'), 'EAEAEA')
                cell._tc.get_or_add_tcPr().append(shd)
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(1)
                for run in p.runs:
                    set_font(run, lang)
                    run.font.size = Pt(8.8)
                    run.bold = idx == 0



def create_document(language: str, product=None, analysis=None, context=None,
                    part: str = 'both') -> bytes:
    """Create separate technical file (VII) or unsigned declaration (VIII)."""
    if language not in ('zh', 'en'):
        raise ValueError('language must be zh or en')
    if part not in ('both', 'vii', 'viii'):
        raise ValueError('part must be both, vii or viii')
    if product is None:
        raise ValueError('必須提供實際分析產品，禁止沿用示範料號或產品資料。')
    if part == 'viii':
        # All Annex VIII routes use the same checked, official-model generator.
        # Import here to avoid a cycle with the case-workflow module.
        from .declaration_studio import create_annex_viii_document
        return create_annex_viii_document(language, product, analysis, context=context)
    s = _strings_for_product(language, product, analysis, context=context)
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.65)
    section.left_margin = Cm(2.1)
    section.right_margin = Cm(2.1)
    section.header_distance = Cm(1.05)
    section.footer_distance = Cm(1.05)
    for style_name in ['Normal', 'Heading 1', 'Heading 2']:
        style = doc.styles[style_name]
        style.font.name = s['font']
        style.font.size = Pt(9.6 if style_name == 'Normal' else
                             (13.5 if style_name == 'Heading 1' else 10.5))
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_after = Pt(3.2)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), s['font'])
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_colored_runs(header, s['header'], language, bold=True)
    for run in header.runs:
        run.font.size = Pt(8)
    foot = section.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_colored_runs(foot, s['footer'], language)
    for run in foot.runs:
        run.font.size = Pt(8)
    doc.core_properties.author = 'PackProof'
    sku = product.sku
    doc.core_properties.title = f'PPWR {part.upper()} — {sku} — UNSIGNED'

    if part in ('both', 'vii'):
        add_heading(doc, s['ann7'], language, level=1)
        add_text(doc, s['subtitle7'], language)
        for h, b in [('one','one_content'), ('two','two_content'),
                     ('a','a_body'), ('b','b_body'), ('c','c_body')]:
            add_heading(doc, s[h], language)
            add_text(doc, s[b], language)
            if h == 'b':
                _annex_vii_materials(doc, language, context)
        add_heading(doc, s['d'], language)
        for item in s['d_items']:
            add_text(doc, item, language)
        for h, b in [('e','e_body'), ('f','f_body'),
                     ('three','three_body'), ('four','four_body'), ('five','five_body')]:
            add_heading(doc, s[h], language)
            add_text(doc, s[b], language)
            if h == 'f':
                _annex_vii_test_reports(doc, language, context)
    if part == 'both':
        doc.add_page_break()
    if part in ('both', 'viii'):
        add_heading(doc, s['ann8'], language, level=1)
        add_heading(doc, s['subtitle8'], language)
        for heading, value in s['eight_fields']:
            add_heading(doc, heading, language)
            if value:
                add_text(doc, value, language)
        for key in ('signed', 'place', 'sig', 'footnote'):
            add_text(doc, s[key], language)
        # Annex VIII ends after the official declaration fields and signature line.
        # Source metadata is already placed in the preparation-status section.
    output = BytesIO()
    doc.save(output)
    content = output.getvalue()
    if part in ('vii', 'both'):
        from .document_templates import validate_annex_vii_skeleton
        validate_annex_vii_skeleton(content, language)
    return content


def two_language_documents(product=None, analysis=None, context=None) -> tuple[bytes, bytes]:
    """Return independently editable Traditional Chinese and English DOCX bytes."""
    return (create_document('zh', product, analysis, context=context),
            create_document('en', product, analysis, context=context))


def split_annex_documents(product=None, analysis=None, context=None) -> dict[str, bytes]:
    """Return distinct Annex VII technical files and unsigned Annex VIII DoC drafts."""
    return {
        "annex_vii_zh": create_document('zh',product,analysis,context=context,part='vii'),
        "annex_vii_en": create_document('en',product,analysis,context=context,part='vii'),
        "unsigned_doc_zh": create_document('zh',product,analysis,context=context,part='viii'),
        "unsigned_doc_en": create_document('en',product,analysis,context=context,part='viii'),
    }
