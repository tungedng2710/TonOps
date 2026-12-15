"""Expose authorized repository Settings for pending catalog entries.

Extract the pinned portal's bundled asset, verify it, and serve the one-line
compatibility change through Nginx. The embedded upstream binary stays intact.
"""

import hashlib
from pathlib import Path


ASSET_NAME = "components-Dvcc0ScX.js"
ASSET_SIZE = 1_672_796
ASSET_SHA256 = "e49e9673f6201c1246246fda4d6c0387d441013a737f00aefaa10d9c2e6770ca"
PREFIX = b"var e=Object.defineProperty,a=(a,t,l)=>((a,t,l)=>t in a?e(a,t,{"


def main():
    portal = Path("/opt/csghub/embedded/sv/portal/bin/csghub-portal").read_bytes()
    if portal.count(PREFIX) != 1:
        raise SystemExit("Cannot uniquely locate the pinned portal component asset")
    offset = portal.index(PREFIX)
    asset = portal[offset:offset + ASSET_SIZE]
    if hashlib.sha256(asset).hexdigest() != ASSET_SHA256:
        raise SystemExit("Portal asset changed; review the override before rebuilding")
    old = b'e.settingsVisibility&&"pending"!==e.repo.syncStatus?'
    if asset.count(old) != 1:
        raise SystemExit("Expected exactly one repository Settings visibility guard")
    asset = asset.replace(old, b'e.settingsVisibility?', 1)
    output = Path("/opt/csghub/overrides") / ASSET_NAME
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(asset)
    template = Path("/opt/csghub/embedded/etc/nginx/nginx.conf.sample")
    original = template.read_text()
    marker = "        # Default route\n"
    if original.count(marker) != 1:
        raise SystemExit("Expected exactly one main Nginx application route")
    location = (
        f"        location = /assets/{ASSET_NAME} {{\n"
        f"            alias {output};\n"
        '            add_header Cache-Control "no-cache";\n'
        "            etag on;\n"
        "        }\n\n"
    )
    template.write_text(original.replace(marker, location + marker, 1))


if __name__ == "__main__":
    main()
