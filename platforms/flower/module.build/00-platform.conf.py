
import sys
import platform as pythonPlatform

def hostPlatform():
    return config.AutoPlatform()

def targetPlatform():
    return config.hostPlatform

class AutoPlatform(object):

    def architecture(self):
        machine = pythonPlatform.machine().lower()
        if machine in ('x86_64', 'amd64'):
            return 'x86_64'
        if machine in ('aarch64', 'arm64'):
            return 'aarch64'
        assert False, 'Unsupported Linux architecture: {0}'.format(machine)

    def wordsize(self):
        bytes = len(format(sys.maxsize, 'x')) // 2
        assert bytes == 8, 'Opera on Linux supports 64-bit architectures only'
        return bytes * 8

    def bigendian(self):
        return sys.byteorder == 'big'

    def preprocessor(self):
        return config.GCC('preprocessor')

    def compiler(self, lang='c++'):
        if lang in ('c++', 'c', 'assembler-with-cpp'):
            return config.GCC('compiler')
        else:
            assert False, "No compiler configured for language {lang}".format(lang=lang)

    def linker(self):
        return config.GCC('linker')

    def gmake(self):
        return 'make' if sys.platform.startswith('linux') else 'gmake'

    def gmakeFlags(self):
        flags = []
        jobs = config.processQuota
        if jobs > 1:
            flags += ['-j', str(jobs)]
        if not config.failEarly:
            flags += ['-k']
        return flags
