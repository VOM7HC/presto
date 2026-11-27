
class GCC(default.GCC):

    def codeFlags(self):
        flags = super(GCC, self).codeFlags
        # Keep the legacy x86 build explicitly 64-bit. GCC selects the native
        # AArch64 ABI without an architecture flag.
        if config.targetPlatform.architecture == 'x86_64':
            flags += ['-m64']
        return flags
