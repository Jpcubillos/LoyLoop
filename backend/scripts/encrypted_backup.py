"""AES-256-GCM encrypted logical backup stream. No plaintext dump on disk.

The decryption helper authenticates before returning any bytes. Keep the key
separate from the backup directory; a lost key makes the archive unrecoverable.
"""
import base64
import binascii
import hashlib
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
import json
import subprocess
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b'LOYLOOP-AES256GCM-v1\x00'
CHUNK = 1024 * 1024
MAX_RESTORE_BYTES = 512 * 1024**2


def load_key(value=None):
    value = os.environ.get('LOYLOOP_BACKUP_KEY', '') if value is None else value
    try:
        key = base64.b64decode(value, validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise ValueError('Backup key must be a base64 encoded 32-byte secret') from None
    if len(key) != 32:
        raise ValueError('Backup key must be a base64 encoded 32-byte secret')
    return key


def encrypt_stream(source, output, key):
    nonce = os.urandom(12)
    enc = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    header = MAGIC + nonce
    enc.authenticate_additional_data(header)
    output.write(header)
    while True:
        chunk = source.read(CHUNK)
        if not chunk:
            break
        output.write(enc.update(chunk))
    output.write(enc.finalize())
    output.write(enc.tag)


def decrypt_archive(path, key):
    path = Path(path)
    # Bounded authenticated restore. For larger databases use a separately reviewed streaming restore.
    if path.stat().st_size > MAX_RESTORE_BYTES:
        raise ValueError('Encrypted backup exceeds supported restore size')
    with path.open('rb') as source:
        header = source.read(len(MAGIC)+12)
        if len(header) != len(MAGIC)+12 or not header.startswith(MAGIC):
            raise ValueError('Invalid encrypted archive format')
        start = source.tell()
        source.seek(-16, 2)
        end = source.tell()
        if end < start:
            raise ValueError('Truncated encrypted archive')
        tag = source.read(16)
        source.seek(start)
        dec = Cipher(algorithms.AES(key),modes.GCM(header[-12:],tag)).decryptor()
        dec.authenticate_additional_data(header)
        data = bytearray()
        while source.tell() < end:
            chunk = source.read(min(CHUNK,end-source.tell()))
            if not chunk:
                raise ValueError("Truncated encrypted archive")
            data.extend(dec.update(chunk))
        data.extend(dec.finalize())  # Invalid tag raises before bytes reach restore.
        return bytes(data)


def encrypted_dump(command, archive, key, diagnostic):
    archive = Path(archive)
    partial = archive.with_suffix('.partial')
    try:
        # Diagnostic may contain database details; the parent protects its directory.
        with open(diagnostic,'wb') as error, partial.open('xb') as output:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=error) as process:
                try:
                    encrypt_stream(process.stdout,output,key)
                    if process.wait():
                        raise RuntimeError('Backup export failed; private diagnostics captured')
                except BaseException:
                    process.kill()
                    process.wait()
                    raise
            output.flush()
            os.fsync(output.fileno())
        partial.replace(archive)
    finally:
        partial.unlink(missing_ok=True)


def file_sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(CHUNK),b''):
            digest.update(chunk)
    return digest.hexdigest()


def prune_verified(root, retention_days, *, now=None):
    """Delete only our previously verified encrypted archives, never arbitrary files."""
    if type(retention_days) is not int or not 1 <= retention_days <= 3650:
        raise ValueError('Retention must be 1–3650 days')
    root=Path(root).resolve()
    cutoff=(now or datetime.now(timezone.utc))-timedelta(days=retention_days)
    removed=0
    for directory in root.iterdir():
        if directory.is_symlink() or not directory.is_dir():
            continue
        report=directory/'evidence.json'; archive=directory/'database.dump.enc'
        if report.is_symlink() or archive.is_symlink() or not report.is_file() or not archive.is_file():
            continue
        try:
            data=json.loads(report.read_text(encoding='utf-8'))
            date=datetime.strptime(data['timestamp_utc'].split('-')[0],'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
        except (ValueError,KeyError,TypeError,AttributeError):
            continue
        if date >= cutoff or data.get('restore')!='passed' or data.get('encryption')!='AES-256-GCM':
            continue
        if directory.name!=data['timestamp_utc'] or file_sha256(archive)!=data.get('archive_sha256'):
            continue
        # Never delete anything except these named artifacts. Preserve other evidence.
        archive.unlink()
        report.unlink()
        removed+=1
    return removed
