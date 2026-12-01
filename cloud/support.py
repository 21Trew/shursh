"""Opt-in, direct VTB PAYMO and Sber gifts. No payments, storage or bank requests."""
import hashlib
import os
import re
import struct
import zlib
from urllib.parse import urlsplit, unquote
from functools import lru_cache

_URL = re.compile(r'(?:https://vtb\.paymo\.ru/collect-money/qr/\?transaction=[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|https://www\.sberbank\.ru/ru/choise_bank\?requisiteNumber=7[0-9]{10}&bankCode=[0-9]{12})')


def configured_url():
    url = os.environ.get('SHURSH_SUPPORT_URL', '')
    if os.environ.get('SHURSH_SUPPORT_ENABLED') != '1' or not _URL.fullmatch(url):
        return None
    return url


def valid_public_url(url):
    """Public HTTPS only; never fetch or resolve an administrator's link."""
    if not isinstance(url,str) or not 1<=len(url)<=200 or not url.startswith('https://'):
        return False
    if not re.fullmatch(r'[\x21-\x7e]+',url) or any(c in url for c in ('\\','<','>','"',"'")):
        return False
    if re.search(r'%(?![0-9a-fA-F]{2})',url) or re.search(r'[\x00-\x20\x7f]',unquote(url)):
        return False
    try:
        parts=urlsplit(url)
        host=parts.hostname or ''
        if parts.scheme!='https' or parts.netloc.lower()!=host or parts.username is not None or parts.password is not None:
            return False
    except ValueError:
        return False
    # Reject local names, literal addresses and malformed labels. No DNS lookup.
    labels=host.split('.')
    return (len(host)<=253 and len(labels)>=2 and bool(re.fullmatch(r'[a-z]{2,63}',labels[-1]))
            and labels[-1] not in ('local','localhost','internal','lan','home','onion')
            and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',label) for label in labels))


def qr_key(url):
    return hashlib.sha256(url.encode('ascii')).hexdigest()[:20]


@lru_cache(maxsize=8)
def qr_matrix(url):
    if not valid_public_url(url):
        raise ValueError('Unsupported gift link')
    import qrcode
    qr = qrcode.QRCode(version=6, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=1, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    return tuple(tuple(row) for row in qr.get_matrix())


def module_count(url):
    return len(qr_matrix(url))


@lru_cache(maxsize=8)
def qr_png(url):
    """Raster PNG, integer modules and four-module quiet zone; no extra imaging package."""
    matrix = qr_matrix(url)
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
