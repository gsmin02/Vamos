from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """서버 환경 변수. 이름과 기본값은 server/.env.example과 같게 유지한다."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./vamos.db"
    public_base_url: str = "http://localhost:8000"
    place_search_provider: Literal["fake", "kakao"] = "fake"
    kakao_rest_api_key: SecretStr | None = None
    link_fetcher: Literal["fake", "http"] = "fake"

    @field_validator("public_base_url")
    @classmethod
    def _normalize_public_base_url(cls, value: str) -> str:
        """초대 링크의 앞부분. 앞뒤 공백과 끝의 `/`를 지우고 http(s) 절대 주소인지 확인한다.

        뒤에 `/i/{token}`을 붙이므로 쿼리·프래그먼트가 없어야 하고, 링크마다 노출되는 사용자 정보도
        받지 않는다.
        """
        url = value.strip().rstrip("/")
        if any(char.isspace() or not char.isprintable() for char in url):
            raise ValueError("PUBLIC_BASE_URL must not contain whitespace or control characters")
        parts = urlsplit(url)
        # 범위를 벗어나거나 숫자가 아닌 포트는 parts.port가 ValueError를 낸다.
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.port == 0:
            raise ValueError("PUBLIC_BASE_URL must be an absolute http(s) URL")
        if "?" in url or "#" in url or "@" in parts.netloc:
            raise ValueError("PUBLIC_BASE_URL must not have a query, fragment, or user info")
        return url

    def require_kakao_key(self) -> SecretStr:
        key = self.kakao_rest_api_key
        if key is None or not key.get_secret_value().strip():
            raise RuntimeError("KAKAO_REST_API_KEY is required when PLACE_SEARCH_PROVIDER=kakao")
        return key


@lru_cache
def get_settings() -> Settings:
    """프로세스에서 한 번 읽은 설정. 환경 변수를 바꾼 테스트는 캐시를 비운다(cache_clear)."""
    return Settings()
