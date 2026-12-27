#!/usr/bin/env python3
"""在空白的 Odoo 測試公司建立 A 公司的現況：自訂欄位、成品、包材、外箱與現行 BOM。資料取自 PackFit 的情境（seed.json）。"""
import json, os, sys
from exchange import FIELDS, LAYER, Odoo

o = Odoo(*(os.environ[f'ODOO_{k}'] for k in ('URL', 'DB', 'USER', 'KEY')))
p = json.load(open(sys.argv[1], encoding='utf-8'))
model = lambda name: o('ir.model', 'search', [['model', '=', name]])[0]
def field(m, name, kind, label):
    if not o('ir.model.fields', 'search_count', [['model', '=', m], ['name', '=', name]]):
        o('ir.model.fields', 'create', {'model_id': model(m), 'name': name, 'ttype': kind, 'field_description': label, 'state': 'manual'})
for name, (kind, label) in FIELDS.items():
    field('product.template', name, kind, label)
for name, kind, label in (('x_scheme', 'char', '方案代碼'), ('x_version', 'char', '核准版次'), ('x_name', 'char', '方案名稱'), ('x_box', 'char', '彩盒尺寸'), ('x_effective', 'char', '生效日'), ('x_droptest', 'boolean', '通過落摔測試')):
    field('mrp.bom', name, kind, label)
ids = {}
def add(code, **v):
    if code not in ids:
        ids[code] = o('product.product', 'create', {'default_code': code, 'type': 'consu', 'is_storable': True, **v})
    return ids[code]
for s in p['skus']:
    add(s['sku'], name=s['name'], weight=s['weight'] / 1000, x_kind='成品', x_len=s['size']['l'], x_wid=s['size']['w'], x_hei=s['size']['h'], x_gram=s['weight'], x_annual=s['annual'], x_lot=s['lot'],
        x_channel=s['channel'], x_upright=s['upright'], x_topclear=s['topClear'], x_food=s['food'])
for c in p['cartons']:
    if c['code'] in ('CT-STD',):
        add(c['code'], name=c['name'], weight=c['weight'] / 1000, standard_price=c['cost'], x_kind='外箱', x_len=c['size']['l'], x_wid=c['size']['w'], x_hei=c['size']['h'], x_gram=c['weight'], x_material=c['material'], x_layer=LAYER['transport'])
for s in p['schemes']:
    if s['status'] != 'approved':
        continue
    per = s['units'] or 1
    lines = [(0, 0, {'product_id': add(c['item'], name=c['name'], weight=c['weight'] / 1000, standard_price=c['cost'], x_kind='包材', x_gram=c['weight'], x_material=c['material'], x_layer=LAYER[c['layer']], x_supplier=c['supplier']), 'product_qty': c['qty'] * per}) for c in s['components']]
    if s['units']:
        lines.append((0, 0, {'product_id': ids[s['carton']], 'product_qty': 1}))
    tmpl = o.rows('product.product', [['id', '=', ids[s['sku']]]], ['product_tmpl_id'])[0]['product_tmpl_id'][0]
    o('mrp.bom', 'create', {'product_tmpl_id': tmpl, 'code': f"{s['name']} V1", 'x_scheme': s['id'], 'x_version': 'V1', 'type': 'normal', 'product_qty': per, 'x_name': s['name'], 'x_box': 'x'.join(str(s['box'][k]) for k in 'lwh'), 'x_effective': '2026-01-05', 'x_droptest': True, 'bom_line_ids': lines})
print('已建立料號', len(ids), '，BOM', o('mrp.bom', 'search_count', []))
