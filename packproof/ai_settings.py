"""Reusable, per-provider API key and model controls in Streamlit."""
from __future__ import annotations
import streamlit as st
from .ai_providers import PROVIDERS


def provider_controls(setting, scope: str) -> tuple[str, str, str]:
    """Return provider ID, model ID, key; never display or persist a secret."""
    provider = st.selectbox(
        'AI 供應商', list(PROVIDERS), format_func=lambda p: PROVIDERS[p]['label'],
        key=f'{scope}_provider')
    cfg = PROVIDERS[provider]
    env_key = setting(cfg['env_key'])
    default_model = setting(cfg['env_model']).strip()
    choices = list(cfg['models'])
    if default_model and default_model not in choices:
        choices.insert(0, default_model)
    choices.append('自訂模型 ID')
    chosen = st.selectbox('AI 模型', choices, key=f'{scope}_model_{provider}')
    if chosen == '自訂模型 ID':
        model = st.text_input('模型 ID', placeholder='輸入供應商支援的模型名稱',
                              key=f'{scope}_custom_model_{provider}').strip()
    else:
        model = chosen
    use_personal = False
    if env_key:
        st.caption('網站已設定 '+cfg['label']+' 服務金鑰。')
        use_personal = st.checkbox('改用我的個人金鑰',
                                   key=f'{scope}_personal_{provider}')
    if not env_key or use_personal:
        api_key = st.text_input(cfg['label']+' API Key（目前登入工作階段）',
                                type='password', key='user_'+provider+'_api_key',
                                placeholder='請貼上此服務供應商的金鑰',
                                help='僅在目前網站工作階段使用；不儲存到 GitHub 或資料庫。').strip()
        st.link_button('建立或管理 '+cfg['label']+' API 金鑰', cfg['key_url'])
    else:
        api_key = env_key
    st.caption('各家 AI API 依自身費率與額度計費；目前不會將金鑰寫入工作底稿或稽核紀錄。')
    return provider, model, api_key
