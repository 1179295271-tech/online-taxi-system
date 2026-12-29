from pydantic import SecretStr

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.auth.contracts import PhoneChangeSms, SmsPort, SmsRequest


class TestSmsAdapter:
    """Development delivery: the caller displays the code in the registration form."""

    def send(self, request: SmsRequest | PhoneChangeSms, code: SecretStr) -> None:
        if settings.app_env not in ("development", "test"):
            raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信渠道未配置")


def get_sms_port() -> SmsPort:
    if settings.app_env not in ("development", "test"):
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "短信渠道未配置")
    return TestSmsAdapter()
