"""앱 설정. 비밀번호 같은 값은 .env 파일에서만 읽는다."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_DIR = Path(__file__).resolve().parents[2]          # localhub-order/
PROJECT_DIR = REPO_DIR.parent                           # LocalHub_Ordering_System/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    data_dir: Path = REPO_DIR / "data"
    company_name: str = "로컬허브"

    # Gmail SMTP (앱 비밀번호는 .env 에만 둔다)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from_name: str = "(주)로컬허브"
    # 테스트 모드: 모든 메일을 이 주소로만 보낸다. 비우면 smtp_user 로 보낸다.
    mail_test_mode: bool = True
    mail_test_recipient: str = ""

    @property
    def db_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'localhub.db').as_posix()}"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def output_dir(self) -> Path:
        return self.data_dir / "outputs"


settings = Settings()
for _d in (settings.data_dir, settings.upload_dir, settings.output_dir):
    _d.mkdir(parents=True, exist_ok=True)
