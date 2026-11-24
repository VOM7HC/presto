
class GCC(default.GCC):

    def codeFlags(self):
        # 64-bit only: use the default code generation flags (-march=x86-64)
        return super(GCC, self).codeFlags
