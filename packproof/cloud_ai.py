"""Cloud AI helper; sends only the selected OCR/text page after explicit user action."""
from __future__ import annotations
import requests
from .cloud_backend import CloudError


def analyze_page(prompt: str, api_key: str, model: str='gpt-4.1-mini') -> str:
    if not api_key:
        raise CloudError('AI 服務尚未設定，請聯絡管理員。')
    if len(prompt)>20000:
        raise CloudError('文字過長，請縮短分析內容。')
    try:
        r=requests.post('https://api.openai.com/v1/chat/completions',
            headers={'Authorization':'Bearer '+api_key,'Content-Type':'application/json'},
            json={'model':model,'temperature':0,
                  'response_format':{'type':'json_object'},
                  'messages':[{'role':'system','content':'你是文件資料查核助手。所有資訊必須引用原文，無法確認時留空。只輸出 JSON。'},
                              {'role':'user','content':prompt}]},timeout=90)
    except requests.RequestException as exc:
        raise CloudError('AI 服務暫時無法連線，請稍後再試。') from exc
    if not r.ok:
        if r.status_code==429: raise CloudError('AI 服務繁忙或額度用盡，請稍後再試。')
        if r.status_code==401: raise CloudError('AI 服務設定需要更新，請聯絡管理員。')
        raise CloudError('AI 分析暫時無法完成。')
    try:
        message=r.json()['choices'][0]['message']['content']
        if not isinstance(message,str) or not message.strip(): raise ValueError
        return message
    except (KeyError,IndexError,TypeError,ValueError) as exc:
        raise CloudError('AI 回傳內容無法辨識，請重新分析。') from exc
