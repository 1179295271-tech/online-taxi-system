import json
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from pydantic import SecretStr

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.auth.contracts import PhoneChangeSms, SmsPort, SmsRequest


class TestSmsAdapter:
    """Development delivery: the caller displays the code in the registration form."""

    def send(self, request: SmsRequest | PhoneChangeSms, code: SecretStr) -> None:
        if settings.app_env not in ("development", "test"):
            raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信渠道未配置")


class YunpianSmsAdapter:
    """Send via the domestic HTTPS API. A timeout has an unknown delivery outcome."""

    def send(self, request: SmsRequest | PhoneChangeSms, code: SecretStr) -> None:
        template = (
            settings.sms_register_template
            if request.purpose == "REGISTER"
            else settings.sms_change_phone_template
        )
        key = settings.yunpian_api_key
        if not key or not key.get_secret_value().strip() or template.count("{code}") != 1:
            raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信渠道配置不完整")
        body = urlencode(
            {
                "apikey": key.get_secret_value(),
                "mobile": request.phone,
                "text": template.replace("{code}", code.get_secret_value()),
            }
        )
        conn = HTTPSConnection("sms.yunpian.com", timeout=settings.sms_timeout_seconds)
        try:
            conn.request(
                "POST",
                "/v2/sms/single_send.json",
                body,
                {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            )
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError
            payload = response.read(8193)
            if len(payload) > 8192:
                raise ValueError
            result = json.loads(payload)
            if (
                not isinstance(result, dict)
                or type(result.get("code")) is not int
                or result["code"] != 0
                or type(result.get("sid")) is not int
                or result["sid"] <= 0
            ):
                raise ValueError
        except (OSError, HTTPException, ValueError, RecursionError):
            raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信服务暂不可用，请稍后再试") from None
        finally:
            conn.close()


def get_sms_port() -> SmsPort:
    if settings.sms_provider == "yunpian":
        return YunpianSmsAdapter()
    if settings.app_env not in ("development", "test"):
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信渠道未配置")
    return TestSmsAdapter()
