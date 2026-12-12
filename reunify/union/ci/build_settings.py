"""Compare generated inventories and the Release product's evaluated CMake settings."""
import importlib.util
import json
import os
import re
from pathlib import Path
from xml.etree import ElementTree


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


def static_msvc_sources(ws):
    """Read ordered Release items for the projects that standalone x64 declares directly."""
    inventory = {}
    for project in ("desktop_starter", "libvpx", "autoupdate_checker", "tinyxml"):
        tree = ElementTree.parse(ws / "build" / (project + ".vcxproj"))
        groups = {"SOURCES": [], "RESOURCES": [], "PCH_CREATE": [], "YASM": [], "MASM": []}
        for item in tree.findall(".//{*}ItemGroup/*[@Include]"):
            path = Path(item.attrib["Include"])
            if not path.is_relative_to(ws / "source"):
                continue
            kind = item.tag.rpartition("}")[2]
            name = '"' + path.relative_to(ws / "source").as_posix() + '"'
            if kind == "ClCompile":
                groups["SOURCES"].append(name)
                if item.findtext("{*}PrecompiledHeader") == "Create":
                    groups["PCH_CREATE"].append(name)
            elif kind == "ResourceCompile":
                groups["RESOURCES"].append(name)
            elif kind == "MASM":
                groups["MASM"].append(name)
            elif kind == "CustomBuild" and path.suffix == ".asm":
                groups["YASM"].append(name)
        for group, items in groups.items():
            if items or group not in ("MASM", "YASM"):
                inventory[f"PRESTO_{project.upper()}_{group}"] = items
    return inventory


def unix_settings(ws, target):
    build = ws / "build"
    # The Makefile dry run supplies these commands. In particular, the Mac
    # libvpx compilations are custom commands with no File API compile group.
    inventory = (build / "presto_setup/libvpx.cmake").read_text(encoding="utf-8")
    vpx = {}
    for name, body in re.findall(r"^set\((PRESTO_VPX_\w+)\n(.*?)^\)$", inventory, re.M | re.S):
        # libvpx_setup.py emits one CMake-quoted argument per line. Keep each
        # argument intact, including its embedded whitespace and escaping.
        arguments = [line.strip() for line in body.splitlines()]
        if arguments:
            vpx[name] = arguments
    if not vpx.get("PRESTO_VPX_C_SOURCES") or not vpx.get("PRESTO_VPX_MEMBERS"):
        raise ValueError(f"incomplete libvpx inventory in {build}")
    settings = {"libvpx_recipe": vpx}
    if target.startswith("linux_"):
        # Stage 1's Ninja command parser extracts PCH flags and link object
        # order, neither of which appears in the CMake File API codemodel.
        script = Path(__file__).resolve().parents[2] / target / "scripts/cmdlines.py"
        spec = importlib.util.spec_from_file_location("linux_cmdlines", script)
        parser = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(parser)
        _, pchs, links, _ = parser.parse_cmake(str(build), str(ws / "source"), None)
        if not pchs or set(links) != set(parser.IDENT_TO_BINARY.values()):
            raise ValueError(f"incomplete product PCH or link commands in {build}")
        settings["ninja_pch"] = pchs
        settings["ninja_links"] = links
    return settings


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
    if target.startswith(("linux_", "mac_")):
        settings.update(unix_settings(ws, target))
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
        project_xml = ElementTree.parse(build / "Opera.vcxproj")
        settings["windows_toolchain"] = {}
        for key in ("WindowsTargetPlatformVersion", "PlatformToolset", "PreferredToolArchitecture"):
            values = sorted({item.text for item in project_xml.findall(".//{*}" + key) if item.text})
            if not values:
                raise RuntimeError(f"{key} absent from {build / 'Opera.vcxproj'}")
            settings["windows_toolchain"][key] = values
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
    if target == "windows_x64" and "PRESTO_DESKTOP_STARTER_SOURCES" not in declarations:
        declarations.update(static_msvc_sources(ws))
    if not declarations:
        raise RuntimeError(f"empty source inventory in {build}")
    return {"inventory": declarations, "settings": normalized(settings),
            "toolchains": read(index["reply"]["toolchains-v1"])["toolchains"],
            "cmake": index["cmake"]}
