from dataclasses import dataclass
import os


@dataclass(frozen=True)
class AppConfig:
    data_dir: str
    app_password: str
    static_dir: str
    timezone_name: str

    @property
    def db_path(self) -> str:
        return os.path.join(self.data_dir, "briefing.db")


def load_config() -> AppConfig:
    return AppConfig(
        data_dir=os.environ.get("DATA_DIR", "/data"),
        app_password=os.environ.get("APP_PASSWORD", "").strip(),
        static_dir=os.environ.get("STATIC_DIR", "/app/static"),
        timezone_name=os.environ.get("TZ", "Asia/Seoul"),
    )


config = load_config()
