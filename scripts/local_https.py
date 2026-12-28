#!/usr/bin/env python3
"""Local Root CA + SAN TLS Certificate Generator & Dual-Port (HTTP 8000 + HTTPS 8443) Uvicorn Runner.

Designed for TikTok OpenReel AI mobile PWA over trusted LAN Wi-Fi without affecting PC localhost HTTP or MCP.
Certificates live outside the repo under `%LOCALAPPDATA%\\OpenReelAI\\https\\` by default.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import ipaddress
import os
import socket
import sys
from pathlib import Path
from typing import Any


def _default_cert_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home())
    return Path(base) / "OpenReelAI" / "https"


def get_tls_paths() -> dict[str, Path]:
    cdir = _default_cert_dir()
    return {
        "dir": cdir,
        "root_ca": Path(os.environ.get("OPENREEL_TLS_CA") or (cdir / "rootCA.pem")),
        "root_key": cdir / "rootCA-key.pem",
        "cert": Path(os.environ.get("OPENREEL_TLS_CERT") or (cdir / "cert.pem")),
        "key": Path(os.environ.get("OPENREEL_TLS_KEY") or (cdir / "key.pem")),
    }


def get_https_port() -> int:
    try:
        p = int(os.environ.get("OPENREEL_HTTPS_PORT") or "8443")
        return p if 1 <= p <= 65535 else 8443
    except ValueError:
        return 8443


def detect_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        return "127.0.0.1"


def _cert_covers_ip_and_valid(cert_path: Path, lan_ip: str, min_days_left: int = 30) -> bool:
    if not cert_path.is_file():
        return False
    try:
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        now = dt.datetime.now(dt.timezone.utc)
        not_after = cert.not_valid_after_utc if hasattr(cert, "not_valid_after_utc") else cert.not_valid_after.replace(tzinfo=dt.timezone.utc)
        if (not_after - now).days < min_days_left:
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        ip_strs = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        if lan_ip and lan_ip != "127.0.0.1" and lan_ip not in ip_strs:
            return False
        return True
    except Exception:
        return False


def ensure_local_https_certs(
    lan_ip: str = "",
    extra_hosts: list[str] | None = None,
    *,
    cert_dir: Path | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Generate iOS-compliant local Root CA + 395-day SAN leaf cert (reuses existing CA when valid)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    if cert_dir is not None:
        cdir = Path(cert_dir)
        ca_path = cdir / "rootCA.pem"
        ca_key_path = cdir / "rootCA-key.pem"
        cert_path = cdir / "cert.pem"
        key_path = cdir / "key.pem"
    else:
        paths = get_tls_paths()
        cdir = paths["dir"]
        ca_path = paths["root_ca"]
        ca_key_path = paths["root_key"]
        cert_path = paths["cert"]
        key_path = paths["key"]

    cdir.mkdir(parents=True, exist_ok=True)
    eff_ip = (lan_ip or detect_lan_ip()).strip()
    now = dt.datetime.now(dt.timezone.utc)

    # 1. Load or create Root CA (10-year validity, iOS X.509 v3 compliant)
    if ca_path.is_file() and ca_key_path.is_file():
        ca_cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
    else:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OpenReel AI Local"),
                x509.NameAttribute(NameOID.COMMON_NAME, "OpenReel AI Local Root CA"),
            ]
        )
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_name)
            .issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    key_cert_sign=True,
                    crl_sign=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
            .sign(private_key=ca_key, algorithm=hashes.SHA256())
        )
        ca_key_path.write_bytes(
            ca_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    # 2. Create/refresh Leaf Server Cert (395 days — under Apple's 398-day TLS limit)
    if not force_refresh and key_path.is_file() and _cert_covers_ip_and_valid(cert_path, eff_ip):
        return {
            "ok": True,
            "refreshed": False,
            "lan_ip": eff_ip,
            "root_ca_path": str(ca_path),
            "cert_path": str(cert_path),
            "key_path": str(key_path),
            "https_port": get_https_port(),
            "https_url": f"https://{eff_ip}:{get_https_port()}",
        }

    hostname = socket.gethostname().strip()
    dns_names: list[str] = ["localhost"]
    if hostname:
        dns_names.append(hostname)
        if not hostname.lower().endswith(".local"):
            dns_names.append(f"{hostname}.local")
    for h in (extra_hosts or []):
        hs = str(h or "").strip()
        if hs and hs not in dns_names:
            try:
                ipaddress.ip_address(hs)
            except ValueError:
                dns_names.append(hs)

    ip_objs = [ipaddress.ip_address("127.0.0.1")]
    for cand_ip in [eff_ip, *(extra_hosts or [])]:
        try:
            ip_o = ipaddress.ip_address(str(cand_ip).strip())
            if ip_o not in ip_objs:
                ip_objs.append(ip_o)
        except ValueError:
            pass

    san_entries: list[x509.GeneralName] = [x509.DNSName(d) for d in dict.fromkeys(dns_names)]
    san_entries.extend(x509.IPAddress(ip_o) for ip_o in ip_objs)

    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_name = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OpenReel AI Local"),
            x509.NameAttribute(NameOID.COMMON_NAME, eff_ip or "localhost"),
        ]
    )
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=395))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )
    key_path.write_bytes(
        leaf_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(leaf_cert.public_bytes(serialization.Encoding.PEM))
    return {
        "ok": True,
        "refreshed": True,
        "lan_ip": eff_ip,
        "root_ca_path": str(ca_path),
        "cert_path": str(cert_path),
        "key_path": str(key_path),
        "https_port": get_https_port(),
        "https_url": f"https://{eff_ip}:{get_https_port()}",
    }


def get_local_https_status(lan_ip: str = "") -> dict[str, Any]:
    paths = get_tls_paths()
    eff_ip = (lan_ip or detect_lan_ip()).strip()
    port = get_https_port()
    cert_exists = paths["cert"].is_file() and paths["key"].is_file()
    ca_exists = paths["root_ca"].is_file()
    return {
        "enabled": cert_exists,
        "cert_exists": cert_exists,
        "root_ca_exists": ca_exists,
        "https_port": port,
        "lan_ip": eff_ip,
        "https_url": f"https://{eff_ip}:{port}",
        "cert_path": str(paths["cert"]),
        "root_ca_path": str(paths["root_ca"]),
    }


async def _serve_dual_async(host: str, http_port: int, https_port: int) -> None:
    import uvicorn

    repo_root = str(Path(__file__).resolve().parents[1])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from scripts.webapp.app import app

    servers: list[uvicorn.Server] = []
    http_cfg = uvicorn.Config(app, host=host, port=http_port, log_level="info")
    servers.append(uvicorn.Server(http_cfg))

    paths = get_tls_paths()
    if paths["cert"].is_file() and paths["key"].is_file():
        https_cfg = uvicorn.Config(
            app,
            host=host,
            port=https_port,
            ssl_certfile=str(paths["cert"]),
            ssl_keyfile=str(paths["key"]),
            log_level="info",
        )
        servers.append(uvicorn.Server(https_cfg))
        print(f"[OpenReel Dual-Server] HTTP :{http_port} + HTTPS :{https_port} (cert={paths['cert']})", flush=True)
    else:
        print(f"[OpenReel Dual-Server] HTTP :{http_port} only (no TLS cert found at {paths['cert']})", flush=True)

    await asyncio.gather(*(srv.serve() for srv in servers))


def run_dual_server(host: str = "0.0.0.0", http_port: int = 8000, https_port: int | None = None) -> None:
    port_s = get_https_port() if https_port is None else int(https_port)
    asyncio.run(_serve_dual_async(host, http_port, port_s))


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenReel AI local HTTPS cert & dual-port server")
    parser.add_argument("--init", action="store_true", help="Generate/refresh Root CA + LAN SAN certificate")
    parser.add_argument("--serve", action="store_true", help="Run dual HTTP 8000 + HTTPS 8443 Uvicorn server")
    parser.add_argument("--force", action="store_true", help="Force regenerate leaf certificate")
    parser.add_argument("--ip", default="", help="Override LAN IP for SAN")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--http-port", type=int, default=8000)
    parser.add_argument("--https-port", type=int, default=get_https_port())
    args = parser.parse_args()

    if args.init:
        info = ensure_local_https_certs(lan_ip=args.ip, force_refresh=args.force)
        print(f"LOCAL_HTTPS_READY url={info['https_url']} refreshed={info['refreshed']}")
        print(f"ROOT_CA={info['root_ca_path']}")
        print(f"CERT={info['cert_path']}")
        print(f"KEY={info['key_path']}")
        return

    if args.serve:
        run_dual_server(host=args.host, http_port=args.http_port, https_port=args.https_port)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
