"""Visible, persistent individual-product selector shared by review and AI screens."""
from __future__ import annotations

import streamlit as st


def choose_product(products, source_sha: str, user_id: str, page_name: str):
    """Return (index, product); persist selection across PackProof workflow pages.

    The persisted key is account and document scoped, preventing one user's
    selection or another document's SKU from being reused as the review target.
    """
    if not products:
        return None, None

    scope = f'{user_id}_{source_sha}'
    saved_key = 'selected_product_index_' + scope
    widget_key = 'product_dropdown_' + page_name + '_' + scope
    stored = st.session_state.get(saved_key, 0)
    if not isinstance(stored, int) or not 0 <= stored < len(products):
        stored = 0
        st.session_state[saved_key] = 0

    # Streamlit removes a page-specific widget when it is not rendered.
    # Initialize from our separate persisted value on first appearance.
    if widget_key not in st.session_state:
        st.session_state[widget_key] = stored

    def remember_selection() -> None:
        st.session_state[saved_key] = st.session_state[widget_key]

    st.markdown('### 選擇要檢驗的產品')
    chosen = st.selectbox(
        '個別產品（SKU／品名／來源頁碼）',
        options=list(range(len(products))),
        format_func=lambda i: (
            f'{products[i].sku or "未提供 SKU"}｜'
            f'{products[i].name or "未提供品名"}｜'
            f'第 {products[i].page} 頁｜第 {i+1}/{len(products)} 筆'
        ),
        key=widget_key,
        on_change=remember_selection,
        width='stretch',
        help='選擇後，商品覆核、法規預審、AI 稽核及文件輸出會針對這筆產品。'
    )
    st.session_state[saved_key] = chosen
    selected = products[chosen]
    st.caption(
        f'本文件共有 {len(products)} 筆產品｜目前檢驗：'
        f'{selected.sku or "未提供 SKU"}｜{selected.name or "未提供品名"}'
    )
    return chosen, selected
