from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """서버 환경 변수. 이름과 기본값은 server/.env.example과 같게 유지한다."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./vamos.db"
    public_base_url: str = "http://localhost:8000"
    place_search_provider: Literal["fake", "kakao"] = "fake"
    kakao_rest_api_key: SecretStr | None = None

    def require_kakao_key(self) -> SecretStr:
        key = self.kakao_rest_api_key
        if key is None or not key.get_secret_value().strip():
            raise RuntimeError("KAKAO_REST_API_KEY is required when PLACE_SEARCH_PROVIDER=kakao")
        return key
