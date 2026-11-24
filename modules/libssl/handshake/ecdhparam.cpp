/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2000-2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** ServerECDHParams (RFC 4492, section 5.4) for ECDHE key exchange.
*/

#include "core/pch.h"

#if defined(_NATIVE_SSL_SUPPORT_)

#include "modules/libssl/sslbase.h"
#include "modules/libssl/handshake/ecdhparam.h"

SSL_ServerECDHParams::SSL_ServerECDHParams()
{
	AddItem(curve_type);
	AddItem(named_curve);
	AddItem(ec_point);
}

BOOL SSL_ServerECDHParams::Valid(SSL_Alert *msg) const
{
	if(!LoadAndWritableList::Valid(msg))
		return FALSE;

	if(ec_point.GetLength() < 1)
	{
		if(msg != NULL)
			msg->Set(SSL_Fatal, SSL_Illegal_Parameter);
		return FALSE;
	}

	return TRUE;
}

// TEMPORARY DEBUG LOG for the ECDHE work (remove when ECDHE is verified): appends to %TEMP%\opera_ecdhe_trace.txt
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
void ecdhe_debug_logf(const char *fmt, ...)
{
	const char *tmp = getenv("TEMP");
	char text[256];
	char path[512];
	va_list ap;
	if (!tmp)
		return;
	va_start(ap, fmt);
	_vsnprintf(text, sizeof(text), fmt, ap);
	va_end(ap);
	text[sizeof(text) - 1] = 0;
	_snprintf(path, sizeof(path), "%s\\opera_ecdhe_trace.txt", tmp);
	FILE *f = fopen(path, "a");
	if (!f)
		return;
	fprintf(f, "%s\n", text);
	fclose(f);
}

#endif // _NATIVE_SSL_SUPPORT_
