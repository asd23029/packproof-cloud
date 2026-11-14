"""Legacy route: AI evidence review has moved into the main PackProof workspace.

Existing bookmarks still open the same case, SKU and audit workflow.
"""
from __future__ import annotations
import streamlit as st

st.session_state["page"] = "AI 分析與稽核"
st.session_state["ai_workspace_mode"] = "法遵稽核"
st.switch_page("app.py")
