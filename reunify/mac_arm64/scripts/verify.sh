#!/bin/sh
# Run the macOS ARM64 review-gate checks and write out/release/evidence/checks.txt.
#
#   scripts/verify.sh --legacy LEGACY_WORKTREE [--edit-port PORT] [--no-smoke] [--no-clean]
#
# LEGACY_WORKTREE holds a finished legacy build (scripts/legacy_build.sh, whose
# evidence is in out/release/evidence/legacy). The main workspace is rebuilt
# from clean here (--no-clean reuses it). PORT is a disposable built port
# (scripts/edit_workspace.sh) for the edit tests. CMAKE selects cmake.
set -eu
port=$(cd "$(dirname "$0")/.." && pwd -P)
canonical=$(cd "$port/../.." && pwd -P)
ws="$port/out/release"
ev="$ws/evidence"
legacy= edit= smoke=1 clean=1
while [ $# -gt 0 ]; do
  case $1 in
    --legacy) legacy=$(cd "$2" && pwd -P); shift 2 ;;
    --edit-port) edit=$(cd "$2" && pwd -P); shift 2 ;;
    --no-smoke) smoke=0; shift ;;
    --no-clean) clean=0; shift ;;
    *) echo "verify.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done
[ -n "$legacy" ] || { echo "verify.sh: --legacy is required" >&2; exit 2; }
export CMAKE="${CMAKE:-cmake}"
export PERL5LIB="${PERL5LIB:-$HOME/perl5/lib/perl5}"
py="python3 -I"
status=0
note() { echo "== $*"; }
record() { # name exit-code
  echo "$1 $2" >> "$ev/checks.txt"
  [ "$2" -eq 0 ] || status=1
}
mkdir -p "$ev"
: > "$ev/checks.txt"
legacy_ev="$ev/legacy"
legacy_dmg="$legacy_ev/Opera-macos-arm64.dmg"
test -f "$legacy_dmg" || { echo "verify.sh: $legacy_dmg is missing (run legacy_build.sh)" >&2; exit 1; }

note "canonical tree state before the build"
git_state() { git -C "$canonical" status --porcelain=v1 --ignored --untracked-files=all -- . ':(exclude)reunify/mac_arm64/out' | sort; }
git_state > "$ev/canonical-before.txt"

if [ "$clean" -eq 1 ]; then
  note "clean build and stage"
  rc=0; "$port/scripts/build.sh" --clean clean || rc=$?
  record clean_build "$rc"
  [ "$rc" -eq 0 ] || exit 1
  build_label=clean
else
  build_label=$(ls -t "$ev"/*/product-build.log | head -1 | xargs dirname | xargs basename)
fi

note "candidate DMG hash, recorded before any comparison"
(cd "$ws/packages" && shasum -a 256 Opera-macos-arm64.dmg) | tee "$ev/candidate-dmg.sha256"
cmp -s "$ev/candidate-dmg.sha256" "$ws/packages/Opera-macos-arm64.dmg.sha256"; record dmg_hash_matches_stage_record $?

git_state > "$ev/canonical-after.txt"
rc=0; cmp -s "$ev/canonical-before.txt" "$ev/canonical-after.txt" || rc=1
record canonical_tree_untouched "$rc"
# Snapshot fidelity: every tracked product file is in the snapshot with its
# content, index mode (under the umask) and link target.
rc=0; $py - "$canonical" "$ws/source" > "$ev/snapshot-fidelity.txt" <<'EOF' || rc=$?
import os, stat, subprocess, sys, filecmp
canonical, snap = sys.argv[1], sys.argv[2]
out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=canonical, capture_output=True, check=True).stdout
umask = os.umask(0); os.umask(umask)
bad, n = [], 0
for e in out.split(b"\0"):
    if not e:
        continue
    meta, path = e.split(b"\t", 1); mode = meta.split()[0].decode(); path = path.decode()
    if path.startswith(("reunify/", ".github/", "document/")) or mode == "160000":
        continue
    n += 1
    c, s = os.path.join(canonical, path), os.path.join(snap, path)
    if mode == "120000":
        ok = os.path.islink(s) and os.readlink(s) == os.readlink(c)
    else:
        want = (0o777 if mode == "100755" else 0o666) & ~umask
        ok = os.path.isfile(s) and not os.path.islink(s) and stat.S_IMODE(os.lstat(s).st_mode) == want and filecmp.cmp(c, s, shallow=False)
    if not ok:
        bad.append(path)
print("tracked product files: %d, mismatches: %d" % (n, len(bad)))
for b in bad[:50]:
    print("MISMATCH " + b)
sys.exit(1 if bad else 0)
EOF
record snapshot_matches_canonical "$rc"

note "stage/ equals the assembled bundle and the DMG payload"
rc=0; $py "$port/scripts/verify.py" stage --port "$port" --output "$ev" || rc=$?
record stage_matches_dmg "$rc"

note "evaluated Xcode build settings against the legacy project"
mkdir -p "$ev/settings"
rc=0; $py "$port/scripts/settings_diff.py" --legacy-root "$legacy" --legacy-settings "$legacy_ev/settings" \
  --snapshot "$ws/source" --workspace-build "$ws/build" --output "$ev/settings/settings-diff.json" \
  > "$ev/settings/settings-diff.txt" || rc=$?
cat "$ev/settings/settings-diff.txt" | grep -v "^  inert"
record xcode_settings_match "$rc"

note "source inventory against the legacy project"
rc=0; $py - "$legacy_ev/legacy-project.pbxproj" "$legacy" "$ws/source" "$port/scripts" > "$ev/inventory-compare.txt" <<'EOF' || rc=$?
import sys
sys.path.insert(0, sys.argv[4])
import presto_setup as p
def lists(proj, root):
    o = p.Setup.__new__(p.Setup); o.project_dir = root + "/platforms/mac"; o.pbxproj = lambda: proj
    return {k: [x[len(root) + 1:] for x in v] for k, v in o.inventory().items()}
a = lists(sys.argv[1], sys.argv[2])
b = lists(sys.argv[3] + "/platforms/mac/Opera.xcodeproj/project.pbxproj", sys.argv[3])
ok = True
for k in a:
    same = a[k] == b[k]
    ok = ok and same
    print("%s: legacy %d, cmake %d, same membership and order: %s" % (k, len(a[k]), len(b[k]), same))
    gen = [x for x in b[k] if "/generated/g_message_" in x]
    print("  generated message sources in order: %s" % (gen == [x for x in a[k] if "/generated/g_message_" in x]))
sys.exit(0 if ok else 1)
EOF
cat "$ev/inventory-compare.txt"
record inventory_matches "$rc"

note "build commands against the legacy build"
rc=0; $py "$port/scripts/cmdlines.py" --legacy-log "$legacy_ev/legacy-build.log" --legacy-root "$legacy" \
  --cmake-log "$ev/$build_label/product-build.log" --snapshot "$ws/source" --workspace-build "$ws/build" \
  --output "$ev/cmdlines.json" > "$ev/cmdlines.txt" || rc=$?
head -20 "$ev/cmdlines.txt"
record command_lines_match "$rc"

note "DMG comparison (read-only mounts)"
mkdir -p "$ev/compare"
mnt=$(mktemp -d "${TMPDIR:-/tmp}/presto-dmg.XXXXXX")
$py "$port/scripts/compare_dmg.py" inventory --dmg "$legacy_dmg" --workdir "$mnt" --output "$ev/compare/legacy.json"
$py "$port/scripts/compare_dmg.py" inventory --dmg "$ws/packages/Opera-macos-arm64.dmg" --workdir "$mnt" --output "$ev/compare/cmake.json"
rm -rf "$mnt"
rc=0; $py "$port/scripts/compare_dmg.py" compare --legacy "$ev/compare/legacy.json" --cmake "$ev/compare/cmake.json" \
  --output "$ev/compare/dmg-compare.json" > "$ev/compare/dmg-compare.txt" || rc=$?
cat "$ev/compare/dmg-compare.txt"
record dmg_review_gate "$rc"

if [ "$smoke" -eq 1 ]; then
  note "launch smoke test from each DMG payload"
  mkdir -p "$ev/smoke"
  rc=0; $py "$port/scripts/smoke.py" --work "$ev/smoke" --output "$ev/smoke/smoke.json" \
    --product "legacy=$legacy_dmg" --product "cmake=$ws/packages/Opera-macos-arm64.dmg" || rc=$?
  record launch_smoke "$rc"
fi

note "no-op rebuild"
mkdir -p "$ev/noop"
rc=0; $py "$port/scripts/verify.py" noop --port "$port" --output "$ev/noop" || rc=$?
record noop_rebuild "$rc"

if [ -n "$edit" ]; then
  note "edit tests in the disposable workspace $edit"
  rc=0; $py "$port/scripts/verify.py" edits --port "$edit" --output "$ev/edits" || rc=$?
  record edit_tests "$rc"
  # The edit workspace's DMGs stay in its own out/; the verified DMG must be unchanged.
fi

note "candidate DMG unchanged since it was recorded"
rc=0; (cd "$ws/packages" && shasum -a 256 -c "$ev/candidate-dmg.sha256") || rc=$?
record candidate_dmg_unchanged "$rc"

cat "$ev/checks.txt"
exit "$status"
