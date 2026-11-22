#!/usr/bin/env python
# -*- coding: iso-8859-1 -*-

import re
import sys
import os
import time
import util
from io import StringIO

def generate(sourceRoot, outputRoot):
    class File:
        def __init__(self, path, root=outputRoot):
            self.__path = os.path.join(root, *path.split("/"))
            self.__file = StringIO()
            self.__updated = False

        def __getattr__(self, name):
            return getattr(self.__file, name)

        def close(self):
            written = self.__file.getvalue()

            try: existing = open(self.__path).read()
            except: existing = None

            if written != existing:
                self.__updated = True
                util.makedirs(os.path.dirname(self.__path))
                open(self.__path, "w").write(written)

        def updated(self):
            return self.__updated

        def __str__(self):
            return self.__path

    atoms_txt_path = os.path.join(sourceRoot, "modules/dom/src/atoms.txt")

    opatom_h_path = "modules/dom/src/opatom.h"
    opatom_cpp_path = "modules/dom/src/opatom.cpp.inc"
    opatom_ot_path = "modules/dom/selftest/opatom.ot"

    errors = []
    warnings = []
    informational = []

    util.fileTracker.addInput(atoms_txt_path)
    atoms_txt = open(atoms_txt_path, "r")
    atoms = {}

    def addAtom(name, css_property, html_attribute, svg_attribute, condition):
        atom = atoms.get(name)
        if atom:
            errors.append("modules/dom/src/atoms.txt:%d: atom defined twice, previously defined at line %d" % (line_nr, atom['line_nr']))
        else:
            atoms[name] = dict(line_nr=line_nr, name=name, css_property=css_property, html_attribute=html_attribute, svg_attribute=svg_attribute, condition=condition)

    re_comment = re.compile(r"^\s*#.*$")
    re_condition = r"(?:{(.*)})?"
    re_simple_atom = re.compile(r"^\s*([a-zA-Z0-9_]+)\s*" + re_condition + "\s*$")
    re_complex_atom = re.compile(r"^\s*([a-zA-Z0-9_]+)\s*=\s\[(.*)\]\s*" + re_condition + "\s*$")

    line_nr = 0

    in_header = True
    atoms_txt_header = []

    for line in atoms_txt:
        line_nr += 1

        line = line.strip()

        if in_header:
            if line.startswith("#"):
                atoms_txt_header.append(line)
            else:
                in_header = False

        if not line: continue

        match = re_comment.match(line)
        if match:
            continue

        match = re_simple_atom.match(line)
        if match:
            condition = match.group(2)
            if condition:
                condition = condition.strip();
            addAtom(match.group(1), None, None, None, condition)
            continue

        def is_html(d):
            return d.startswith("ATTR_") or d.startswith("Markup::HA_")

        def is_svg(d):
            return d.startswith("SVG_SA_") or d.startswith("Markup::SVGA_")

        match = re_complex_atom.match(line)
        if match:
            data = match.group(2).split(",")
            css_property = [datum.strip() for datum in data if datum.strip().startswith("CSS_PROPERTY_")]
            html_attribute = [datum.strip() for datum in data if is_html(datum.strip())]
            svg_attribute = [datum.strip() for datum in data if is_svg(datum.strip())]
            unknown = [datum.strip() for datum in data if not datum.strip().startswith("CSS_PROPERTY_") and not is_html(datum.strip()) and not is_svg(datum.strip())]
            if css_property: css_property = css_property[0]
            else: css_property = None
            if html_attribute: html_attribute = html_attribute[0]
            else: html_attribute = None
            if svg_attribute: svg_attribute = svg_attribute[0]
            else: svg_attribute = None
            if unknown: errors.append("modules/dom/src/atoms.txt:%d: unknown token(s): %s" % (line_nr, ", ".join(unknown)))
            condition = match.group(3);
            if condition:
                condition = condition.strip();
            addAtom(match.group(1), css_property, html_attribute, svg_attribute, condition)
            continue

        errors.append("modules/dom/src/atoms.txt:%d: parse error" % line_nr)

    atoms_txt.close()

    atom_names = list(atoms.keys())
    atom_names.sort()

    if errors:
        print("Errors:", file=sys.stderr)
        for error in errors: print(error, file=sys.stderr)
        return 1

    if "--grep-for-uses" in sys.argv:
        for atom_name in atom_names:
            atom = atoms[atom_name]
            if not atom["css_property"]:
                result = os.system("grep -R OP_ATOM_%s `find modules/dom/src -name '*.cpp' -print` >/dev/null" % atom_name)
                if os.WIFEXITED(result) and os.WEXITSTATUS(result) == 1:
                    warnings.append("%s:%d: OP_ATOM_%s appears to be unused." % (atoms_txt_path, atom["line_nr"], atom_name))

    if warnings:
        print("Warnings:", file=sys.stderr)
        for warning in warnings: print(warning, file=sys.stderr)

    last_atom_name = None
    last_line_nr = 0
    reorder = False

    for atom_name in atom_names:
        if atoms[atom_name]["line_nr"] < last_line_nr:
            reorder = True
            break
        last_atom_name = atom_name
        last_line_nr = atoms[atom_name]["line_nr"]

    if reorder:
        print("""
WARNING: Reordering atoms in modules/dom/src/atoms.txt.

This file is tracked by Git!  You should commit the updated (reordered)
version of the file, or everyone will get this message when building.
""", file=sys.stderr)

        atoms_txt = open(atoms_txt_path, "w")

        for line in atoms_txt_header:
            print(line, file=atoms_txt)

        print(file=atoms_txt)

        for atom_name in atom_names:
            atom = atoms[atom_name]
            data = []
            condition = ""

            if atom["svg_attribute"]: data.append(atom["svg_attribute"])
            if atom["html_attribute"]: data.append(atom["html_attribute"])
            if atom["css_property"]: data.append(atom["css_property"])
            if atom["condition"]: condition = " {%s}" % atom["condition"]

            if data: print("%s = [%s]%s" % (atom_name, ", ".join(data), condition), file=atoms_txt)
            else: print("%s%s" % (atom_name, condition), file=atoms_txt)

        atoms_txt.close()

    opatom_h = File(opatom_h_path)

    print("/* -*- mode: c++; tab-width: 4; indent-tabs-mode: t; c-basic-offset: 4 -*- */", file=opatom_h)
    print(file=opatom_h)
    print("#ifndef DOM_OPATOM_H", file=opatom_h)
    print("#define DOM_OPATOM_H", file=opatom_h)
    print(file=opatom_h)
    print("#include \"modules/dom/src/domdefines.h\"", file=opatom_h)
    print(file=opatom_h)
    print("enum OpAtom", file=opatom_h)
    print("{", file=opatom_h)
    print("\tOP_ATOM_UNASSIGNED = -1,", file=opatom_h)
    print(file=opatom_h)

    re_exclude_from_format = re.compile(r"ifdef|ifndef|if|\(|\)|defined")
    re_whitespace = re.compile(r"\s+")

    def formatCondition(condition):
        condition = re_exclude_from_format.sub("", condition)
        condition = re_whitespace.sub(" ", condition)
        return condition.strip()

    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_h)
                last_condition = atom["condition"]

        print("\tOP_ATOM_%s," % atom_name, file=opatom_h)

        if atom["condition"]:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_h)
                last_condition = None

    print(file=opatom_h)
    print("\tOP_ATOM_ABSOLUTELY_LAST_ENUM", file=opatom_h)
    print("};", file=opatom_h)
    print(file=opatom_h)
    print("extern const unsigned g_DOM_atomData[OP_ATOM_ABSOLUTELY_LAST_ENUM];", file=opatom_h)
    print("extern const unsigned short g_DOM_SVG_atomData[OP_ATOM_ABSOLUTELY_LAST_ENUM];", file=opatom_h)
    print(file=opatom_h)
    print("OpAtom DOM_StringToAtom(const uni_char *string);", file=opatom_h)
    print("const char *DOM_AtomToString(OpAtom atom);", file=opatom_h)
    print(file=opatom_h)
    print("Markup::AttrType DOM_AtomToHtmlAttribute(OpAtom atom);", file=opatom_h)
    print("int DOM_AtomToCssProperty(OpAtom atom);", file=opatom_h)
    print("Markup::AttrType DOM_AtomToSvgAttribute(OpAtom atom);", file=opatom_h)
    print(file=opatom_h)
    print("#endif // DOM_OPATOM_H", file=opatom_h)

    opatom_h.close()

    opatom_cpp = File(opatom_cpp_path)

    print("/* -*- mode: c++; tab-width: 4; indent-tabs-mode: t; c-basic-offset: 4 -*- */", file=opatom_cpp)
    print(file=opatom_cpp)
    print("#ifdef DOM_NO_COMPLEX_GLOBALS", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_START() void DOM_atomNames_Init(DOM_GlobalData *global_data) { const char **names = global_data->atomNames;", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_ITEM(name) *names = name; ++names;", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_ITEM_LAST(name) *names = name;", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_END() }", file=opatom_cpp)
    print("#else // DOM_NO_COMPLEX_GLOBALS", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_START() const char *const g_DOM_atomNames[] = {", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_ITEM(name) name,", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_ITEM_LAST(name) name", file=opatom_cpp)
    print("# define DOM_ATOM_NAMES_END() };", file=opatom_cpp)
    print("#endif // DOM_NO_COMPLEX_GLOBALS", file=opatom_cpp)
    print(file=opatom_cpp)
    print("DOM_ATOM_NAMES_START()", file=opatom_cpp)

    last_atom_name = atom_names[-1]
    comma = ""
    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom_name == last_atom_name: comma = "_LAST"

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_cpp)
                last_condition = atom["condition"]

        print("\tDOM_ATOM_NAMES_ITEM%s(\"%s\")" % (comma, atom_name), file=opatom_cpp)

        if atom["condition"]:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_cpp)
                last_condition = None

    print("DOM_ATOM_NAMES_END()", file=opatom_cpp)
    print(file=opatom_cpp)
    print("const unsigned g_DOM_atomData[] =", file=opatom_cpp)
    print("{", file=opatom_cpp)

    comma = ","
    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom_name == last_atom_name: comma = ""

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_cpp)
                last_condition = atom["condition"]

        html_attribute = atom["html_attribute"]
        css_property = atom["css_property"]
        if html_attribute is None and css_property is None:
            print("\tUINT_MAX%s // %s" % (comma, atom_name), file=opatom_cpp)
        else:
            if html_attribute is None: html_attribute = "USHRT_MAX"
            if css_property is None: css_property = "USHRT_MAX"
            print("\tstatic_cast<unsigned>(%s << 16 | %s)%s // %s" % (html_attribute, css_property, comma, atom_name), file=opatom_cpp)

        if atom["condition"]:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_cpp)
                last_condition = None

    print("};", file=opatom_cpp)
    print(file=opatom_cpp)
    print("#ifdef SVG_DOM", file=opatom_cpp)
    print("const unsigned short g_DOM_SVG_atomData[] =", file=opatom_cpp)
    print("{", file=opatom_cpp)

    comma = ","
    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom_name == last_atom_name: comma = ""

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_cpp)
                last_condition = atom["condition"]

        svg_attribute = atom["svg_attribute"]
        if svg_attribute is None:
            print("\tUSHRT_MAX%s // %s" % (comma, atom_name), file=opatom_cpp)
        else:
            print("\t%s%s // %s" % (svg_attribute, comma, atom_name), file=opatom_cpp)

        if atom["condition"]:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_cpp)
                last_condition = None

    print("};", file=opatom_cpp)
    print(file=opatom_cpp)
    print("#endif // SVG_DOM", file=opatom_cpp)

    opatom_cpp.close()

    opatom_ot = File(opatom_ot_path)

    print("/* -*- mode: c++; tab-width: 4; indent-tabs-mode: t; c-basic-offset: 4 -*- */", file=opatom_ot)
    print(file=opatom_ot)
    print("group \"DOM.OpAtom.simple\";", file=opatom_ot)
    print(file=opatom_ot)
    print("include \"modules/dom/src/opatomdata.h\";", file=opatom_ot)
    print("include \"modules/util/tempbuf.h\";", file=opatom_ot)
    print("include \"modules/doc/frm_doc.h\";", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Sequenciality\")", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  /* If this test fails, chances are someone has modified the OpAtom", file=opatom_ot)
    print("     declaration manually and not updated this file correctly. */", file=opatom_ot)
    print(file=opatom_ot)
    print("  int index = -1;", file=opatom_ot)
    print(file=opatom_ot)
    print("  verify(OP_ATOM_UNASSIGNED == index++);", file=opatom_ot)

    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_ot)
                last_condition = atom["condition"]

        print("  verify(OP_ATOM_%s == index++);" % atom_names[index], file=opatom_ot)

        if atom["condition"]:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                last_condition = None

    print("  verify(OP_ATOM_ABSOLUTELY_LAST_ENUM == index);", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Atom to string conversion\")", file=opatom_ot)
    print("{", file=opatom_ot)

    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_ot)
                last_condition = atom["condition"]

        print("  verify(op_strcmp(DOM_AtomToString(OP_ATOM_%s), \"%s\") == 0);" % (atom_name, atom_name), file=opatom_ot)

        if atom["condition"] or last_condition:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                last_condition = None

    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"String to atom conversion\")", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  verify(DOM_StringToAtom(UNI_L(\"aaaaaa\")) == OP_ATOM_UNASSIGNED);", file=opatom_ot)

    last_condition = None

    for index in range(len(atom_names)):
        atom_name = atom_names[index]
        atom = atoms[atom_name]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_ot)
                last_condition = atom["condition"]

        print("  verify(DOM_StringToAtom(UNI_L(\"%s\")) == OP_ATOM_%s);" % (atom_name, atom_name), file=opatom_ot)
        print("  verify(DOM_StringToAtom(UNI_L(\"%sA\")) == OP_ATOM_UNASSIGNED);" % atom_name, file=opatom_ot)

        if atom["condition"] or last_condition:
            if index < len(atom_names) - 1:
                next_condition = atoms[atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                last_condition = None

    print("  verify(DOM_StringToAtom(UNI_L(\"zzzzzz\")) == OP_ATOM_UNASSIGNED);", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Atom to HTML attribute conversion\")", file=opatom_ot)
    print("{", file=opatom_ot)

    last_condition = None

    html_atom_names = [atom_name for atom_name in atom_names if atoms[atom_name]["html_attribute"]]

    for index in range(len(html_atom_names)):
        atom_name = html_atom_names[index]
        atom = atoms[atom_name]

        html_attribute = atoms[atom_name]["html_attribute"]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_ot)
                last_condition = atom["condition"]

        print("  verify(DOM_AtomToHtmlAttribute(OP_ATOM_%s) == %s || %s == USHRT_MAX);" % (atom_name, html_attribute, html_attribute), file=opatom_ot)

        if atom["condition"] or last_condition:
            if index < len(html_atom_names) - 1:
                next_condition = atoms[html_atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                last_condition = None

    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Atom to SVG attribute conversion\")", file=opatom_ot)
    print("\trequire SVG_SUPPORT;", file=opatom_ot)
    print("\trequire SVG_DOM;", file=opatom_ot)
    print("{", file=opatom_ot)

    last_condition = None

    svg_atom_names = [atom_name for atom_name in atom_names if atoms[atom_name]["svg_attribute"]]

    for index in range(len(svg_atom_names)):
        atom_name = svg_atom_names[index]
        atom = atoms[atom_name]

        svg_attribute = atoms[atom_name]["svg_attribute"]

        if atom["condition"]:
            if atom["condition"] != last_condition:
                print("#%s" % atom["condition"], file=opatom_ot)
                last_condition = atom["condition"]

        print("  verify(DOM_AtomToSvgAttribute(OP_ATOM_%s) == %s || %s == USHRT_MAX);" % (atom_name, svg_attribute, svg_attribute), file=opatom_ot)

        if atom["condition"] or last_condition:
            if index < len(svg_atom_names) - 1:
                next_condition = atoms[svg_atom_names[index + 1]]["condition"]
            else:
                next_condition = None
            if next_condition != atom["condition"]:
                print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                last_condition = None

    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Atom to CSS property conversion\")", file=opatom_ot)
    print("{", file=opatom_ot)

    last_condition = None

    css_atom_names = [atom_name for atom_name in atom_names if atoms[atom_name]["css_property"]]

    for index in range(len(css_atom_names)):
        atom_name = css_atom_names[index]
        atom = atoms[atom_name]

        css_property = atoms[atom_name]["css_property"]
        if css_property is not None:
            if atom["condition"]:
                if atom["condition"] != last_condition:
                    print("#%s" % atom["condition"], file=opatom_ot)
                    last_condition = atom["condition"]

            print("  verify(DOM_AtomToCssProperty(OP_ATOM_%s) == %s);" % (atom_name, css_property), file=opatom_ot)

            if atom["condition"] or last_condition:
                if index < len(css_atom_names) - 1:
                    next_condition = atoms[css_atom_names[index + 1]]["condition"]
                else:
                    next_condition = None
                if next_condition != atom["condition"]:
                    print("#endif // %s" % formatCondition(atom["condition"]), file=opatom_ot)
                    last_condition = None

    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("group \"DOM.OpAtom.complicated\";", file=opatom_ot)
    print("require init;", file=opatom_ot)
    print(file=opatom_ot)
    print("include \"modules/dom/src/domenvironmentimpl.h\";", file=opatom_ot)
    print("include \"modules/dom/src/domobj.h\";", file=opatom_ot)
    print(file=opatom_ot)
    print("global", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  class AtomsTester : public DOM_Object", file=opatom_ot)
    print("  {", file=opatom_ot)
    print("  private:", file=opatom_ot)
    print("    OpAtom expected, got;", file=opatom_ot)
    print("    BOOL result, called;", file=opatom_ot)
    print(file=opatom_ot)
    print("  public:", file=opatom_ot)
    print("    AtomsTester()", file=opatom_ot)
    print("      : expected(OP_ATOM_UNASSIGNED), got(OP_ATOM_UNASSIGNED), result(FALSE), called(FALSE)", file=opatom_ot)
    print("    {", file=opatom_ot)
    print("    }", file=opatom_ot)
    print(file=opatom_ot)
    print("    virtual ES_GetState GetIndex(int property_index, ES_Value *value, ES_Runtime *)", file=opatom_ot)
    print("    {", file=opatom_ot)
    print("      expected = (OpAtom) property_index;", file=opatom_ot)
    print("      DOMSetUndefined(value);", file=opatom_ot)
    print("      return GET_SUCCESS;", file=opatom_ot)
    print("    }", file=opatom_ot)
    print(file=opatom_ot)
    print("    virtual ES_GetState GetName(OpAtom property_name, ES_Value *value, ES_Runtime *)", file=opatom_ot)
    print("    {", file=opatom_ot)
    print("      result = (got = property_name) == expected;", file=opatom_ot)
    print("      called = TRUE;", file=opatom_ot)
    print("      DOMSetUndefined(value);", file=opatom_ot)
    print("      return GET_SUCCESS;", file=opatom_ot)
    print("    }", file=opatom_ot)
    print(file=opatom_ot)
    print("    virtual ES_PutState PutName(OpAtom property_name, ES_Value *, ES_Runtime *)", file=opatom_ot)
    print("    {", file=opatom_ot)
    print("      result = property_name == expected;", file=opatom_ot)
    print("      called = TRUE;", file=opatom_ot)
    print("      return PUT_SUCCESS;", file=opatom_ot)
    print("    }", file=opatom_ot)
    print(file=opatom_ot)
    print("    virtual int Call(ES_Object *, ES_Value *, int, ES_Value *return_value, ES_Runtime *)", file=opatom_ot)
    print("    {", file=opatom_ot)
    print("      if (result)", file=opatom_ot)
    print("        DOMSetBoolean(return_value, TRUE);", file=opatom_ot)
    print("      else", file=opatom_ot)
    print("      {", file=opatom_ot)
    print("        TempBuffer *buffer = GetEmptyTempBuf();", file=opatom_ot)
    print("        char expected_int[14]; /* ARRAY OK 2009-04-24 jl */", file=opatom_ot)
    print("        char got_int[14]; /* ARRAY OK 2009-04-24 jl */", file=opatom_ot)
    print("        const char *expected_string, *got_string;", file=opatom_ot)
    print(file=opatom_ot)
    print("        op_sprintf(expected_int, \"%d\", (int) expected);", file=opatom_ot)
    print("        op_sprintf(got_int, \"%d\", (int) got);", file=opatom_ot)
    print(file=opatom_ot)
    print("        expected_string = (expected > OP_ATOM_UNASSIGNED && expected < OP_ATOM_ABSOLUTELY_LAST_ENUM) ? DOM_AtomToString(expected) : \"<invalid>\";", file=opatom_ot)
    print("        got_string = (got > OP_ATOM_UNASSIGNED && got < OP_ATOM_ABSOLUTELY_LAST_ENUM) ? DOM_AtomToString(got) : \"<invalid>\";", file=opatom_ot)
    print(file=opatom_ot)
    print("        CALL_FAILED_IF_ERROR(buffer->Append(\"Expected \"));", file=opatom_ot)
    print("        CALL_FAILED_IF_ERROR(buffer->Append(expected_int));", file=opatom_ot)
    print("        CALL_FAILED_IF_ERROR(buffer->Append(\" (\"));", file=opatom_ot)
    print("        CALL_FAILED_IF_ERROR(buffer->Append(expected_string));", file=opatom_ot)
    print("        if (called)", file=opatom_ot)
    print("        {", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(\"), got \"));", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(got_int));", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(\" (\"));", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(got_string));", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(\")\"));", file=opatom_ot)
    print("        }", file=opatom_ot)
    print("        else", file=opatom_ot)
    print("          CALL_FAILED_IF_ERROR(buffer->Append(\"), got nothing\"));", file=opatom_ot)
    print(file=opatom_ot)
    print("        DOMSetString(return_value, buffer->GetStorage());", file=opatom_ot)
    print("      }", file=opatom_ot)
    print(file=opatom_ot)
    print("      result = FALSE;", file=opatom_ot)
    print("      called = FALSE;", file=opatom_ot)
    print(file=opatom_ot)
    print("      return ES_VALUE;", file=opatom_ot)
    print("    }", file=opatom_ot)
    print("  };", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("html \"\";", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Setup (c++)\")", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  verify(state.doc);", file=opatom_ot)
    print("  verify(state.doc->ConstructDOMEnvironment() == OpStatus::OK);", file=opatom_ot)
    print("  verify(state.doc->GetDOMEnvironment());", file=opatom_ot)
    print("  verify(state.doc->GetDOMEnvironment()->IsEnabled());", file=opatom_ot)
    print(file=opatom_ot)
    print("  DOM_Environment *env = state.doc->GetDOMEnvironment();", file=opatom_ot)
    print(file=opatom_ot)
    print("  DOM_Object *atomstester = OP_NEW(AtomsTester, ());", file=opatom_ot)
    print("  verify(atomstester != NULL);", file=opatom_ot)
    print("  verify(atomstester->SetFunctionRuntime(env->GetRuntime(), UNI_L(\"atomsTester\"), NULL, NULL) == OpStatus::OK);", file=opatom_ot)
    print("  verify(env->GetWindow()->Put(UNI_L(\"atomsTester\"), *atomstester) == OpStatus::OK);", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("language ecmascript;", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"Setup (ecmascript)\")", file=opatom_ot)
    print("  disabled;", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  atoms = [", file=opatom_ot)

    for atom_name in atom_names:
        print("    \"%s\"," % atom_name, file=opatom_ot)

    print("    null", file=opatom_ot)
    print("  ];", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"GetName conversion\")", file=opatom_ot)
    print("  disabled;", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  var index = 0;", file=opatom_ot)
    print("  while (atoms[index])", file=opatom_ot)
    print("  {", file=opatom_ot)
    print("    var x = atomsTester[index];", file=opatom_ot)
    print("    var y = atomsTester[atoms[index]];", file=opatom_ot)
    print("    var result = atomsTester();", file=opatom_ot)
    print("    if (result != true)", file=opatom_ot)
    print("      throw result;", file=opatom_ot)
    print("    ++index;", file=opatom_ot)
    print("  }", file=opatom_ot)
    print("}", file=opatom_ot)
    print(file=opatom_ot)
    print("test(\"PutName conversion\")", file=opatom_ot)
    print("  disabled;", file=opatom_ot)
    print("{", file=opatom_ot)
    print("  var index = 0;", file=opatom_ot)
    print("  while (atoms[index])", file=opatom_ot)
    print("  {", file=opatom_ot)
    print("    var x = atomsTester[index];", file=opatom_ot)
    print("    atomsTester[atoms[index]] = true;", file=opatom_ot)
    print("    var result = atomsTester();", file=opatom_ot)
    print("    if (result != true)", file=opatom_ot)
    print("      throw result;", file=opatom_ot)
    print("    ++index;", file=opatom_ot)
    print("  }", file=opatom_ot)
    print("}", file=opatom_ot)

    opatom_ot.close()

    if outputRoot == sourceRoot:
        util.updateModuleGenerated(os.path.join(sourceRoot, "modules", "dom"),
                                   ["src/opatom.h",
                                    "src/opatom.cpp.inc",
                                    "selftest/opatom.ot"])

    if reorder:
        return 1
    elif opatom_h.updated() or opatom_cpp.updated() or opatom_ot.updated():
        return 2
    else:
        return 0
