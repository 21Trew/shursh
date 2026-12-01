"""Opt-in, direct VTB PAYMO and Sber gifts. No payments, storage or bank requests."""
import hashlib
import os
import re
import struct
import zlib
from functools import lru_cache

_URL = re.compile(r'(?:https://vtb\.paymo\.ru/collect-money/qr/\?transaction=[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|https://www\.sberbank\.ru/ru/choise_bank\?requisiteNumber=7[0-9]{10}&bankCode=[0-9]{12})')


def configured_url():
    url = os.environ.get('SHURSH_SUPPORT_URL', '')
    if os.environ.get('SHURSH_SUPPORT_ENABLED') != '1' or not _URL.fullmatch(url):
        return None
    return url


def qr_key(url):
    return hashlib.sha256(url.encode('ascii')).hexdigest()[:20]


@lru_cache(maxsize=2)
def qr_png(url):
    """Use the existing qrcode package; emit PNG without an imaging dependency.

    Version 6/M has 41 modules plus a four-module quiet zone on every side.
    Integer scaling in CSS at 147/196 pixels preserves the QR grid.
    """
    if not _URL.fullmatch(url):
        raise ValueError('Unsupported gift link')
    import qrcode
    qr = qrcode.QRCode(version=6, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=1, border=4)
    qr.add_data(url)
    qr.make(fit=False)
    matrix = qr.get_matrix()
    scale = 12
    size = len(matrix) * scale
    raw = b''.join((b'\0' + b''.join((b'\0' if bit else b'\xff') * scale
                                     for bit in row)) * scale for row in matrix)

    def chunk(kind, data):
        return (struct.pack('!I', len(data)) + kind + data +
                struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff))

    return (b'\x89PNG\r\n\x1a\n' +
            chunk(b'IHDR', struct.pack('!IIBBBBB', size, size, 8, 0, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))
