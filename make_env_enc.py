#!/usr/bin/env python3
"""make_env_enc.py - Regenera .env.local.enc a partir de .env.local.

Uso:
  python make_env_enc.py            # sobrescribe .env.local.enc si existe
  python make_env_enc.py mienv.enc  # usa otro archivo de origen

Si ya existe .env.local.enc y no hay --force, no lo sobreescribe.
"""
import sys
from pathlib import Path

from cryptography.fernet import Fernet

# La clave DEBE coincidir con FERNET_KEY de startup.py
FERNET_KEY = b'gTtx2hZny8f4uTidAkzY_kft2GKJFYJEUdFZY9RzMtw='


def main() -> int:
    args = [a for a in sys.argv[1:] if a != '--force']
    force = '--force' in sys.argv[1:]
    src = Path(args[0]) if args else Path('.env.local')

    if not src.is_file():
        print(f"[ERROR] No existe {src}")
        return 1

    dst = src.with_name(src.name + '.enc')
    if dst.exists() and not force:
        print(f"[AVISO] {dst} ya existe. Para sobrescribir: python make_env_enc.py {src} --force")
        return 0

    f = Fernet(FERNET_KEY)
    dst.write_bytes(f.encrypt(src.read_bytes()))
    # Verificacion inmediata
    assert f.decrypt(dst.read_bytes()) == src.read_bytes()
    print(f"OK: {dst} generado ({dst.stat().st_size} bytes a partir de {src})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
