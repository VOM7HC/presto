/* -*- Mode: c++; tab-width: 4; c-basic-offset: 4 -*-
 *
 * Copyright (C) 1995-2011 Opera Software AS.  All rights reserved.
 *
 * This file is part of the Opera web browser.
 * It may not be distributed under any circumstances.
 *
 * Allowed #if-ery: architecture identification.
 */
#ifndef POSIX_SYS_CHOICE_CHIPSET_H
#define POSIX_SYS_CHOICE_CHIPSET_H __FILE__
/** \file choice_chipset.h Disocver grungy details of architecture.
 *
 * Sets assorted \c SYSTEM_* defines related to the target architecture for
 * which we're compiling. Assumes that preprocessor symbols provided by the
 * compiler suffice.  If you need to over-ride any of these with a
 * \c \#undef/\#define in your \c system.h, please let the module owner know -
 * we may be able to work out a suitable symbol on which to do
 * <code>\#if</code>-ery.
 *
 * @note hardcore's operasetup.py uses its own preprocessor, which doesn't
 * define the symbols provided by the compiler.  If any feature, tweak or api
 * depends on any of the system settings defined here, the preprocessor symbols
 * that control these settings need to be exposed to hardcore's operasetup.py
 * script. Users of the make files in platforms/build can set
 * HARDCORE_CPP_COMPATIBILITY to YES: see
 * <a href="../../../build/documentation/project.html#HARDCORE_CPP_COMPATIBILITY">its
 * documentation</a>.
 */

/* Known 64-bit architectures: */
# if defined(__LP64__) || defined(_LP64)
#define SYSTEM_64BIT					YES
# else
#define SYSTEM_64BIT					NO
# endif

/* Architecture (for Carakan's JIT): x86-64 only. AArch64 uses the
 * interpreter until a native JIT backend is available. */
# if defined(__x86_64)
#define SYSTEM_ARCHITECTURE_IA32		YES
# else
#define SYSTEM_ARCHITECTURE_IA32		NO
# endif /* x86_64 */

/* Floating point format: */
#define SYSTEM_IEEE_DENORMALS 			YES
#define SYSTEM_NAN_ARITHMETIC_OK		YES

#define SYSTEM_QUIET_NAN_IS_ONE			YES

/* Use platforms/build/query/nandiscern.c to find out what to set. */
#define SYSTEM_NAN_EQUALS_EVERYTHING	NO /* the common case */

/* The POSIX implementations support unaligned access on AArch64. */
#define SYSTEM_RISC_ALIGNMENT			NO
#endif /* POSIX_SYS_CHOICE_CHIPSET_H */
