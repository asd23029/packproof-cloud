#!/usr/bin/env python3
"""Runs the Blood exchange and the Python one it replaces against two identical stand-ins for Odoo.

Every request, the sheets that come out and the printed results have to agree.
Usage: python3 test/odoo.py [path of the built program]   (needs openpyxl; the Python version comes from git)
"""
import copy, io, os, re, subprocess, sys, tempfile, threading
from socketserver import ThreadingMixIn
from xmlrpc.server import SimpleXMLRPCDispatcher, SimpleXMLRPCRequestHandler, SimpleXMLRPCServer
from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else f'{ROOT}/blood/target/odoo')
OLD = '8b9380a'


class Odoo:
    """The few models and methods that the exchange uses, kept in memory."""
    def __init__(self, digits=4):
        self.db = {m: {} for m in ('ir.model', 'ir.model.fields', 'product.product', 'mrp.bom', 'mrp.bom.line', 'mrp.production', 'stock.move', 'decimal.precision')}
        self.next, self.log = 1, []
        for m in ('product.template', 'mrp.bom'):
            self.add('ir.model', {'model': m})
        self.add('decimal.precision', {'name': 'Stock Weight', 'digits': digits})

    def add(self, model, v):
        i, self.next = self.next, self.next + 1
        self.db[model][i] = {**v, 'id': i}
        return i

    def authenticate(self, db, user, key, agent):
        self.log.append(('authenticate', db, user, key, agent))
        return 7 if key == 'right&<key>' else False

    def name(self, i):
        r = self.db['product.product'][i]
        return [i, f"[{r['default_code']}] {r['name']}"]

    def execute_kw(self, db, uid, key, model, method, args, kw):
        assert (db, uid, key) == ('測試', 7, 'right&<key>')
        self.log.append((model, method, copy.deepcopy(args), dict(sorted(kw.items()))))
        t = self.db[model]
        if method in ('search', 'search_read', 'search_count'):
            plain = lambda x: x[0] if isinstance(x, list) else x
            ok = {'=': lambda a, b: a == b, '!=': lambda a, b: a != b, 'in': lambda a, b: a in b}
            hit = [r for r in t.values() if all(ok[op](plain(r.get(f, False)), v) for f, op, v in args[0])]
            hit.sort(key=lambda r: [r.get(f, 0) for f in (kw.get('order') or ('sequence,id' if model == 'mrp.bom' else 'id')).split(',')])
            hit = hit[:kw.get('limit') or None]
            return len(hit) if method == 'search_count' else [r['id'] for r in hit] if method == 'search' else [{'id': r['id'], **{f: r.get(f, False) for f in kw['fields']}} for r in hit]
        if method == 'write':
            for i in args[0]:
                t[i].update(args[1])
            return True
        if method == 'action_confirm':
            for i in args[0]:
                b = self.db['mrp.bom'][t[i]['bom_id'][0]]
                t[i]['state'] = 'confirmed'
                for l in [l for l in self.db['mrp.bom.line'].values() if l['bom_id'] == b['id']]:
                    self.add('stock.move', {'raw_material_production_id': i, 'product_id': l['product_id'], 'product_uom_qty': l['product_qty'] * t[i]['product_qty'] / b['product_qty']})
            return True
        assert method == 'create', method
        v = dict(args[0])
        if model == 'product.product':
            i = self.add(model, v)
            t[i]['product_tmpl_id'] = [i + 5000, v['name']]
            return i
        if model == 'mrp.bom':
            lines, i = v.pop('bom_line_ids'), self.add(model, {'sequence': 0, **v})
            for a, b, l in lines:
                assert (a, b) == (0, 0)
                self.add('mrp.bom.line', {'bom_id': i, 'sequence': 0, 'product_id': self.name(l['product_id']), 'product_qty': float(l['product_qty'])})
            return i
        if model == 'mrp.production':
            v.update(state='draft', name=f'WH/MO/{self.next:05}', bom_id=[v['bom_id'], self.db['mrp.bom'][v['bom_id']]['code']])
        return self.add(model, v)


class Server(ThreadingMixIn, SimpleXMLRPCServer):
    daemon_threads = True


class Handler(SimpleXMLRPCRequestHandler):
    rpc_paths = ('/xmlrpc/2/common', '/xmlrpc/2/object')


def serve(world):
    s = Server(('127.0.0.1', 0), Handler, logRequests=False, allow_none=True)
    s.register_instance(world)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{s.server_address[1]}'


def words(s):
    """What was printed, without the punctuation that differs between the two."""
    s = s.replace('True', '是').replace('False', '否').replace('新增料號', ' 新增料號')
    return re.sub(r'(\d)\.0\b', r'\1', re.sub(r"[\[\]{}'：:，；、,\s]+", ' ', s.replace("': ", ' '))).strip()


def sheets(path):
    return {w.title: [[None if c == '' else c for c in r] for r in w.iter_rows(values_only=True)] for w in load_workbook(path)}


checked = 0
def same(what, a, b):
    global checked
    checked += 1
    if a != b:
        sys.exit(f'{what} differs\n  python {a!r}\n  blood  {b!r}')


with tempfile.TemporaryDirectory() as d:
    for f in ('exchange.py', 'seed.py'):
        open(f'{d}/{f}', 'w').write(subprocess.check_output(['git', '-C', ROOT, 'show', f'{OLD}:tools/odoo/{f}'], text=True))
    subprocess.run(['node', '--input-type=module', '-e', f'''
      import {{ execFileSync }} from 'node:child_process'; import {{ mkdirSync, writeFileSync }} from 'node:fs';
      mkdirSync('{d}/js/vendor', {{ recursive: true }}); writeFileSync('{d}/package.json', '{{"type":"module"}}');
      for (const f of ['js/data.js', 'js/engine.js', 'js/erp.js', 'js/store.js', 'js/xlsx.js', 'js/cloud.js', 'vendor/fflate.js']) {{
        mkdirSync('{d}/web/' + f.split('/')[0], {{ recursive: true }});
        writeFileSync('{d}/web/' + f, execFileSync('git', ['-C', '{ROOT}', 'show', '{OLD}:web/' + f])); }}
      const {{ scenario }} = await import('{d}/web/js/data.js'); const {{ writeBackCsv }} = await import('{d}/web/js/erp.js');
      const p = scenario(); writeFileSync('{d}/seed.json', JSON.stringify(p)); writeFileSync('{d}/first.csv', writeBackCsv(p));
      // A later release: other quantities and prices, a name that needs quotes, one item without a supplier.
      for (const s of p.schemes) {{ s.status = 'approved'; s.name += ', "改良"'; s.components.forEach((c, i) => {{ c.item += '-N'; c.weight += 0.35; c.cost += 0.1; if (!i) c.supplier = ''; }}); }}
      const one = {{}}; p.schemes = p.schemes.filter(s => !one[s.sku] && (one[s.sku] = 1));
      p.approvals.forEach((a) => a.version += 1);
      let text = writeBackCsv(p); writeFileSync('{d}/second.csv', text);
      const line = text.split(/\\r?\\n/)[1];
      writeFileSync('{d}/clash.csv', text + line.replace(/,(\\d+(\\.\\d+)?),(\\d+(\\.\\d+)?),(\\d+(\\.\\d+)?),v1/, ',$1,$3,99,v1') + '\\r\\n');
    '''], check=True)
    sku = open(f'{d}/second.csv', encoding='utf-8-sig').read().splitlines()[1].split(',')[1]

    def both(title, worlds, old, new, key='right&<key>', fails=False):
        out = []
        for world, cmd in zip(worlds, ([sys.executable, *old], [TOOL, *new])):
            world.log.clear()
            r = subprocess.run(cmd, cwd=d, capture_output=True, text=True, timeout=60, env={**os.environ, 'ODOO_URL': world.url, 'ODOO_DB': '測試', 'ODOO_USER': 'a@example.com', 'ODOO_KEY': key, 'PYTHONUTF8': '1'})
            if (r.returncode != 0) != fails:
                sys.exit(f'{title}: {cmd[0]} ended with {r.returncode}\n{r.stdout}{r.stderr}')
            out.append(words(r.stderr if fails else r.stdout))
        for i, (a, b) in enumerate(zip(worlds[0].log, worlds[1].log)):
            same(f'{title}, request {i + 1}', a, b)
        same(f'{title}, number of requests', len(worlds[0].log), len(worlds[1].log))
        same(f'{title}, the data in Odoo', worlds[0].db, worlds[1].db)
        same(f'{title}, what is printed', *out)
        print(f'{title}: {len(worlds[0].log)} requests, {out[1][:150]}')

    def pair(**k):
        two = (Odoo(**k), Odoo(**k))
        for w in two:
            w.url = serve(w)
        return two

    w = pair()
    x = lambda *a: ((f'{d}/exchange.py', *a), a)
    both('seed', w, (f'{d}/seed.py', 'seed.json'), ('seed',))
    both('pull', w, (f'{d}/exchange.py', 'pull', 'old.xlsx'), ('pull', 'new.xlsx'))
    same('the import file', sheets(f'{d}/old.xlsx'), sheets(f'{d}/new.xlsx'))
    both('push', w, *x('push', 'first.csv'))
    both('push again', w, *x('push', 'first.csv'))
    both('push the next release', w, *x('push', 'second.csv'))
    both('check', w, *x('check', 'second.csv', sku, '2948'))
    both('check again', w, *x('check', 'second.csv', sku, '2948'))
    both('check an older file', w, *x('check', 'first.csv', sku, '100'))
    both('pull the new BOMs', w, (f'{d}/exchange.py', 'pull', 'old.xlsx'), ('pull', 'new.xlsx'))
    same('the second import file', sheets(f'{d}/old.xlsx'), sheets(f'{d}/new.xlsx'))
    both('one item, two prices', w, *x('push', 'clash.csv'), fails=True)
    both('weights with two digits', pair(digits=2), *x('push', 'first.csv'), fails=True)
    both('a wrong key', w, *x('pull', 'no.xlsx'), key='wrong', fails=True)
print(f'{checked} comparisons, the same in both')
