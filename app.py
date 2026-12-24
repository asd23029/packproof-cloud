"""PackFit：嵌入 ERP 之出口包裝減量與 PPWR 合規預評決策系統。"""
from __future__ import annotations

from copy import deepcopy
import os
import time

import pandas as pd
import streamlit as st

from packfit import demo, impact
from packfit.cloud import (CloudError, CloudProjectStore, project_from_json, project_json,
                           refresh_login, sign_in, sign_up)
from packfit.domain import LAYER_FROM_LABEL, LAYER_LABELS, Carton, Component, Dims, Project, Scheme
from packfit.erp_io import (STATUS_LABELS, ImportError_, customer_sheet, erp_writeback,
                            export_workbook, import_workbook, template_workbook)
from packfit.evaluate import Evaluation, baseline, evaluate, loading, savings
from packfit.packing import (OrderLine, choose_carton, design_custom_carton, empty_space_ratio,
                             pack_mixed, pallet_layer)
from packfit.regulation import (MAX_EMPTY_SPACE_RATIO, MILESTONES, RECYCLABLE_SCREEN, REGULATION,
                                TARGET_EMPTY_SPACE_RATIO)
from packfit.viz import packing_figure

st.set_page_config(page_title='PackFit｜出口包裝減量與 PPWR 合規預評', page_icon='📦',
                   layout='wide', initial_sidebar_state='expanded')
st.markdown("""<style>
html,body,[data-testid="stAppViewContainer"]{font-family:-apple-system,BlinkMacSystemFont,"Noto Sans CJK TC","Microsoft JhengHei",sans-serif;background:#fff;color:#1d1d1f}
.block-container{max-width:1280px;padding-top:2rem;padding-bottom:4rem}
[data-testid="stSidebar"]{background:#101828}
[data-testid="stSidebar"] *{color:#E4E7EC}
[data-testid="stSidebar"] [data-baseweb="select"] *{color:#101828}
[data-testid="stSidebar"] button{background:#1D2939!important;border:1px solid #344054!important}
[data-testid="stSidebar"] button:hover{border-color:#84CAFF!important}
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"]{background:#1D2939;border:1px dashed #475467}
[data-testid="stMetric"]{border:1px solid #EAECF0;border-radius:12px;padding:12px;background:#FCFCFD}
[data-testid="stVerticalBlockBorderWrapper"]{border-radius:12px!important}
.pf-ok{color:#067647}.pf-warn{color:#B54708}.pf-fail{color:#B42318}.pf-na{color:#667085}
.pf-tag{display:inline-block;padding:1px 10px;border-radius:6px;font-weight:700}
.pf-pass{background:#D1FADF;color:#067647}.pf-todo{background:#FEF0C7;color:#B54708}
.pf-kv{display:flex;justify-content:space-between;gap:8px;border-bottom:1px dashed #EAECF0;padding:3px 0;font-size:.88rem}
.pf-kv b{text-align:right;white-space:nowrap}.pf-kv.pf-sum{border-bottom:0;font-size:1rem}
</style>""", unsafe_allow_html=True)

ICON = {'ok': '✔', 'warn': '⚠', 'fail': '✖', 'na': '—'}


# ------------------------------------------------------------------ settings & auth
def setting(name: str) -> str:
    val = os.environ.get(name, '')
    if val:
        return val
    try:
        return str(st.secrets.get(name, '') or '')
    except Exception:
        return ''


URL, KEY = setting('SUPABASE_URL'), setting('SUPABASE_ANON_KEY')
CLOUD_READY = bool(URL and KEY)


def auth_screen() -> None:
    st.caption('PackFit｜嵌入 ERP 之出口包裝減量與 PPWR 合規預評決策系統')
    st.title('在新品建檔時比較包裝方案')
    st.write('依包裝 BOM 彙總材質與重量，試排外箱並檢核 PPWR 要求，再比較各方案的包材費與海運費。')
    options = ['立即體驗（情境個案）'] + (['登入帳號', '建立帳號'] if CLOUD_READY else [])
    mode = st.radio('使用方式', options, horizontal=True)
    if mode.startswith('立即體驗'):
        st.caption('不需註冊，直接載入 A 公司的情境資料。試算結果只保留在本次操作，離開前可下載 Excel 檔。')
        if st.button('開始使用', type='primary', width='stretch'):
            st.session_state['guest'] = True
            st.rerun()
    elif mode == '登入帳號':
        with st.form('login'):
            email = st.text_input('電子郵件')
            pw = st.text_input('密碼', type='password')
            ok = st.form_submit_button('登入', type='primary', width='stretch')
        if ok:
            try:
                data = sign_in(URL, KEY, email.strip(), pw)
                st.session_state['login'] = data
                st.session_state['login_exp'] = time.time() + int(data.get('expires_in', 3600))
                st.rerun()
            except CloudError as exc:
                st.error(str(exc))
    else:
        with st.form('signup'):
            email = st.text_input('電子郵件', key='su_email')
            pw = st.text_input('設定密碼（至少 8 碼）', type='password', key='su_pw')
            ok = st.form_submit_button('建立帳號', type='primary', width='stretch')
        if ok:
            if len(pw) < 8:
                st.warning('密碼至少需要 8 碼。')
            else:
                try:
                    sign_up(URL, KEY, email.strip(), pw)
                    st.success('註冊資料已送出，請至信箱完成驗證後登入。')
                except CloudError as exc:
                    st.error(str(exc))


def current_login() -> dict | None:
    data = st.session_state.get('login')
    if not data:
        return None
    if time.time() + 60 >= st.session_state.get('login_exp', 0):
        try:
            data = refresh_login(URL, KEY, data['refresh_token'])
            st.session_state['login'] = data
            st.session_state['login_exp'] = time.time() + int(data.get('expires_in', 3600))
        except (CloudError, KeyError):
            st.session_state.pop('login', None)
            return None
    return data


login = current_login() if CLOUD_READY else None
if not login and not st.session_state.get('guest'):
    auth_screen()
    st.stop()

USER = login['user'].get('email', '使用者') if login else '訪客'
store = (CloudProjectStore(URL, KEY, login['access_token'], login['user']['id']) if login else None)

if 'project' not in st.session_state:
    loaded = None
    if store:
        try:
            loaded = store.load()
        except CloudError as exc:
            st.warning(str(exc))
    st.session_state['project'] = loaded or demo.project()
P: Project = st.session_state['project']


def commit(message: str = '') -> None:
    """Persist the project (cloud for signed-in users) and show a toast."""
    if store:
        try:
            store.save(P)
        except CloudError as exc:
            st.error(f'{exc} 變更仍保留在目前工作階段。')
            return
    if message:
        st.toast(message)


# ------------------------------------------------------------------ helpers
def screen_badge(result: str) -> str:
    return f'<span class="pf-tag pf-{"pass" if result == "通過" else "todo"}">{result}</span>'


def kv(label: str, value: str, cls: str = '') -> str:
    return f'<div class="pf-kv {cls}"><span>{label}</span><b>{value}</b></div>'


def fmt_esr(ev: Evaluation) -> str:
    return '—' if ev.esr is None else f'{ev.esr:.1%}'


def scheme_card(ev: Evaluation, best: bool) -> None:
    sc = ev.scheme
    with st.container(border=True):
        st.markdown(f"**{sc.name}** {'✓ 建議' if best else ''}  \n"
                    f"<span style='color:#667085;font-size:.85rem'>{STATUS_LABELS.get(sc.status, sc.status)}"
                    f" · {sc.scheme_id}</span>", unsafe_allow_html=True)
        shipped = ev.units_per_carton > 0
        st.markdown(
            kv('銷售包裝總重', f'{ev.sales_weight_g:,.0f} g') +
            kv('可回收占比', f'{ev.recyclable_share:.1%}') +
            kv('材質篩選', screen_badge(ev.screen)) +
            kv('彩盒', f'{sc.sales_box.label()}') +
            kv('外箱', ev.carton_label) +
            kv('空隙率', fmt_esr(ev)) +
            kv('每櫃裝載', f'{ev.units_per_container:,} 台' if shipped else '—') +
            kv('每台包材費', f'{ev.packaging_cost:.1f} 元') +
            kv('每台海運費', f'{ev.freight_cost:.1f} 元' if shipped else '依混裝訂單') +
            kv('每台合計', f'{ev.subtotal:.1f} 元' if shipped else '—', 'pf-sum'),
            unsafe_allow_html=True)


def checks_block(ev: Evaluation) -> None:
    for c in ev.checks:
        art = f'（{c.article}）' if c.article else ''
        st.markdown(f"<div class='pf-{c.status}'>{ICON[c.status]} <b>{c.title}</b>　{c.detail}{art}</div>",
                    unsafe_allow_html=True)


def best_scheme(evs: list[Evaluation]) -> Evaluation | None:
    ok = [e for e in evs if e.fail_count == 0 and e.screen == '通過' and e.units_per_carton]
    return min(ok, key=lambda e: e.subtotal) if ok else None


def sku_names() -> dict[str, str]:
    return {s.sku: s.name for s in P.skus}


def all_item_codes() -> list[str]:
    return sorted({c.item_code for s in P.schemes for c in s.components})


# ------------------------------------------------------------------ sidebar
PAGES = ['合規儀表板', '新品包裝方案', '包裝 BOM', '混裝訂單裝箱', '變更影響', 'ERP 匯入匯出', '參數與費率']
with st.sidebar:
    st.markdown('### PackFit')
    st.caption(f'{P.company}｜{USER}')
    page = st.radio('功能', PAGES, label_visibility='collapsed')
    st.divider()
    st.caption(f'法規參數：{P.regulation_version}')
    st.download_button('下載專案檔（JSON）', project_json(P), 'packfit_project.json',
                       'application/json', width='stretch')
    up = st.file_uploader('載入專案檔', type=['json'], label_visibility='collapsed')
    if up is not None and st.button('套用專案檔', width='stretch'):
        try:
            st.session_state['project'] = project_from_json(up.getvalue())
            commit('已載入專案檔')
            st.rerun()
        except CloudError as exc:
            st.error(str(exc))
    if st.button('重設為情境個案資料', width='stretch'):
        st.session_state['project'] = demo.project()
        st.rerun()
    if st.button('登出' if login else '離開體驗', width='stretch'):
        for k in ('login', 'login_exp', 'guest', 'project'):
            st.session_state.pop(k, None)
        st.rerun()


# ================================================================== pages
def page_dashboard() -> None:
    st.title('合規儀表板')
    evs = [evaluate(P, s) for s in P.schemes]
    by_sku = {}
    for e in evs:
        cur = by_sku.get(e.scheme.sku)
        rank = {'approved': 0, 'needs_review': 1, 'draft': 2}
        if cur is None or rank.get(e.scheme.status, 3) < rank.get(cur.scheme.status, 3):
            by_sku[e.scheme.sku] = e
    active = list(by_sku.values())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('輸歐品項', len(P.skus))
    complete = sum(1 for s in P.skus if any(x.scheme.sku == s.sku and x.scheme.components for x in evs))
    c2.metric('包裝資料完整', f'{complete}/{len(P.skus)}')
    low = sum(1 for e in active if e.screen != '通過')
    c3.metric(f'可回收占比低於 {RECYCLABLE_SCREEN:.0%}', low)
    over = sum(1 for e in active if e.esr is not None and e.esr > MAX_EMPTY_SPACE_RATIO)
    c4.metric(f'空隙率超過 {MAX_EMPTY_SPACE_RATIO:.0%}', over)
    st.caption('後兩項只計使用中的方案。')
    rows = []
    for e in evs:
        sku = P.sku(e.scheme.sku)
        rows.append({'料號': sku.sku, '品名': sku.name, '方案': e.scheme.name,
                     '狀態': STATUS_LABELS.get(e.scheme.status, e.scheme.status),
                     '可回收占比': f'{e.recyclable_share:.1%}', '材質篩選': e.screen,
                     '外箱空隙率': fmt_esr(e),
                     '每台合計（元）': f'{e.subtotal:.1f}' if e.units_per_carton else '依混裝訂單',
                     '不符合項目': e.fail_count})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.subheader('PPWR 主要時程')
    st.dataframe(pd.DataFrame(MILESTONES, columns=['法定基準日', '適用事項', '條文']),
                 hide_index=True, width='stretch')
    st.caption(f'依據：{REGULATION}。標示、可回收設計、再生料與空隙率的日期，會依配套法規生效時間順延。')


def page_schemes() -> None:
    st.title('新品包裝方案')
    sku_code = st.selectbox('料號', [s.sku for s in P.skus],
                            format_func=lambda c: f'{c}｜{P.sku(c).name}')
    sku = P.sku(sku_code)
    schemes = P.schemes_for(sku_code)
    if not schemes:
        st.info('此料號尚無包裝方案，請到「包裝 BOM」建立。')
        return
    evs = [evaluate(P, s) for s in schemes]
    best = best_scheme(evs)
    st.caption(f'產品 {sku.product.label()} 公分、{sku.product_weight_g:g} 公克，每年輸歐 {sku.eu_annual_units:,} 台。'
               f'每 40 呎櫃海運費 {P.freight.container_cost:,.0f} 元，可用體積 {P.freight.usable_m3:g} 立方公尺。')
    n = 4 if len(evs) in (4, 7, 8) else 3
    for start in range(0, len(evs), n):
        cols = st.columns(n)
        for col, ev in zip(cols, evs[start:start + n]):
            with col:
                scheme_card(ev, best is not None and ev.scheme.scheme_id == best.scheme.scheme_id)
    base = evaluate(P, baseline(P, sku_code))
    if best and base.units_per_carton and base.scheme.scheme_id != best.scheme.scheme_id:
        gap = base.subtotal - best.subtotal
        if gap > 0:
            st.success(f'{best.scheme.name}與{base.scheme.name}相比，每台省 {gap:.2f} 元（{gap / base.subtotal:.1%}），'
                       f'全年 {sku.eu_annual_units:,} 台約省 {gap * sku.eu_annual_units:,.0f} 元。')
    st.divider()
    sid = st.radio('檢視方案', [e.scheme.scheme_id for e in evs], horizontal=True,
                   format_func=lambda x: P.scheme(x).name)
    ev = next(e for e in evs if e.scheme.scheme_id == sid)
    sc = ev.scheme
    left, right = st.columns([1.35, 1])
    with left:
        st.markdown(f'**3D 裝箱｜外箱 {ev.carton_label} 公分**')
        if sc.carton_code and ev.placements:
            st.plotly_chart(packing_figure(P.carton(sc.carton_code).inner, ev.placements, sku_names()),
                            width='stretch', config={'displaylogo': False})
            st.caption(f'每箱 {ev.units_per_carton} 台，彩盒 {sc.sales_box.label()} 公分。空隙率 {fmt_esr(ev)}，'
                       f'每 40 呎櫃可裝 {ev.units_per_container:,} 台。箱內長、寬、高各留 2 公分。')
        else:
            st.info('彩盒放不進指定的外箱，請改選外箱或重新設計。' if sc.carton_code else
                    '這個品項與其他商品混裝出貨，請到「混裝訂單裝箱」依訂單選箱。')
    with right:
        st.markdown(f'**PPWR 預評｜{sc.name}**')
        checks_block(ev)
        st.markdown('**動作**')
        units = st.number_input('訂製外箱每箱件數', 1, 200, ev.units_per_carton or 4, key=f'u_{sid}')
        if st.button('依彩盒尺寸設計外箱', key=f'design_{sid}', width='stretch'):
            dims, grid = design_custom_carton(sc.sales_box, int(units))
            code = f'CT-X-{sc.scheme_id}'
            P.cartons = [c for c in P.cartons if c.code != code]
            P.cartons.append(Carton(code, f'訂製外箱 {sc.scheme_id}', dims,
                                    round(dims.volume_l * 10.2), round(dims.volume_l * 0.41, 1), True))
            sc.carton_code, sc.units_per_carton = code, int(units)
            P.log(USER, 'design_carton', scheme=sc.scheme_id, carton=dims.label(), grid=list(grid))
            commit(f'已建立訂製外箱 {dims.label()} 公分（排列 {grid[0]}×{grid[1]}×{grid[2]}）')
            st.rerun()
        drop = st.checkbox('已完成落摔測試', value=sc.drop_test_passed, key=f'drop_{sid}')
        if drop != sc.drop_test_passed:
            sc.drop_test_passed = drop
            P.log(USER, 'drop_test', scheme=sc.scheme_id, passed=drop)
            commit()
            st.rerun()
        can_approve = sc.drop_test_passed and ev.fail_count == 0
        if st.button('核准此方案並寫回 ERP 包裝 BOM', type='primary', disabled=not can_approve,
                     key=f'approve_{sid}', width='stretch'):
            for other in P.schemes_for(sku_code):
                if other.status == 'approved' and other.scheme_id != sid:
                    other.status = 'draft'
            sc.status, sc.approved_by = 'approved', USER
            sc.approved_at = time.strftime('%Y-%m-%d %H:%M')
            P.log(USER, 'approve', scheme=sid)
            commit('已核准；可於「ERP 匯入匯出」下載寫回檔')
            st.rerun()
        if not can_approve:
            st.caption('通過落摔測試且沒有不符合項目，才能核准。')
        if st.button('複製為新草稿方案', key=f'dup_{sid}', width='stretch'):
            new = deepcopy(sc)
            n = len(P.schemes_for(sku_code))
            new.scheme_id, new.name = f'{sku_code}-S{n}', f'{sc.name}（複製）'
            new.status, new.approved_by, new.approved_at, new.drop_test_passed = 'draft', '', '', False
            P.schemes.append(new)
            P.log(USER, 'duplicate', source=sid, scheme=new.scheme_id)
            commit(f'已建立 {new.scheme_id}，請到「包裝 BOM」編輯')
            st.rerun()

    if not base.units_per_carton:
        return
    st.divider()
    a, b = st.columns([1, 1.9])
    with a:
        st.markdown(f'**節省來源｜{sc.name}**')
        if sid == base.scheme.scheme_id:
            st.caption('這是使用中的方案。在上方切換到其他方案，可查看差額來自外箱、彩盒或包材。')
        elif not ev.units_per_carton:
            st.caption('指定可用的外箱後才能計算。')
        else:
            parts = savings(P, sc)
            parts.append(('合計', sum(v for _, v in parts)))
            st.dataframe(pd.DataFrame([{'來源': k, '每台（元）': f'{v:,.2f}',
                                        '全年（元）': f'{v * sku.eu_annual_units:,.0f}'} for k, v in parts]),
                         hide_index=True, width='stretch')
            st.caption(f'與{base.scheme.name}相比，負值代表費用增加。')
    with b:
        st.markdown('**裝載方式檢驗**')
        rows = [(e.scheme.name, loading(P, e)) for e in evs]
        st.dataframe(pd.DataFrame([{
            '方案': name, '體積（台）': f'{x.units_volume:,}', '每台（元）': f'{x.total_volume:.1f}',
            '堆疊（台）': f'{x.units_stacked:,}', '堆疊每台（元）': f'{x.total_stacked:.1f}',
            '棧板（台）': str(x.pallet_units)} for name, x in rows if x]), hide_index=True, width='stretch')
        st.caption('前兩欄以可用體積估算每 40 呎櫃的裝載台數與每台合計，堆疊則依貨櫃內徑 12.03×2.35×2.39 公尺'
                   '整齊排列，外箱維持直立。棧板為 120×80 公分每層可放的台數。')


def page_bom() -> None:
    st.title('包裝 BOM')
    st.caption('依銷售、集合與運輸用途登錄包材的材質、重量、用量、版本與檢測報告。')
    ids = [s.scheme_id for s in P.schemes]
    sid = st.selectbox('方案', ids, format_func=lambda x: f'{x}｜{P.scheme(x).name}')
    sc = P.scheme(sid)
    c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1.6, 1])
    l = c1.number_input('彩盒長 cm', 1.0, 300.0, float(sc.sales_box.l), 0.5)
    w = c2.number_input('彩盒寬 cm', 1.0, 300.0, float(sc.sales_box.w), 0.5)
    h = c3.number_input('彩盒高 cm', 1.0, 300.0, float(sc.sales_box.h), 0.5)
    codes = [''] + [c.code for c in P.cartons]
    carton = c4.selectbox('外箱', codes, index=codes.index(sc.carton_code) if sc.carton_code in codes else 0,
                          format_func=lambda c: '未指定' if not c else f'{c}｜{P.carton(c).inner.label()}')
    units = c5.number_input('每箱件數（0＝自動）', 0, 500, int(sc.units_per_carton))
    mats = [m.code for m in P.materials]
    df = pd.DataFrame([{'包材料號': c.item_code, '名稱': c.name, '材質': c.material,
                        '包裝層級': LAYER_LABELS[c.layer], '單件重 g': c.weight_g, '用量': c.qty,
                        '單價': c.unit_cost, '版本': c.version, '供應商': c.supplier,
                        '檢測報告': c.test_report} for c in sc.components])
    edited = st.data_editor(
        df, num_rows='dynamic', hide_index=True, width='stretch', key=f'bom_{sid}',
        column_config={
            '材質': st.column_config.SelectboxColumn(options=mats, required=True),
            '包裝層級': st.column_config.SelectboxColumn(options=list(LAYER_FROM_LABEL), required=True),
            '單件重 g': st.column_config.NumberColumn(min_value=0.0, format='%.1f'),
            '用量': st.column_config.NumberColumn(min_value=0.0),
            '單價': st.column_config.NumberColumn(min_value=0.0, format='%.2f'),
        })
    if st.button('儲存包裝 BOM', type='primary'):
        comps, errors = [], []
        for i, r in edited.iterrows():
            if not str(r['包材料號'] or '').strip():
                continue
            if r['材質'] not in mats or r['包裝層級'] not in LAYER_FROM_LABEL:
                errors.append(f'第 {i + 1} 列材質或層級不正確')
                continue
            comps.append(Component(str(r['包材料號']).strip(), str(r['名稱'] or ''), r['材質'],
                                   LAYER_FROM_LABEL[r['包裝層級']], float(r['單件重 g'] or 0),
                                   float(r['用量'] or 1), float(r['單價'] or 0), str(r['版本'] or 'v1'),
                                   str(r['供應商'] or ''), str(r['檢測報告'] or '')))
        if errors:
            st.error('；'.join(errors))
        else:
            sc.components, sc.sales_box = comps, Dims(l, w, h)
            sc.carton_code, sc.units_per_carton = carton, int(units)
            if sc.status == 'approved':
                sc.status = 'needs_review'
            P.log(USER, 'edit_bom', scheme=sid, lines=len(comps))
            commit('包裝 BOM 已儲存')
            st.rerun()
    ev = evaluate(P, sc)
    st.subheader('彙總結果')
    rows = [{'層級': LAYER_LABELS[k], '重量 g（每台）': round(v.weight_g, 1),
             '可回收重量 g': round(v.recyclable_g, 1),
             '可回收占比': f'{v.share:.1%}' if v.weight_g else '—'} for k, v in ev.layers.items()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.markdown(f'材質篩選（內部門檻 {RECYCLABLE_SCREEN:.0%}）：{screen_badge(ev.screen)}　'
                f'每台包材費 **{ev.packaging_cost:.1f} 元**、海運費 **{ev.freight_cost:.1f} 元**，'
                f'EPR 費用另計 {ev.epr_cost:.2f} 元（費率可在「參數與費率」調整）',
                unsafe_allow_html=True)


@st.cache_data(show_spinner='試排中…', max_entries=256)
def _packed(lines: tuple, carton: tuple):
    return pack_mixed([OrderLine(a, Dims(*d), q, up, top) for a, d, q, up, top in lines], Dims(*carton))


def cached_pack(lines: list[OrderLine], carton: Dims):
    key = tuple((ln.label, ln.box.as_tuple(), ln.qty, ln.upright, ln.top_clear) for ln in lines)
    return _packed(key, carton.as_tuple())


def order_lines(order: list[tuple[str, int]]) -> list[OrderLine]:
    out = []
    for code, qty in order:
        sku = P.sku(code)
        out.append(OrderLine(code, baseline(P, code).sales_box, int(qty), sku.upright, sku.top_clear))
    return out


def carton_freight(c: Carton) -> float:
    return P.freight.container_cost * c.inner.volume_l / (P.freight.usable_m3 * 1000)


def page_mixed() -> None:
    st.title('混裝訂單裝箱')
    st.caption('系統先放體積大的商品，再把小件排進旁邊的空位，找出放得下且運費最低的外箱。'
               '風扇須直立且上方不壓貨，每件商品的底部都要有完整支撐。')
    known = {s.sku for s in P.skus if P.schemes_for(s.sku)}
    presets = {k: v for k, v in demo.ORDERS.items() if all(code in known for code, _ in v)}
    std = [c for c in P.cartons if not c.custom]
    if not std or not known:
        st.info('請先建立料號、包裝方案與外箱規格。')
        return
    choice = st.radio('訂單', [*presets, '自訂訂單'], horizontal=True)
    start = presets.get(choice) or [(sorted(known)[0], 1)]
    left, right = st.columns([1, 1.35])
    with left:
        order = st.data_editor(
            pd.DataFrame([{'料號': c, '數量': q} for c, q in start]), num_rows='dynamic', hide_index=True,
            key=f'order_{choice}', width='stretch',
            column_config={'料號': st.column_config.SelectboxColumn(options=sorted(known)),
                           '數量': st.column_config.NumberColumn(min_value=1, max_value=200, step=1)})
        codes = [c.code for c in std]
        fixed = P.carton(st.selectbox(
            '目前使用的外箱', codes, index=codes.index(demo.FIXED_CARTON) if demo.FIXED_CARTON in codes else 0,
            format_func=lambda c: f'{P.carton(c).name}｜{P.carton(c).inner.label()}'))
    lines = order_lines([(r['料號'], r['數量']) for _, r in order.iterrows()
                         if r['料號'] in known and pd.notna(r['數量']) and int(r['數量']) > 0])
    if not lines:
        st.info('請輸入至少一個品項。')
        return
    content = sum(ln.box.volume_l * ln.qty for ln in lines)
    fixed_ok = cached_pack(lines, fixed.inner) is not None
    found = choose_carton(lines, std, cached_pack)
    fixed_esr = empty_space_ratio(fixed.inner.volume_l, content) if fixed_ok else None
    with right:
        c1, c2 = st.columns(2)
        c1.metric(f'目前外箱 {fixed.inner.label()}', f'{fixed_esr:.1%}' if fixed_ok else '裝不下',
                  help='空隙率')
        if not found:
            c2.metric('建議外箱', '沒有合適的外箱')
            st.warning('外箱規格庫沒有裝得下這筆訂單的外箱，請拆單或新增規格。')
            return
        carton, esr = found.carton, found.esr
        c2.metric(f'建議外箱 {carton.inner.label()}', f'{esr:.1%}', help='空隙率',
                  delta=f'{round(esr * 100, 1) - round(fixed_esr * 100, 1):.1f} 個百分點' if fixed_ok else None, delta_color='inverse')
        c3, c4 = st.columns(2)
        c3.metric('每箱海運費', f'{carton_freight(carton):,.0f} 元',
                  delta=f'{round(carton_freight(carton)) - round(carton_freight(fixed)):,} 元' if fixed_ok else None,
                  delta_color='inverse')
        c4.metric('棧板每層箱數', f'{pallet_layer(carton.inner)} 箱',
                  delta=f'{pallet_layer(carton.inner) - pallet_layer(fixed.inner):+d} 箱' if fixed_ok else None)
        if fixed_ok:
            st.caption(f'PPWR 自 2030 年起的空隙率上限為 {MAX_EMPTY_SPACE_RATIO:.0%}。'
                       f'目前外箱{"超過" if fixed_esr > MAX_EMPTY_SPACE_RATIO else "符合"}上限，'
                       f'建議外箱{"超過" if esr > MAX_EMPTY_SPACE_RATIO else "符合"}上限。')
    st.plotly_chart(packing_figure(carton.inner, found.placements, sku_names()), width='stretch',
                    config={'displaylogo': False})

    if not presets:
        return
    st.subheader('三筆情境訂單')
    rows, before, after, money = [], [], [], []
    for name, items in presets.items():
        ls = order_lines(items)
        vol = sum(ln.box.volume_l * ln.qty for ln in ls)
        got = choose_carton(ls, std, cached_pack)
        if not got or cached_pack(ls, fixed.inner) is None:
            continue
        before.append(empty_space_ratio(fixed.inner.volume_l, vol))
        after.append(got.esr)
        money.append(carton_freight(got.carton))
        rows.append({'訂單': name, '內容': '、'.join(f'{P.sku(c).name} {q}' for c, q in items),
                     '目前外箱空隙率': f'{before[-1]:.1%}', '建議外箱': got.carton.inner.label(),
                     '建議外箱空隙率': f'{after[-1]:.1%}',
                     '每箱海運費（元）': f'{carton_freight(fixed):,.0f} → {money[-1]:,.0f}'})
    if rows:
        k = len(rows)
        rows.append({'訂單': '平均', '內容': '', '目前外箱空隙率': f'{sum(before) / k:.1%}', '建議外箱': '',
                     '建議外箱空隙率': f'{sum(after) / k:.1%}',
                     '每箱海運費（元）': f'{carton_freight(fixed):,.0f} → {sum(money) / k:,.0f}'})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
        st.caption(f'混裝訂單的目標空隙率為 {TARGET_EMPTY_SPACE_RATIO:.0%} 以下。')


def page_impact() -> None:
    st.title('變更影響')
    st.caption('包材換料、改重量或更換供應商時，從包材料號反查受影響的品項，並重算重量、可回收占比與成本。'
               '套用後，已核准的方案會改為「待重新確認」。')
    codes = all_item_codes()
    names = {c.item_code: c.name for s in P.schemes for c in s.components}
    code = st.selectbox('包材料號', codes, index=codes.index('PK-IN-DF12') if 'PK-IN-DF12' in codes else 0,
                        format_func=lambda c: f'{c}｜{names[c]}')
    sample = next(c for s in P.schemes for c in s.components if c.item_code == code)
    c1, c2, c3, c4 = st.columns(4)
    mats = [m.code for m in P.materials]
    supplier = c1.text_input('供應商', sample.supplier, key=f'imp_s_{code}_{sample.version}')
    mat = c2.selectbox('材質', mats, index=mats.index(sample.material), key=f'imp_m_{code}_{sample.version}',
                       format_func=lambda m: P.material(m).name)
    weight = c3.number_input('單件重（公克）', 0.0, 10000.0, float(sample.weight_g), 1.0,
                             key=f'imp_w_{code}_{sample.version}')
    cost = c4.number_input('單價（元）', 0.0, 10000.0, float(sample.unit_cost), 0.1,
                           key=f'imp_c_{code}_{sample.version}')
    changes = {k: v for k, v in (('material', mat), ('weight_g', weight), ('supplier', supplier),
                                 ('unit_cost', cost))
               if v != getattr(sample, k)}
    if not changes:
        st.info(f'有 {len(impact.usages(P, code))} 個方案使用這項包材。修改上方欄位，下方會列出受影響的品項。')
        return
    hits = impact.preview(P, code, **changes)
    st.dataframe(pd.DataFrame([{
        '料號': h.sku, '方案': h.scheme_name, '目前狀態': STATUS_LABELS.get(h.status, h.status),
        '銷售包裝重（公克）': f'{h.weight_before:g} → {h.weight_after:g}',
        '可回收占比': f'{h.share_before:.1%} → {h.share_after:.1%}',
        '材質篩選': f'{h.screen_before} → {h.screen_after}',
        '每台成本（元）': f'{h.cost_before:.1f} → {h.cost_after:.1f}'} for h in hits]),
        hide_index=True, width='stretch')
    if st.button('套用變更', type='primary'):
        touched = impact.apply_change(P, code, user=USER, **changes)
        commit(f'已更新 {len(touched)} 個方案，包材版本改為新版')
        st.rerun()


def page_erp() -> None:
    st.title('ERP 匯入匯出')
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown('**從 ERP 匯入**')
            st.caption('先下載範本，填入料號主檔、包裝 BOM、外箱規格及材質，再上傳。')
            st.download_button('下載匯入範本（.xlsx）', template_workbook(), 'packfit_import_template.xlsx',
                               width='stretch')
            up = st.file_uploader('上傳 Excel', type=['xlsx'])
            if up is not None and st.button('匯入並取代目前資料', type='primary', width='stretch'):
                try:
                    new = import_workbook(up.getvalue(), P.company)
                    new.audit = P.audit
                    new.log(USER, 'import_excel', skus=len(new.skus), schemes=len(new.schemes))
                    st.session_state['project'] = new
                    commit(f'已匯入 {len(new.skus)} 個料號、{len(new.schemes)} 個方案')
                    st.rerun()
                except ImportError_ as exc:
                    st.error(str(exc))
    with c2:
        with st.container(border=True):
            st.markdown('**匯出**')
            st.download_button('ERP 寫回用 CSV（已核准的包裝 BOM）', erp_writeback(P), 'packfit_erp_writeback.csv',
                               'text/csv', width='stretch')
            st.download_button('全部試算資料（.xlsx）', export_workbook(P), 'packfit_export.xlsx', width='stretch')
            sid = st.selectbox('客戶包材資料表', [s.scheme_id for s in P.schemes],
                               format_func=lambda x: f'{x}｜{P.scheme(x).name}')
            st.download_button('下載客戶包材資料表（.xlsx）', customer_sheet(P, sid),
                               f'{sid}_packaging_data.xlsx', width='stretch')
    st.subheader('操作紀錄')
    if P.audit:
        st.dataframe(pd.DataFrame(P.audit[::-1]).astype(str), hide_index=True, width='stretch')
    else:
        st.caption('尚無紀錄。')


def page_settings() -> None:
    st.title('參數與費率')
    st.caption('運費、材質屬性、EPR 費率與外箱規格都可以修改，儲存後所有方案會重新計算。')
    c1, c2 = st.columns(2)
    cost = c1.number_input('每 40 呎櫃海運費（元）', 0.0, 1e7, float(P.freight.container_cost), 1000.0)
    m3 = c2.number_input('每櫃可用體積（m³）', 1.0, 80.0, float(P.freight.usable_m3), 0.5)
    st.subheader('材質')
    mdf = pd.DataFrame([{'代碼': m.code, '名稱': m.name, '類別': m.family, '可回收': m.recyclable,
                         'EPR 費率（元/kg）': m.epr_rate, '備註': m.note} for m in P.materials])
    medit = st.data_editor(mdf, hide_index=True, width='stretch', disabled=['代碼'], key='mats')
    st.subheader('外箱規格庫')
    cdf = pd.DataFrame([{'代碼': c.code, '名稱': c.name, '長': c.inner.l, '寬': c.inner.w, '高': c.inner.h,
                         '重量 g': c.weight_g, '單價': c.unit_cost, '訂製': c.custom} for c in P.cartons])
    cedit = st.data_editor(cdf, hide_index=True, width='stretch', num_rows='dynamic', key='cartons')
    if st.button('儲存參數', type='primary'):
        P.freight.container_cost, P.freight.usable_m3 = cost, m3
        for m, (_, r) in zip(P.materials, medit.iterrows()):
            m.name, m.family, m.recyclable = r['名稱'], r['類別'], bool(r['可回收'])
            m.epr_rate, m.note = float(r['EPR 費率（元/kg）']), r['備註']
        P.cartons = [Carton(str(r['代碼']), str(r['名稱']), Dims(float(r['長']), float(r['寬']), float(r['高'])),
                            float(r['重量 g']), float(r['單價']), bool(r['訂製']))
                     for _, r in cedit.iterrows() if str(r['代碼'] or '').strip()]
        P.log(USER, 'edit_settings')
        commit('參數已儲存，所有方案已重新計算')
        st.rerun()
    st.subheader('PPWR 時程（法規參數版本 ' + P.regulation_version + '）')
    st.dataframe(pd.DataFrame(MILESTONES, columns=['法定基準日', '適用事項', '條文']), hide_index=True,
                 width='stretch')


{'合規儀表板': page_dashboard, '新品包裝方案': page_schemes, '包裝 BOM': page_bom,
 '混裝訂單裝箱': page_mixed, '變更影響': page_impact, 'ERP 匯入匯出': page_erp,
 '參數與費率': page_settings}[page]()
