/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: t; c-basic-offset: 4 -*-
 *
 * Copyright (C) 1995-2008 Opera Software AS.  All rights reserved.
 *
 * This file is part of the Opera web browser.	It may not be distributed
 * under any circumstances.
 */

#include "core/pch.h"
#include "platforms/mac/pi/MacOpAutoUpdatePI.h"
#include "platforms/mac/util/systemcapabilities.h"
#include "adjunct/autoupdate/autoupdater.h"
#include <sys/sysctl.h>

#ifdef AUTO_UPDATE_SUPPORT

OpAutoUpdatePI* OpAutoUpdatePI::Create()
{
	return OP_NEW(MacOpAutoUpdatePI, ());
}

OP_STATUS MacOpAutoUpdatePI::GetOSName(OpString& os)
{
	// This must match the download page i.e. http://www.opera.com/download/index.dml?custom=yes
	return os.Set(UNI_L("MacOS"));
}

OP_STATUS MacOpAutoUpdatePI::GetOSVersion(OpString& version)
{
	int major, minor, bugfix;
	GetDetailedOSVersion(major, minor, bugfix);
	version.Empty();
	return version.AppendFormat(UNI_L("%d.%d.%d"), major, minor, bugfix);
}

OP_STATUS MacOpAutoUpdatePI::GetArchitecture(OpString& arch)
{
	// 64-bit only: the 32-bit (i386) update path was removed.
#if defined(__arm64__) || defined(__aarch64__)
	return arch.Set(UNI_L("arm64"));
#else
	return arch.Set(UNI_L("amd64"));
#endif
}

OP_STATUS MacOpAutoUpdatePI::GetPackageType(OpString& package)
{
	return package.Set("");
}

OP_STATUS MacOpAutoUpdatePI::GetGccVersion(OpString& gcc)
{
	return gcc.Set("");
}

OP_STATUS MacOpAutoUpdatePI::GetQTVersion(OpString& qt)
{
	return qt.Set("");
}

#endif // AUTO_UPDATE_SUPPORT
