"""Shared, owner-bound encryption and in-memory Telegram clients."""
import json
import os

from cryptography.fernet import Fernet
from telethon import TelegramClient
from telethon.sessions import StringSession


def encrypt(owner_id, data):
    payload = json.dumps({'owner_id': str(owner_id), 'data': data}).encode()
    return Fernet(os.environ['TELEGRAM_SESSION_KEY']).encrypt(payload).decode()


def decrypt(owner_id, ciphertext):
    payload = json.loads(Fernet(os.environ['TELEGRAM_SESSION_KEY']).decrypt(ciphertext.encode()))
    if payload['owner_id'] != str(owner_id):
        raise ValueError('Telegram session owner mismatch.')
    return payload['data']


def telegram_client(session=''):
    return TelegramClient(StringSession(session), int(os.environ['TELEGRAM_API_ID']),
                          os.environ['TELEGRAM_API_HASH'], flood_sleep_threshold=0,
                          request_retries=1, connection_retries=1, timeout=15)
