#!/usr/bin/env python3
"""PackFit 與 Odoo 的資料交換。

  pull  讀出 Odoo 的料號、包材與現行 BOM，存成 PackFit 匯入檔（.xlsx）
  push  讀 PackFit 的 ERP 寫回檔（.csv），建立包材料號與新版 BOM，舊版保留
  check 逐項比對 Odoo 的 BOM 與寫回檔，並用一張製令展開用料

連線設定取自環境變數 ODOO_URL、ODOO_DB、ODOO_USER、ODOO_KEY（API key 或密碼）。
"""
import csv, os, sys, xmlrpc.client
from collections import OrderedDict

LAYER = {'sales': '銷售包裝', 'grouped': '集合包裝', 'transport': '運輸包裝'}
# Odoo 沒有的欄位以自訂欄位存放，名稱以 x_ 開頭
FIELDS = OrderedDict(x_kind=('char', '類別'), x_len=('float', '長（公分）'), x_wid=('float', '寬（公分）'), x_hei=('float', '高（公分）'),
                     x_gram=('float', '單重（公克）'), x_material=('char', '材質代碼'), x_layer=('char', '包裝層級'), x_supplier=('char', '包材供應商'),
                     x_annual=('integer', '年出口歐盟量'), x_lot=('integer', '每批出貨量'), x_channel=('char', '通路'),
                     x_upright=('boolean', '須直立'), x_topclear=('boolean', '上方不壓貨'), x_food=('boolean', '食品接觸'))
SKU = ['料號', '品名', '產品長cm', '產品寬cm', '產品高cm', '產品重g', '年出口歐盟量', '通路', '食品接觸', '須直立', '上方不壓貨', '每批出貨量']
BOM = ['方案代碼', '料號', '方案名稱', '彩盒長cm', '彩盒寬cm', '彩盒高cm', '外箱代碼', '每箱件數', '狀態', '包材料號', '包材名稱', '材質代碼', '包裝層級',
       '單件重g', '用量', '單價', '版本', '供應商', '檢測報告', '落摔測試', '生效日']
CARTON = ['外箱代碼', '名稱', '長cm', '寬cm', '高cm', '重量g', '單價', '訂製', '材質代碼']


class Odoo:
    def __init__(self, url, db, user, key):
        self.db, self.key = db, key
        self.uid = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/common').authenticate(db, user, key, {})
        if not self.uid:
            sys.exit('Odoo 登入失敗，請檢查帳號與 API key')
        self.models = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/object', allow_none=True)

    def __call__(self, model, method, *args, **kw):
        return self.models.execute_kw(self.db, self.uid, self.key, model, method, list(args), kw)

    def rows(self, model, domain, fields, **kw):
        return self(model, 'search_read', domain, fields=fields, **kw)


def pull(o, path):
    from openpyxl import Workbook
    keep = ['default_code', 'name', 'standard_price', 'product_tmpl_id', *FIELDS]
    items = {r['id']: r for r in o.rows('product.product', [['x_kind', 'in', ['成品', '包材', '外箱']]], keep, order='id')}
    goods = [r for r in items.values() if r['x_kind'] == '成品']
    sheets = {'料號主檔': [SKU], '包裝BOM': [BOM], '外箱規格': [CARTON]}
    for r in goods:
        sheets['料號主檔'].append([r['default_code'], r['name'], r['x_len'], r['x_wid'], r['x_hei'], r['x_gram'], r['x_annual'], r['x_channel'] or '', r['x_food'], r['x_upright'], r['x_topclear'], r['x_lot'] or ''])
        for b in o.rows('mrp.bom', [['product_tmpl_id', '=', r['product_tmpl_id'][0]]], ['product_qty', 'x_scheme', 'x_name', 'x_box', 'x_effective', 'x_droptest'], order='sequence,id', limit=1):
            lines = [(items[x['product_id'][0]], x['product_qty']) for x in o.rows('mrp.bom.line', [['bom_id', '=', b['id']]], ['product_id', 'product_qty'], order='sequence,id')]
            box = next((i for i, _ in lines if i['x_kind'] == '外箱'), None)
            units = int(b['product_qty']) if box else 0
            size = [float(v) for v in b['x_box'].split('x')]
            for i, qty in lines:
                if i is not box:
                    sheets['包裝BOM'].append([b['x_scheme'], r['default_code'], b['x_name'], *size, box['default_code'] if box else '', units, '已核准', i['default_code'], i['name'], i['x_material'], i['x_layer'],
                                            i['x_gram'], qty / b['product_qty'], i['standard_price'], 'v1', i['x_supplier'] or '', '', b['x_droptest'], b['x_effective'] or ''])
    for r in items.values():
        if r['x_kind'] == '外箱':
            sheets['外箱規格'].append([r['default_code'], r['name'], r['x_len'], r['x_wid'], r['x_hei'], r['x_gram'], r['standard_price'], False, r['x_material']])
    wb = Workbook(); wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return {k: len(v) - 1 for k, v in sheets.items()}


def approved(path):
    """寫回檔的每個核准方案，依方案代碼與核准版次分組。"""
    with open(path, encoding='utf-8-sig', newline='') as f:
        out = OrderedDict()
        for r in csv.DictReader(f):
            out.setdefault((r['方案代碼'], r['核准版次']), []).append(r)
    return out


def product(o, r, cache):
    """依料號找到 Odoo 的產品並更新單重與單價，沒有就新增。"""
    code = r['包材料號']
    if code in cache:
        return cache[code]
    box = r['包裝層級'] == LAYER['transport']
    vals = {'standard_price': float(r['單價']), 'weight': float(r['單件重g']) / 1000, 'x_gram': float(r['單件重g']), 'x_material': r['材質代碼'], 'x_layer': r['包裝層級'], 'x_kind': '外箱' if box else '包材'}
    if box:
        vals.update(x_len=float(r['外箱長cm']), x_wid=float(r['外箱寬cm']), x_hei=float(r['外箱高cm']))
    if r['供應商']:
        vals['x_supplier'] = r['供應商']
    hit = o('product.product', 'search', [['default_code', '=', code]], limit=1)
    if hit:
        o('product.product', 'write', hit, vals)
        cache[code] = (hit[0], False)
    else:
        cache[code] = (o('product.product', 'create', {**vals, 'default_code': code, 'name': r['包材名稱'], 'type': 'consu', 'is_storable': True}), True)
    return cache[code]


def ready(o, plans):
    """寫入前先擋下會讓 ERP 資料失真的狀況。"""
    digits = o.rows('decimal.precision', [['name', '=', 'Stock Weight']], ['digits'])[0]['digits']
    if digits < 4:
        sys.exit(f'Odoo 的重量只到小數 {digits} 位（公斤），公克級的包材會被進位。請把「小數精確度」的 Stock Weight 改為 4 位以上再寫入。')
    spec = {}
    for r in (r for rows in plans.values() for r in rows):
        now = (r['單件重g'], r['單價'], r['材質代碼'])
        if spec.setdefault(r['包材料號'], now) != now:
            sys.exit(f"料號 {r['包材料號']} 有兩種規格，ERP 一個料號只能有一種，請先分成不同料號。")


def push(o, path):
    ready(o, approved(path))
    cache, made = {}, []
    for (scheme, version), rows in approved(path).items():
        head, code = rows[0], f"{rows[0]['方案名稱']} {version}"
        tmpl = o.rows('product.product', [['default_code', '=', head['料號']]], ['product_tmpl_id'], limit=1)
        if not tmpl:
            sys.exit(f"Odoo 沒有料號 {head['料號']}")
        tmpl = tmpl[0]['product_tmpl_id'][0]
        if o('mrp.bom', 'search_count', [['product_tmpl_id', '=', tmpl], ['x_scheme', '=', scheme], ['x_version', '=', version]]):
            continue                                                    # 已寫回的版本不重複建立
        per = max(int(float(head['每箱件數'] or 0)), 1)                  # 以一箱為單位，用量都是整數
        lines = [(0, 0, {'product_id': product(o, r, cache)[0], 'product_qty': round(float(r['用量']) * per, 4)}) for r in rows]
        old = o.rows('mrp.bom', [['product_tmpl_id', '=', tmpl]], ['sequence'])
        for b in old:
            o('mrp.bom', 'write', [b['id']], {'sequence': b['sequence'] + 10})     # 新版排第一，舊版保留備查
        o('mrp.bom', 'create', {'product_tmpl_id': tmpl, 'code': code, 'type': 'normal', 'product_qty': per, 'sequence': 0, 'x_scheme': scheme, 'x_version': version, 'x_name': head['方案名稱'],
                               'x_box': 'x'.join(head[k] for k in ('彩盒長cm', '彩盒寬cm', '彩盒高cm')), 'x_effective': head['生效日'], 'x_droptest': head['落摔測試'] == 'true', 'bom_line_ids': lines})
        made.append(code)
    return made, [k for k, v in cache.items() if v[1]]


def check(o, path, sku, qty):
    """比對用量、重量與成本，再以製令展開 `qty` 台的用料。"""
    scheme, version, rows = next((s, v, r) for (s, v), r in reversed(approved(path).items()) if r[0]['料號'] == sku)
    tmpl = o.rows('product.product', [['default_code', '=', sku]], ['product_tmpl_id'])[0]
    boms = o.rows('mrp.bom', [['product_tmpl_id', '=', tmpl['product_tmpl_id'][0]]], ['code', 'product_qty'], order='sequence,id')
    b = boms[0]
    lines = o.rows('mrp.bom.line', [['bom_id', '=', b['id']]], ['product_id', 'product_qty'])
    info = {r['id']: r for r in o.rows('product.product', [['id', 'in', [x['product_id'][0] for x in lines]]], ['default_code', 'weight', 'standard_price', 'x_layer'])}
    got = {info[x['product_id'][0]]['default_code']: (x['product_qty'] / b['product_qty'], round(info[x['product_id'][0]]['weight'] * 1000, 2), info[x['product_id'][0]]['standard_price']) for x in lines}
    want = {r['包材料號']: (float(r['用量']), float(r['單件重g']), float(r['單價'])) for r in rows}
    origin = f'PackFit {scheme} {version}'                             # 同一版本、同一數量只開一張製令，重跑時沿用
    found = o('mrp.production', 'search', [['origin', '=', origin], ['product_qty', '=', qty], ['bom_id', '=', b['id']], ['state', '!=', 'cancel']], limit=1)
    mo = found[0] if found else o('mrp.production', 'create', {'product_id': tmpl['id'], 'product_qty': qty, 'bom_id': b['id'], 'origin': origin})
    if o.rows('mrp.production', [['id', '=', mo]], ['state'])[0]['state'] == 'draft':
        o('mrp.production', 'action_confirm', [mo])
    need = {x['product_id'][1]: x['product_uom_qty'] for x in o.rows('stock.move', [['raw_material_production_id', '=', mo]], ['product_id', 'product_uom_qty'])}
    m = o.rows('mrp.production', [['id', '=', mo]], ['name', 'bom_id', 'state'])[0]
    return {'BOM 版本（由新到舊）': [x['code'] for x in boms], '逐項一致': got == want, '品項數': len(got),
            '每台銷售包裝（公克）': round(sum(q * w for k, (q, w, _) in got.items() if next(i for i in info.values() if i['default_code'] == k)['x_layer'] == LAYER['sales']), 2),
            '每台包材費（元）': round(sum(q * c for q, _, c in got.values()), 2), '製令': m['name'], '製令採用 BOM': m['bom_id'][1], '製令狀態': m['state'], f'{qty} 台用料': need}


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in ('pull', 'push', 'check'):
        sys.exit(__doc__)
    env = {k: os.environ.get(f'ODOO_{k}') for k in ('URL', 'DB', 'USER', 'KEY')}
    if not all(env.values()):
        sys.exit('請先設定 ODOO_URL、ODOO_DB、ODOO_USER、ODOO_KEY')
    odoo = Odoo(env['URL'], env['DB'], env['USER'], env['KEY'])
    if sys.argv[1] == 'pull':
        print('已讀出', pull(odoo, sys.argv[2]))
    elif sys.argv[1] == 'push':
        made, new = push(odoo, sys.argv[2])
        print('新增 BOM', made or '無', '，新增料號', new or '無')
    else:
        for k, v in check(odoo, sys.argv[2], sys.argv[3], int(sys.argv[4])).items():
            print(f'{k}：{v}')
