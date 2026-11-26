
@option('--with-plugins', 'Compile operapluginwrapper.')
def withPlugins():
    return True

def defines(binary='opera'):
    defines = default.defines
    if binary.startswith('operapluginwrapper-'):
        defines['PLUGIN_WRAPPER'] = None
    return defines

def libraries(binary='opera'):
    libs = default.libraries
    if binary.startswith('operapluginwrapper-'):
        libs += map(util.PkgConfig, ['x11'])
        libs += [util.PkgConfig('gtk+-2.0', link=False)]
        libs += map(util.StandardLibrary, ['pthread', 'rt'])
        if config.targetPlatform.isLinux: # dlopen/dlsym/dlclose are in libc
            libs += [util.StandardLibrary('dl')]
    return libs
