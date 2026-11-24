/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2000-2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** ServerECDHParams (RFC 4492, section 5.4) for ECDHE key exchange.
*/

#ifndef LIBSSL_ECDHPARAM_H
#define LIBSSL_ECDHPARAM_H

#if defined _NATIVE_SSL_SUPPORT_

#include "modules/datastream/fl_tint.h"

/**
 * struct {
 *     ECCurveType curve_type;      // 3 = named_curve
 *     NamedCurve named_curve;      // 23 = secp256r1
 *     ECPoint public;              // opaque<1..2^8-1>, uncompressed point
 * } ServerECDHParams;
 */
class SSL_ServerECDHParams : public SSL_Handshake_Message_Base
{
private:
	DataStream_IntegralType<uint8, 1>	curve_type;
	DataStream_IntegralType<uint16, 2>	named_curve;
	SSL_varvector8						ec_point;

public:
	SSL_ServerECDHParams();

	virtual BOOL Valid(SSL_Alert *msg=NULL) const;

	uint8 GetCurveType() const { return curve_type; }
	uint16 GetNamedCurve() const { return named_curve; }
	const SSL_varvector8 &GetPoint() const { return ec_point; }

#ifdef _DATASTREAM_DEBUG_
protected:
	virtual const char *Debug_ClassName(){return "SSL_ServerECDHParams";}
#endif
};

// TEMPORARY DEBUG LOG for the ECDHE work (remove when ECDHE is verified)
void ecdhe_debug_logf(const char *fmt, ...);

#endif // _NATIVE_SSL_SUPPORT_

#endif // LIBSSL_ECDHPARAM_H
