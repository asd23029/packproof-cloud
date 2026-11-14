"""Account creation errors must distinguish Supabase shared mail quota from abuse throttles."""
from unittest.mock import Mock, patch
import pytest
from packproof.cloud_backend import auth_call, CloudError


def error_response(status, code, *, header_code=None):
    response = Mock()
    response.ok = False
    response.status_code = status
    response.headers = {"x-sb-error-code": header_code} if header_code else {}
    response.json.return_value = {"code": code} if code else {}
    return response


def test_signup_mail_quota_has_actionable_error_and_no_retry():
    response = error_response(429, "over_email_send_rate_limit")
    with patch("packproof.cloud_backend.requests.request", return_value=response) as req:
        with pytest.raises(CloudError, match="網站共用的驗證信寄送額度已滿"):
            auth_call("https://example.supabase.co", "public-key", "POST",
                      "signup", {"email": "test@example.org", "password": "dummy"})
    assert req.call_count == 1


def test_signup_mail_quota_code_from_header():
    response = error_response(429, None, header_code="over_email_send_rate_limit")
    with patch("packproof.cloud_backend.requests.request", return_value=response):
        with pytest.raises(CloudError, match="SMTP"):
            auth_call("https://example.supabase.co", "public-key", "POST",
                      "signup", {})


def test_signup_restricted_recipient_needs_custom_mailer():
    response = error_response(400, "email_address_not_authorized")
    with patch("packproof.cloud_backend.requests.request", return_value=response):
        with pytest.raises(CloudError, match="一般使用者信箱"):
            auth_call("https://example.supabase.co", "public-key", "POST",
                      "signup", {})


def test_other_rate_limit_does_not_claim_email_quota():
    response = error_response(429, "over_request_rate_limit")
    with patch("packproof.cloud_backend.requests.request", return_value=response):
        with pytest.raises(CloudError, match="短時間內請求次數過多"):
            auth_call("https://example.supabase.co", "public-key", "POST",
                      "token?grant_type=password", {})


def test_signup_bad_input_is_not_described_as_bad_login():
    response = error_response(422, "invalid_credentials")
    with patch("packproof.cloud_backend.requests.request", return_value=response):
        with pytest.raises(CloudError, match="無法建立帳號"):
            auth_call("https://example.supabase.co", "public-key", "POST",
                      "signup", {})
