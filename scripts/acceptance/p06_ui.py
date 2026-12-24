"""Start only a disposable offline P06 Host. No credential from the developer environment."""
import argparse
import logging
import os
import tempfile
from pathlib import Path

from host.app import HostConfig, Host
from host.server import HostServer, create_app
from host.secrets import MemorySecrets
from scripts.acceptance.p06_fixture import install
from scripts.tickstream_dev import DevStore


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--dev-example", action="store_true")
    parser.add_argument("--rollover", action="store_true")
    parser.add_argument("--port", type=int, default=18036)
    parser.add_argument("--ui-port", type=int, default=15179)
    args = parser.parse_args()
    os.environ.pop("TICKSTREAM_API_KEY", None)
    logging.basicConfig(level=logging.WARNING)
    with tempfile.TemporaryDirectory(prefix="p06-offline-") as tmp:
        base = Path(tmp)
        data = base / "trial"
        data.mkdir()
        root = install(base, chart=True, manual=True, rollover=args.rollover)
        secret = "synthetic-only" if args.dev_example else None
        config = HostConfig(data_dir=data, user_dir=data, port=args.port, signal_port=0,
                            ui_url=f"http://127.0.0.1:{args.ui_port}/", official_root=root,
                            only={"market","chart","trading"},
                            secrets_store=DevStore(data,secret,MemorySecrets()))
        host = Host(config)
        server = HostServer(create_app(host),args.port,config.ui_url)
        print(data,flush=True)
        server.run()


if __name__=="__main__":
    main()
