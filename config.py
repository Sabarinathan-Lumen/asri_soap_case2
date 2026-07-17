from configparser import ConfigParser
from pathlib import Path

config = ConfigParser()

config_path = Path(__file__).parent / "config.ini"

if not config_path.exists():
    raise FileNotFoundError("config.ini not found")

config.read(config_path)
