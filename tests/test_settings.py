from app.core.config import Settings


def test_comma_separated_cors_origins_are_loaded_from_dotenv(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CORS_ORIGINS=http://localhost:5173,http://localhost:8000\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.cors_origins == [
        "http://localhost:5173",
        "http://localhost:8000",
    ]
