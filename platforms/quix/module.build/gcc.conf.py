
class GCC(default.GCC):

    def codeFlags(self):
        # Linux is 64-bit only: pin the x86-64 ABI so no 32-bit code is ever built.
        return super(GCC, self).codeFlags + ['-m64']
