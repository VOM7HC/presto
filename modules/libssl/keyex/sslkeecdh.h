/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2000-2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** ECDHE_RSA key exchange (RFC 4492) on the named curve secp256r1.
*/

#ifndef _SSL_KEECDH_H_
#define _SSL_KEECDH_H_

#if defined _NATIVE_SSL_SUPPORT_

#include "modules/libssl/keyex/sslkeyex.h"

class SSL_ECDHE_KeyExchange : public SSL_KeyExchange
{
protected:
	struct ecdhe_kea_flags {
		SSL_SignatureAlgorithm signertype;
	} flags;

	// EC_GROUP * and EC_POINT * (the server's ephemeral public key), kept opaque so that
	// the libssl headers do not need the OpenSSL types. Set by SetupServerKeys().
	void *ecdhe_group;
	void *ecdhe_peer;

private:
	virtual int SetupServerCertificateCiphers();
	virtual int SetupServerKeys(SSL_Server_Key_Exchange_st *serverkeys);
	void InitFlags();

public:
	SSL_ECDHE_KeyExchange(SSL_SignatureAlgorithm signertype);
	virtual ~SSL_ECDHE_KeyExchange();

	virtual void PreparePremaster();
	virtual SSL_KeyExchangeAlgorithm GetKeyExhangeAlgorithm();
};

#endif // _NATIVE_SSL_SUPPORT_
#endif // _SSL_KEECDH_H_
