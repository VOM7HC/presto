/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: t; c-basic-offset: 4 -*-
 *
 * Copyright (C) 2012 Opera Software ASA.  All rights reserved.
 *
 * This file is part of the Opera web browser.
 * It may not be distributed under any circumstances.
 */

#ifndef POSIX_MUTEX_COMPAT_H
#define POSIX_MUTEX_COMPAT_H

#  ifdef _DEBUG // independent of OP_ASSERT
#undef PTHREAD_MUTEX_NORMAL
#define PTHREAD_MUTEX_NORMAL PTHREAD_MUTEX_ERRORCHECK
#  endif

#endif // POSIX_MUTEX_COMPAT_H
