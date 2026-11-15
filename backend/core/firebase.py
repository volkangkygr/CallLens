import logging

import firebase_admin
from firebase_admin import auth, credentials, firestore

from core.config import settings

logger = logging.getLogger(__name__)


def init_firebase() -> None:
    if firebase_admin._apps:
        return
    account_file = settings.service_account_file()
    if not account_file.is_file():
        raise FileNotFoundError("firebase_service_account_missing")
    firebase_admin.initialize_app(credentials.Certificate(str(account_file)))


def get_firestore() -> firestore.Client:
    init_firebase()
    return firestore.client()


def get_user_by_email(email: str) -> auth.UserRecord:
    init_firebase()
    return auth.get_user_by_email(email)


def init_firebase_for_startup() -> None:
    try:
        init_firebase()
    except Exception:
        logger.error("errorCategory=firebase_init_failed")
