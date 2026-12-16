"""PackFit 包剛好：嵌入 ERP 之出口包裝減量與 PPWR 合規預評決策系統。"""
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
from packfit.erp_io import (ImportError_, customer_sheet, erp_writeback, export_workbook,
                            import_workbook, template_workbook)
from packfit.evaluate import Evaluation, evaluate
from packfit.packing import OrderLine, choose_carton, design_custom_carton, empty_space_ratio, pack_mixed
from packfit.regulation import MAX_EMPTY_SPACE_RATIO, MILESTONES, REGULATION
from packfit.viz import packing_figure

st.set_page_config(page_title='包剛好 PackFit｜包裝減量與 PPWR 合規預評', page_icon='📦',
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
.pf-grade{display:inline-block;padding:1px 10px;border-radius:6px;font-weight:700}
.pf-A,.pf-B{background:#D1FADF;color:#067647}.pf-C{background:#FEF0C7;color:#B54708}.pf-X{background:#FEE4E2;color:#B42318}
.pf-kv{display:flex;justify-content:space-between;border-bottom:1px dashed #EAECF0;padding:3px 0;font-size:.92rem}
</style>""", unsafe_allow_html=True)

STATUS_LABEL = {'draft': '草稿', 'approved': '已核准', 'needs_review': '待重新確認'}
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
    st.caption('PACKFIT 包剛好')
    st.title('新品包裝，在建立料號時就做對。')
    st.write('包裝 BOM 卷算、3D 裝箱與 PPWR 合規預評，一次比較合規與成本。')
    options = ['立即體驗（情境個案）'] + (['登入帳號', '建立帳號'] if CLOUD_READY else [])
    mode = st.radio('使用方式', options, horizontal=True)
    if mode.startswith('立即體驗'):
        st.caption('無須註冊，載入「A 公司」情境資料；資料只存在目前工作階段。')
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
def grade_badge(grade: str) -> str:
    cls = 'X' if grade == '未達 C' else grade
    return f'<span class="pf-grade pf-{cls}">{grade}</span>'


def kv(label: str, value: str) -> str:
    return f'<div class="pf-kv"><span>{label}</span><b>{value}</b></div>'


def fmt_esr(ev: Evaluation) -> str:
    return '—' if ev.esr is None else f'{ev.esr:.1%}'


def scheme_card(ev: Evaluation, best: bool) -> None:
    sc = ev.scheme
    with st.container(border=True):
        st.markdown(f"**{sc.name}** {'✓ 建議' if best else ''}  \n"
                    f"<span style='color:#667085;font-size:.85rem'>{STATUS_LABEL.get(sc.status, sc.status)}"
                    f" · {sc.scheme_id}</span>", unsafe_allow_html=True)
        st.markdown(
            kv('銷售包裝重', f'{ev.sales_weight_g:,.0f} g') +
            kv('可回收占比', f'{ev.recyclable_share:.1%}') +
            kv('預估等級', grade_badge(ev.grade)) +
            kv('外箱（每箱件數）', f'{ev.carton_label}（{ev.units_per_carton}）') +
            kv('外箱空隙率', fmt_esr(ev)) +
            kv('40 呎櫃可裝', f'{ev.units_per_container:,} 台') +
            kv('每台包材', f'{ev.packaging_cost:.1f} 元') +
            kv('每台海運', f'{ev.freight_cost:.1f} 元') +
            kv('包材＋運費', f'{ev.subtotal:.1f} 元') +
            kv('EPR 費（示意費率）', f'{ev.epr_cost:.2f} 元'),
            unsafe_allow_html=True)


def checks_block(ev: Evaluation) -> None:
    for c in ev.checks:
        art = f'（{c.article}）' if c.article else ''
        st.markdown(f"<div class='pf-{c.status}'>{ICON[c.status]} <b>{c.title}</b>：{c.detail}{art}</div>",
                    unsafe_allow_html=True)
    st.caption('可回收等級依材質重量占比預估；正式評級以歐盟委任法規公布之標準為準。')


def best_scheme(evs: list[Evaluation]) -> Evaluation | None:
    ok = [e for e in evs if e.fail_count == 0 and e.grade in ('A', 'B')]
    return min(ok, key=lambda e: e.subtotal) if ok else None


def all_item_codes() -> list[str]:
    return sorted({c.item_code for s in P.schemes for c in s.components})


# ------------------------------------------------------------------ sidebar
PAGES = ['合規儀表板', '新品包裝方案', '包裝 BOM', '混裝訂單裝箱', '變更影響', 'ERP 匯入匯出', '參數與費率']
with st.sidebar:
    st.markdown('### 包剛好 PackFit')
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
    st.title('SKU 合規儀表板')
    evs = [evaluate(P, s) for s in P.schemes]
    by_sku = {}
    for e in evs:
        cur = by_sku.get(e.scheme.sku)
        rank = {'approved': 0, 'needs_review': 1, 'draft': 2}
        if cur is None or rank.get(e.scheme.status, 3) < rank.get(cur.scheme.status, 3):
            by_sku[e.scheme.sku] = e
    active = list(by_sku.values())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('出口 SKU', len(P.skus))
    complete = sum(1 for s in P.skus if any(x.scheme.sku == s.sku and x.scheme.components for x in evs))
    c2.metric('包裝資料完整', f'{complete}/{len(P.skus)}')
    low = sum(1 for e in active if e.grade in ('C', '未達 C'))
    c3.metric('使用中方案等級 C 以下', low)
    over = sum(1 for e in active if e.esr is not None and e.esr > MAX_EMPTY_SPACE_RATIO)
    c4.metric('空隙率超過 50%', over)
    rows = []
    for e in evs:
        sku = P.sku(e.scheme.sku)
        rows.append({'料號': sku.sku, '品名': sku.name, '方案': e.scheme.name,
                     '狀態': STATUS_LABEL.get(e.scheme.status, e.scheme.status),
                     '可回收占比': f'{e.recyclable_share:.1%}', '預估等級': e.grade,
                     '外箱空隙率': fmt_esr(e), '包材＋運費（元／台）': round(e.subtotal, 1),
                     '不合格項目': e.fail_count})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.subheader('PPWR 主要時程')
    st.dataframe(pd.DataFrame(MILESTONES, columns=['適用時點', '義務', '條文']),
                 hide_index=True, width='stretch')
    st.caption(f'依據：{REGULATION}。部分義務以法定日期或實施細則生效後一定期間之較晚者為準。')


def page_schemes() -> None:
    st.title('新品包裝方案比較')
    sku_code = st.selectbox('料號', [s.sku for s in P.skus],
                            format_func=lambda c: f'{c}｜{P.sku(c).name}')
    sku = P.sku(sku_code)
    schemes = P.schemes_for(sku_code)
    if not schemes:
        st.info('此料號尚無包裝方案，請到「包裝 BOM」建立。')
        return
    evs = [evaluate(P, s) for s in schemes]
    best = best_scheme(evs)
    st.caption(f'產品 {sku.product.label()} cm、{sku.product_weight_g:g} g、易損等級 {sku.fragility}；'
               f'年出口歐盟 {sku.eu_annual_units:,} 台')
    cols = st.columns(min(len(evs), 3))
    for i, ev in enumerate(evs):
        with cols[i % len(cols)]:
            scheme_card(ev, best is not None and ev.scheme.scheme_id == best.scheme.scheme_id)
    if best and len(evs) > 1:
        base = next((e for e in evs if e.scheme.status == 'approved'), evs[0])
        if base.scheme.scheme_id != best.scheme.scheme_id:
            saving = (base.subtotal - best.subtotal) * sku.eu_annual_units
            st.success(f'建議方案「{best.scheme.name}」較「{base.scheme.name}」每台節省 '
                       f'{base.subtotal - best.subtotal:.1f} 元，以年出口量估算約 {saving:,.0f} 元。')

    st.divider()
    sid = st.radio('檢視方案', [e.scheme.scheme_id for e in evs], horizontal=True,
                   format_func=lambda x: P.scheme(x).name)
    ev = next(e for e in evs if e.scheme.scheme_id == sid)
    sc = ev.scheme
    left, right = st.columns([1.35, 1])
    with left:
        st.markdown(f'**3D 裝箱檢視｜外箱 {ev.carton_label} cm**')
        if sc.carton_code and ev.placements:
            st.plotly_chart(packing_figure(P.carton(sc.carton_code).inner, ev.placements),
                            width='stretch', config={'displaylogo': False})
            st.caption(f'{ev.units_per_carton} × 彩盒 {sc.sales_box.label()} cm；空隙率 {fmt_esr(ev)}'
                       f'（上限 {MAX_EMPTY_SPACE_RATIO:.0%}）；40 呎櫃可裝 {ev.units_per_container:,} 台')
        else:
            st.info('尚未指定外箱或彩盒無法放入外箱。')
    with right:
        st.markdown(f'**合規預評｜{sc.name}**')
        checks_block(ev)
        st.markdown('**動作**')
        units = st.number_input('訂製外箱每箱件數', 1, 200, ev.units_per_carton or 4, key=f'u_{sid}')
        if st.button('依彩盒自動設計訂製外箱', key=f'design_{sid}', width='stretch'):
            dims, grid = design_custom_carton(sc.sales_box, int(units))
            code = f'CT-X-{sc.scheme_id}'
            P.cartons = [c for c in P.cartons if c.code != code]
            P.cartons.append(Carton(code, f'訂製外箱 {sc.scheme_id}', dims,
                                    round(dims.volume_l * 10.2), round(dims.volume_l * 0.41, 1), True))
            sc.carton_code, sc.units_per_carton = code, int(units)
            P.log(USER, 'design_carton', scheme=sc.scheme_id, carton=dims.label(), grid=list(grid))
            commit(f'已建立訂製外箱 {dims.label()} cm（排列 {grid[0]}×{grid[1]}×{grid[2]}）')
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
            st.caption('核准前須通過落摔測試，且合規預評沒有不合格項目。')
        if st.button('複製為新草稿方案', key=f'dup_{sid}', width='stretch'):
            new = deepcopy(sc)
            n = len(P.schemes_for(sku_code))
            new.scheme_id, new.name = f'{sku_code}-S{n}', f'{sc.name}（複製）'
            new.status, new.approved_by, new.approved_at, new.drop_test_passed = 'draft', '', '', False
            P.schemes.append(new)
            P.log(USER, 'duplicate', source=sid, scheme=new.scheme_id)
            commit(f'已建立 {new.scheme_id}，請到「包裝 BOM」編輯')
            st.rerun()


def page_bom() -> None:
    st.title('包裝 BOM')
    st.caption('每一層包材記錄材質、重量、版本與檢測報告，並標記 PPWR 三層分類（銷售／集合／運輸）。')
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
    st.subheader('卷算結果')
    rows = [{'層級': LAYER_LABELS[k], '重量 g（每台）': round(v.weight_g, 1),
             '可回收重量 g': round(v.recyclable_g, 1),
             '可回收占比': f'{v.share:.1%}' if v.weight_g else '—'} for k, v in ev.layers.items()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.markdown(f'銷售包裝預估等級：{grade_badge(ev.grade)}　每台包材＋運費 **{ev.subtotal:.1f} 元**',
                unsafe_allow_html=True)


def page_mixed() -> None:
    st.title('混裝訂單裝箱')
    st.caption('輸入一筆訂單的品項與數量，系統從外箱規格庫找出能裝下全部品項的最小外箱，並與慣用外箱比較空隙率。')
    boxes = {}
    for s in P.skus:
        sch = next((x for x in P.schemes_for(s.sku) if x.status == 'approved'), None)
        sch = sch or (P.schemes_for(s.sku)[0] if P.schemes_for(s.sku) else None)
        if sch:
            boxes[s.sku] = sch.sales_box
    default = pd.DataFrame([{'料號': 'SP-02', '數量': 8}, {'料號': 'PS-65', '數量': 4}])
    order = st.data_editor(default, num_rows='dynamic', hide_index=True, key='order',
                           column_config={'料號': st.column_config.SelectboxColumn(options=list(boxes)),
                                          '數量': st.column_config.NumberColumn(min_value=1, step=1)})
    std = [c for c in P.cartons if not c.custom]
    habit = st.selectbox('慣用外箱（比較基準）', [c.code for c in std],
                         index=[c.code for c in std].index('CT-D') if 'CT-D' in [c.code for c in std] else 0,
                         format_func=lambda c: f'{c}｜{P.carton(c).inner.label()}｜{P.carton(c).inner.volume_l:.1f} L')
    lines = [OrderLine(r['料號'], boxes[r['料號']], int(r['數量'])) for _, r in order.iterrows()
             if r['料號'] in boxes and pd.notna(r['數量']) and int(r['數量']) > 0]
    if not lines:
        st.info('請輸入至少一個品項。')
        return
    content = sum(ln.box.volume_l * ln.qty for ln in lines)
    choice = choose_carton(lines, P.cartons)
    hc = P.carton(habit)
    habit_fit = pack_mixed(lines, hc.inner) is not None
    c1, c2, c3 = st.columns(3)
    c1.metric('銷售包裝總體積', f'{content:.2f} L')
    c2.metric(f'慣用外箱 {hc.inner.label()}',
              f'{empty_space_ratio(hc.inner.volume_l, content):.1%}' if habit_fit else '裝不下')
    if choice:
        c3.metric(f'建議外箱 {choice.carton.inner.label()}', f'{choice.esr:.1%}',
                  delta=(f'{(choice.esr - empty_space_ratio(hc.inner.volume_l, content)) * 100:.1f} 個百分點'
                         if habit_fit else None), delta_color='inverse')
        st.plotly_chart(packing_figure(choice.carton.inner, choice.placements), width='stretch',
                        config={'displaylogo': False})
        st.caption('裝箱採極點法啟發式演算法，並要求每件底面至少 70% 有支撐。')
    else:
        c3.metric('建議外箱', '無單一外箱可裝')
        st.warning('外箱規格庫中沒有單一外箱能裝下全部品項，請拆單或新增外箱規格。')


def page_impact() -> None:
    st.title('包材變更影響分析')
    st.caption('包材換料、改重量或更換供應商時，找出所有受影響的 SKU；已核准方案會標記為「待重新確認」。')
    code = st.selectbox('包材料號', all_item_codes())
    sample = next(c for s in P.schemes for c in s.components if c.item_code == code)
    c1, c2, c3 = st.columns(3)
    mats = [m.code for m in P.materials]
    mat = c1.selectbox('新材質', mats, index=mats.index(sample.material))
    weight = c2.number_input('新單件重 g', 0.0, 10000.0, float(sample.weight_g), 1.0)
    supplier = c3.text_input('新供應商', sample.supplier)
    changes = {k: v for k, v in (('material', mat), ('weight_g', weight), ('supplier', supplier))
               if v != getattr(sample, k)}
    if not changes:
        st.info(f'使用此包材的方案：{len(impact.usages(P, code))} 個。修改上方欄位即可預覽影響。')
        return
    hits = impact.preview(P, code, **changes)
    st.dataframe(pd.DataFrame([{
        '料號': h.sku, '方案': h.scheme_name, '目前狀態': STATUS_LABEL.get(h.status, h.status),
        '可回收占比（前→後）': f'{h.share_before:.1%} → {h.share_after:.1%}',
        '預估等級（前→後）': f'{h.grade_before} → {h.grade_after}',
        '等級改變': '是' if h.grade_changed else '否'} for h in hits]), hide_index=True, width='stretch')
    if st.button('套用變更並通知', type='primary'):
        touched = impact.apply_change(P, code, user=USER, **changes)
        commit(f'已更新 {len(touched)} 個方案，版本號已遞增')
        st.rerun()


def page_erp() -> None:
    st.title('ERP 匯入匯出')
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown('**從 ERP 匯入**')
            st.caption('工作表：料號主檔、包裝BOM、外箱規格、材質。可先下載範本，貼上 ERP 匯出資料。')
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
            st.markdown('**寫回 ERP 與輸出**')
            st.download_button('已核准包裝 BOM（ERP 寫回 CSV）', erp_writeback(P), 'packfit_erp_writeback.csv',
                               'text/csv', width='stretch')
            st.download_button('完整資料（.xlsx）', export_workbook(P), 'packfit_export.xlsx', width='stretch')
            sid = st.selectbox('客戶包材資料表', [s.scheme_id for s in P.schemes],
                               format_func=lambda x: f'{x}｜{P.scheme(x).name}')
            st.download_button('下載客戶包材資料表（.xlsx）', customer_sheet(P, sid),
                               f'{sid}_packaging_data.xlsx', width='stretch')
    st.subheader('稽核紀錄')
    if P.audit:
        st.dataframe(pd.DataFrame(P.audit[::-1]).astype(str), hide_index=True, width='stretch')
    else:
        st.caption('尚無紀錄。')


def page_settings() -> None:
    st.title('參數與費率')
    st.caption('運費、材質回收屬性與 EPR 費率均為可調參數；預設值為情境示意，請依實際報價與各國費率更新。')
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
        commit('參數已儲存，所有方案將依新參數重算')
        st.rerun()
    st.subheader('PPWR 時程（法規參數版本 ' + P.regulation_version + '）')
    st.dataframe(pd.DataFrame(MILESTONES, columns=['適用時點', '義務', '條文']), hide_index=True,
                 width='stretch')


{'合規儀表板': page_dashboard, '新品包裝方案': page_schemes, '包裝 BOM': page_bom,
 '混裝訂單裝箱': page_mixed, '變更影響': page_impact, 'ERP 匯入匯出': page_erp,
 '參數與費率': page_settings}[page]()
