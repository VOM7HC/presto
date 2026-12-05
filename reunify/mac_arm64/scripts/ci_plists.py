"""Check or write the Resources plists the legacy macOS ARM64 job creates.

``platforms/mac/Resources/Info.plist`` and ``version.plist`` are gitignored.
The legacy workflow (``.github/workflows/macos-arm64.yml``) writes them with two
here-documents before ``xcodebuild`` runs. The port keeps byte-identical
copies in ``product/Resources/`` so the legacy build and the CMake snapshot use the same
inputs. This script extracts the here-documents from the workflow and

  check   fails unless they equal the ``product/Resources/`` copies;
  write   additionally writes them into a checkout's Resources directory.
"""

import argparse
import os
import re
import sys

NAMES = ("Info.plist", "version.plist")


def heredocs(workflow):
    text = open(workflow, encoding="utf-8").read()
    out = {}
    for name in NAMES:
        m = re.search(r"cat > platforms/mac/Resources/%s <<'PLIST'\n(.*?)\n[ \t]*PLIST\n" % re.escape(name), text, re.S)
        if not m:
            raise SystemExit("ci_plists.py: no here-document for %s in %s" % (name, workflow))
        lines = m.group(1).split("\n")
        indent = min(len(l) - len(l.lstrip(" ")) for l in lines if l.strip())
        out[name] = "\n".join(l[indent:] for l in lines) + "\n"
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("check", "write"))
    ap.add_argument("--workflow", required=True)
    ap.add_argument("--product", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "product", "Resources"))
    ap.add_argument("--resources", help="Resources directory to write (write)")
    args = ap.parse_args()
    docs = heredocs(args.workflow)
    status = 0
    for name, text in docs.items():
        mine = open(os.path.join(args.product, name), encoding="utf-8").read()
        if mine != text:
            sys.stderr.write("ci_plists.py: product/Resources/%s differs from the legacy workflow here-document\n" % name)
            status = 1
    if status == 0 and args.action == "write":
        if not args.resources:
            raise SystemExit("ci_plists.py: write needs --resources")
        for name, text in docs.items():
            with open(os.path.join(args.resources, name), "w", encoding="utf-8") as f:
                f.write(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
