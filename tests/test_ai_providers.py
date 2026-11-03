"""Mock three providers; prevent API usage during deployment tests."""
import json
from unittest.mock import Mock, patch
import pytest
from packproof.ai_providers import generate_json, PROVIDERS, _validated_json
from packproof.cloud_backend import CloudError


@pytest.mark.parametrize("provider,data", [
    ("openai", {"choices":[{"message":{"content":'{"status":"ok"}'}}]}),
    ("gemini", {"candidates":[{"content":{"parts":[{"text":'{"status":"ok"}'}]}}]}),
    ("anthropic", {"content":[{"type":"text","text":'{"status":"ok"}'}]}),
])
def test_api_provider_payload(provider, data):
    response=Mock(ok=True,status_code=200)
    response.json.return_value=data
    with patch('packproof.ai_providers.requests.post', return_value=response) as post:
        reply=generate_json('Only evidence',provider,'do-not-log-test-key')
        assert json.loads(reply)=={'status':'ok'}
        args,kwargs=post.call_args
        endpoint=args[0]
        assert endpoint.startswith('https://')
        assert 'do-not-log-test-key' not in endpoint
        assert kwargs['allow_redirects'] is False
        if provider == 'gemini':
            assert '/models/' + PROVIDERS[provider]['models'][0] + ':generateContent' in endpoint
        else:
            assert kwargs['json']['model'] == PROVIDERS[provider]['models'][0]
        if provider=='openai':
            assert endpoint=='https://api.openai.com/v1/chat/completions'
            assert kwargs['headers']['Authorization']=='Bearer do-not-log-test-key'
        elif provider=='gemini':
            assert 'generativelanguage.googleapis.com' in endpoint
            assert kwargs['headers']['x-goog-api-key']=='do-not-log-test-key'
            assert kwargs['json']['generationConfig']['responseMimeType']=='application/json'
        else:
            assert endpoint=='https://api.anthropic.com/v1/messages'
            assert kwargs['headers']['x-api-key']=='do-not-log-test-key'
            assert kwargs['headers']['anthropic-version']=='2026-10-21'


def test_no_key_blocks_network():
    with patch('packproof.ai_providers.requests.post') as post:
        with pytest.raises(CloudError,match='缺少'):
            generate_json('A','gemini','')
        post.assert_not_called()


def test_bad_model_blocks_network():
    with patch('packproof.ai_providers.requests.post') as post:
        with pytest.raises(CloudError):
            generate_json('A','gemini','local-test',model='../evil?key=abc')
        post.assert_not_called()


def test_unexpected_redirect_blocks_key_leak():
    r=Mock(ok=False,status_code=302)
    with patch('packproof.ai_providers.requests.post',return_value=r):
        with pytest.raises(CloudError,match='非預期轉址'):
            generate_json('text','gemini','test-api-secret')


def test_api_errors_dont_echo_secret():
    r=Mock(ok=False,status_code=401)
    with patch('packproof.ai_providers.requests.post',return_value=r):
        with pytest.raises(CloudError) as exc:
            generate_json('text','anthropic','do-not-display-secret')
        assert 'do-not-display-secret' not in str(exc.value)


def test_fenced_json_and_reject_non_json():
    fence=chr(96)*3
    assert json.loads(_validated_json(fence+'json\n{"x":1}\n'+fence))=={"x":1}
    with pytest.raises(CloudError):
        _validated_json('The answer is yes.')


def test_app_navigation_uses_next_steps_and_supporting_order():
    from pathlib import Path
    app=Path(__file__).resolve().parents[1].joinpath('app.py').read_text(encoding='utf-8')
    pos=[app.index("'"+name+"'",app.index("active = st.radio(")) for name in
         ('匯入文件','商品覆核','法規預審','產生文件','官方法規查詢','操作紀錄')]
    assert pos == sorted(pos)
    assert '下一步：商品覆核' in app
    assert '下一步：法規預審' in app
    assert '下一步：產生文件' in app
    assert '不套用 EU PPWR' not in app
