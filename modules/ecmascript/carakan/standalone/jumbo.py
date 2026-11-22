import sys
import os.path
import io

per_path = {}

for source in sys.argv[1:]:
    path = os.path.dirname(source)
    per_path.setdefault(path, []).append(source)

for path, sources in list(per_path.items()):
    if not os.path.isdir(path):
        os.makedirs(path)

    jumbo_cpp_path = os.path.join(path, "es_jumbo.cpp")
    jumbo_cpp = io.StringIO()

    print('#include "core/pch.h"', file=jumbo_cpp)

    for source in sources:
        print('#include "%s"' % source, file=jumbo_cpp)

    if not os.path.isfile(jumbo_cpp_path) or jumbo_cpp.getvalue() != open(jumbo_cpp_path).read():
        open(jumbo_cpp_path, "w").write(jumbo_cpp.getvalue())

    print(jumbo_cpp_path)
