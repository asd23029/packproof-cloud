"""Tests for the OpenAI integration; calls are mocked to prevent API charges."""
from unittest.mock import Mock, patch
import pytest
from packproof.cloud_ai import analyze_page
from packproof.cloud_backend import CloudError

def test_real_openai_endpoint_payload_and_json_parsing():
    expected = '{"products": []}'
    response = Mock(ok=True)
    response.json.return_value = {"choices": [{"message": {"content": expected}}]}
    with patch('packproof.cloud_ai.requests.post', return_value=response) as post:
        assert analyze_page('SKU:123; original text', 'sk-dummy-test', 'gpt-4.1-mini') == expected
        assert post.call_count == 1
        args, kwargs = post.call_args
        assert args == ('https://api.openai.com/v1/chat/completions',)
        assert kwargs['headers']['Authorization'] == 'Bearer sk-dummy-test'
        assert kwargs['json']['model'] == 'gpt-4.1-mini'
        assert kwargs['json']['response_format'] == {'type': 'json_object'}
        assert 'SKU:123; original text' in kwargs['json']['messages'][-1]['content']

def test_no_secret_does_not_call_api():
    with patch('packproof.cloud_ai.requests.post') as post:
        with pytest.raises(CloudError, match='尚未設定'):
            analyze_page('A', '')
        post.assert_not_called()

def test_model_rejection_has_safe_message_not_secret():
    response = Mock(ok=False, status_code=401)
    with patch('packproof.cloud_ai.requests.post', return_value=response):
        with pytest.raises(CloudError) as error:
            analyze_page('A', 'sk-do-not-expose')
    assert 'sk-do-not-expose' not in str(error.value)

def test_prompt_length_is_limited_before_call():
    with patch('packproof.cloud_ai.requests.post') as post:
        with pytest.raises(CloudError, match='文字過長'):
            analyze_page('A' * 20001, 'sk-test')
        post.assert_not_called()
