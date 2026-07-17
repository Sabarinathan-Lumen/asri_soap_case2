import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from requests import Session
from zeep import Client
from zeep.transports import Transport

from config import config

logger = logging.getLogger(__name__)


class AuthService:

    def __init__(self):

        self.login_wsdl = config["LOGIN"]["LOGIN_WSDL"]
        self.login_user = config["LOGIN"]["LOGIN_USER"]
        self.login_pass = config["LOGIN"]["LOGIN_PASS"]

        self.token_cache_file = config["APP"]["TOKEN_CACHE_FILE"]

        self.token_validity_hours = int(
            config["APP"]["TOKEN_VALIDITY_HOURS"]
        )

    def clear_cache(self):
        """Clear the token cache file"""
        cache_file = Path(self.token_cache_file)
        if cache_file.exists():
            cache_file.unlink()
            logger.info("Token cache cleared")

    def get_valid_session(self, force_refresh=False):

        cache_file = Path(self.token_cache_file)

        if not force_refresh and cache_file.exists():

            try:

                with open(cache_file, "r") as f:
                    cache = json.load(f)

                token_time = datetime.fromisoformat(
                    cache["timestamp"]
                )

                if datetime.now() - token_time < timedelta(
                    hours=self.token_validity_hours
                ):

                    session = Session()

                    if "cookies" in cache:
                        session.cookies.update(
                            cache["cookies"]
                        )

                    logger.info("Using cached session")

                    return cache["token"], session

            except Exception as e:
                logger.warning(f"Invalid cache: {e}")

        return self.login()

    def login(self):

        session = Session()

        transport = Transport(session=session)

        client = Client(
            wsdl=self.login_wsdl,
            transport=transport
        )

        response = client.service.login(
            userID=self.login_user,
            password=self.login_pass
        )

        cache_data = {
            "token": str(response),
            "timestamp": datetime.now().isoformat(),
            "cookies": dict(session.cookies)
        }

        with open(self.token_cache_file, "w") as f:
            json.dump(cache_data, f, indent=2)

        logger.info("SOAP login successful")

        return cache_data["token"], session
