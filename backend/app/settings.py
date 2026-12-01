"""환경 설정. 모든 값은 환경변수로 덮어쓸 수 있다 (.env 파일 없이 동작하도록 기본값을 둔다)."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


def _load_dotenv(path: Path):
    """backend/.env 의 KEY=VALUE 를 환경변수로(이미 설정된 값은 유지). 별도 패키지 없이 최소 구현."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


if os.environ.get("MIRI_NO_DOTENV") != "1":        # 테스트·검증 스크립트는 개발자 .env 영향을 받지 않게
    _load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str) -> str:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _int_env(name: str, default: str) -> int:
    v = _env(name, default)
    try:
        return int(v)
    except ValueError:
        raise RuntimeError(f"{name}는 정수여야 해요(지금 값: {v!r})") from None


def _path(v: str) -> Path:
    p = Path(v)
    return p if p.is_absolute() else (BACKEND_DIR / p).resolve()


def _db_url(v: str) -> str:
    """sqlite 상대 경로는 실행 위치가 아니라 backend/ 기준으로 해석."""
    prefix = "sqlite:///"
    if v.startswith(prefix) and not v.startswith("sqlite:////") and v[len(prefix):] not in ("", ":memory:"):
        return prefix + str(_path(v[len(prefix):]))
    return v


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _db_url(_env("MIRI_DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'miri.db'}")))
    data_dir: Path = field(default_factory=lambda: _path(_env("MIRI_DATA_DIR", str(ROOT_DIR / "data_raw"))))
    # 관리자 API(/admin/*)용 키. 비워 두면 관리자 API를 끈다(로그인이 없으므로 X-Admin-Key 헤더로만 확인)
    admin_key: str = field(default_factory=lambda: _env("MIRI_ADMIN_KEY", ""))
    cors_origins: list[str] = field(default_factory=lambda: _env(
        "MIRI_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","))
    kakao_rest_key: str = field(default_factory=lambda: _env("KAKAO_REST_API_KEY", ""))
    frontend_dist: Path = field(default_factory=lambda: _path(_env("MIRI_FRONTEND_DIST", str(ROOT_DIR / "frontend" / "dist"))))
    # AI 해설(Claude). 키를 넣으면 켜지고, 비워 두면 AI 기능만 꺼진다(나머지 분석은 그대로).
    # MIRI_ANTHROPIC_API_KEY가 우선 — 같은 환경에서 도는 다른 Anthropic 도구가 ANTHROPIC_API_KEY를 함께 집어 쓰지 않게
    anthropic_api_key: str = field(default_factory=lambda: _env("MIRI_ANTHROPIC_API_KEY", "") or _env("ANTHROPIC_API_KEY", ""))
    ai_model: str = field(default_factory=lambda: _env("MIRI_AI_MODEL", "claude-opus-5-5"))
    # 로그인이 없어 누구나 부를 수 있으므로 비용 상한: 서버 하루 호출 수 · 같은 접속자의 하루·1분 호출 수 · 동시에 기다리는 호출 수
    ai_daily_limit: int = field(default_factory=lambda: _int_env("MIRI_AI_DAILY_LIMIT", "300"))
    ai_per_client_daily: int = field(default_factory=lambda: _int_env("MIRI_AI_PER_CLIENT_DAILY", "30"))
    ai_per_minute: int = field(default_factory=lambda: _int_env("MIRI_AI_PER_MINUTE", "5"))
    ai_concurrency: int = field(default_factory=lambda: _int_env("MIRI_AI_CONCURRENCY", "4"))
    # 앞단 프록시 수(Render는 1). 0이면 X-Forwarded-For를 믿지 않고 직접 연결한 주소로 접속자를 구분한다
    trusted_proxies: int = field(default_factory=lambda: _int_env("MIRI_TRUSTED_PROXIES", "0"))

    def __post_init__(self):
        k = self.admin_key
        # 헤더(X-Admin-Key)로 보낼 수 있는 값만: 공백 없는 ASCII 인쇄 문자 32자 이상, 예시값 아님
        if k and (len(k) < 32 or not all("!" <= ch <= "~" for ch in k) or "change-me" in k.lower()):
            raise RuntimeError("MIRI_ADMIN_KEY는 공백 없는 영문·숫자·기호 32자 이상이어야 해요(예시값 불가). "
                               "python -c \"import secrets;print(secrets.token_urlsafe(48))\" 로 만든 값을 넣으세요")
        for name in ("ai_daily_limit", "ai_per_client_daily", "ai_per_minute", "ai_concurrency"):
            if getattr(self, name) < 1:
                raise RuntimeError(f"MIRI_{name.upper()}는 1 이상이어야 해요")
        if self.trusted_proxies < 0:
            raise RuntimeError("MIRI_TRUSTED_PROXIES는 0 이상이어야 해요")

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_api_key)


settings = Settings()
