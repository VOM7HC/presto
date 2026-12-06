"""Compare generated inventories and the Release product's evaluated CMake settings."""
import importlib.util
import json
import os
import re
from pathlib import Path


def request_model(build):
    query = build / ".cmake/api/v1/query"
    query.mkdir(parents=True, exist_ok=True)
    for kind in ("codemodel-v2", "toolchains-v1"):
        (query / kind).touch()


def normalize(text, roots):
    for root, name in roots:
        for path in {str(root), root.as_posix()}:
            text = re.sub(re.escape(path), lambda _: name, text,
                          flags=re.IGNORECASE if os.name == "nt" else 0)
    return text


def remove_backtraces(value):
    if isinstance(value, dict):
        return {k: remove_backtraces(v) for k, v in value.items() if k != "backtrace"}
    if isinstance(value, list):
        return [remove_backtraces(v) for v in value]
    return value


def collect(ws, port, target, run):
    build = ws / "build"
    product = build / "product" if target.startswith("mac_") else build
    reply = product / ".cmake/api/v1/reply"
    index = json.loads(max(reply.glob("index-*.json")).read_text())
    def read(entry):
        return json.loads((reply / entry["jsonFile"]).read_text())
    model = read(index["reply"]["codemodel-v2"])
    source = Path(model["paths"]["source"])
    roots = [(ws, "<workspace>"), (port, "<port>")]
    def norm(s):
        return normalize(s, roots)
    cfg, = [c for c in model["configurations"] if c["name"] == "Release"]
    settings = {}
    for ref in cfg["targets"]:
        t = read(ref)
        if t["type"] not in {"STATIC_LIBRARY", "SHARED_LIBRARY", "MODULE_LIBRARY", "EXECUTABLE", "OBJECT_LIBRARY"}:
            continue
        groups = []
        for group in t.get("compileGroups", []):
            group = dict(group)
            sources = [t["sources"][i]["path"] for i in group.pop("sourceIndexes")]
            group["sources"] = [norm(os.path.abspath(source / path)) for path in sources]
            groups.append(remove_backtraces(group))
        settings[t["name"]] = {"type": t["type"], "compileGroups": groups,
                               "link": remove_backtraces(t.get("link", t.get("archive", {})))}
    if not settings or not any(g["sources"] for t in settings.values() for g in t["compileGroups"]):
        raise RuntimeError(f"missing compiled product sources in {product}")
    if target.startswith("mac_"):
        project, = product.glob("*.xcodeproj")
        for name in ("OperaFramework", "OperaApp", "PluginWrapper64", "Update"):
            raw = run(["xcodebuild", "-project", project, "-configuration", "Release", "-target", name,
                       "-showBuildSettings"], capture=True)
            values = dict(re.findall(r"^    (\w+) = (.*)$", raw, flags=re.M))
            if not values.get("ARCHS"):
                raise RuntimeError(f"xcodebuild reported no architecture for {name}")
            settings[name]["xcode"] = values
    if target.startswith("windows"):
        # Include the actual MSBuild CL, RC, librarian and linker command lines.
        standalone = Path(__file__).resolve().parents[2] / target
        spec = importlib.util.spec_from_file_location("cmdlines", standalone / "scripts/cmdlines.py")
        parser = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(parser)
        def project(log):
            directory = log.parent.parent.parent
            return directory.name[:-4] if directory.name.endswith(".dir") else None
        def normalizer(name):
            intermediates = [str(build / (name + ".dir") / "Release")]
            binaries = [str(build / d) for d in ("bin/Release", "Release", "autoupdate_lib/Release")]
            return parser.Normalizer([str(ws / "source")], intermediates, binaries, str(build),
                                     [(str(build), "<BUILD>")])
        commands = parser.collect(build, normalizer, project)
        if not {"CL", "Link", "Lib", "RC"} <= {k[1] for k in commands}:
            raise RuntimeError(f"missing product MSBuild tracking logs in {build}")
        settings["msbuild_commands"] = {"|".join(key): args for key, args in commands.items()}
    inventory = norm((build / "presto_setup/inventory.cmake").read_text(encoding="utf-8"))
    # Replace paths before JSON encoding, which escapes Windows separators.
    def normalized(value):
        if isinstance(value, str):
            return norm(value)
        if isinstance(value, list):
            return [normalized(v) for v in value]
        if isinstance(value, dict):
            return {k: normalized(v) for k, v in value.items()}
        return value
    # Compare ordered values. Comments identify the implementation which generated them.
    declarations = {k: v.split() for k, v in re.findall(r"^set\((\w+)[ \n]*(.*?)\)\s*$",
                                                       inventory, flags=re.M | re.S)}
    if not declarations:
        raise RuntimeError(f"empty source inventory in {build}")
    return {"inventory": declarations, "settings": normalized(settings),
            "toolchains": read(index["reply"]["toolchains-v1"])["toolchains"],
            "cmake": index["cmake"]}
