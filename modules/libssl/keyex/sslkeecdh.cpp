/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2000-2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** ECDHE_RSA key exchange (RFC 4492) on the named curve secp256r1.
*/

#include "core/pch.h"

#if defined(_NATIVE_SSL_SUPPORT_)

#include "modules/libssl/sslbase.h"
#include "modules/libssl/keyex/sslkeecdh.h"
#include "modules/libssl/methods/sslpubkey.h"
#include "modules/libssl/certs/certhandler.h"
#include "modules/libssl/handshake/ecdhparam.h"
#include "modules/libssl/handshake/keyex_server.h"

#include "modules/libopeay/openssl/ec.h"
#include "modules/libopeay/openssl/ecdh.h"
#include "modules/libopeay/openssl/objects.h"

// ECCurveType named_curve (RFC 4492, 5.1.1)
#define SSL_ECDHE_CURVE_TYPE_NAMED	3
// NamedCurve secp256r1 (RFC 4492, 5.1.1); the only curve in supported_groups
#define SSL_ECDHE_CURVE_P256		0x0017

SSL_ECDHE_KeyExchange::SSL_ECDHE_KeyExchange(SSL_SignatureAlgorithm signertype)
	: ecdhe_group(NULL), ecdhe_peer(NULL)
{
	InitFlags();
	flags.signertype = signertype;
}

void SSL_ECDHE_KeyExchange::InitFlags()
{
	receive_certificate = Handshake_Expected;
	receive_server_keys = Handshake_Expected;
	receive_certificate_request = Handshake_Expected;
}

SSL_ECDHE_KeyExchange::~SSL_ECDHE_KeyExchange()
{
	if (ecdhe_peer != NULL)
		EC_POINT_free(static_cast<EC_POINT *>(ecdhe_peer));
	if (ecdhe_group != NULL)
		EC_GROUP_free(static_cast<EC_GROUP *>(ecdhe_group));
}

int SSL_ECDHE_KeyExchange::SetupServerCertificateCiphers()
{
	SSL_CipherSpec *cipherspec;
	SSL_PublicKeyCipher * OP_MEMORY_VAR SignCipher;
	SSL_CertificateHandler *certs;

	cipherspec = AccessCipher(FALSE);
	if(cipherspec == NULL)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return 1;
	}

	SignCipher = cipherspec->SignCipherMethod;
	if(SignCipher != NULL)
	{
		OP_DELETE(SignCipher);
		cipherspec->SignCipherMethod = NULL;
	}

	certs = AccessServerCertificateHandler();
	if(certs == NULL)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return 1;
	}

	// ECDHE_RSA: the ephemeral key is signed with the RSA key of the server certificate
	if(certs->CertificateType(0) != SSL_rsa_sign)
	{
		RaiseAlert(SSL_Fatal, SSL_Illegal_Parameter);
		return 1;
	}

	SignCipher = certs->GetCipher(0);
	if(SignCipher == NULL)
	{
		RaiseAlert(SSL_Internal, SSL_Allocation_Failure);
		return 1;
	}
	if(SignCipher->CipherID() != SignAlgToCipher(flags.signertype))
	{
		OP_DELETE(SignCipher);
		RaiseAlert(SSL_Fatal, SSL_Illegal_Parameter);
		return 1;
	}

	SetSigAlgorithm(flags.signertype);

	cipherspec->SignCipherMethod = SignCipher;
	SignCipher->ForwardTo(this);
	ecdhe_debug_logf("ECDHE: RSA signature cipher installed, sigalg=%d", (int) flags.signertype);
	return 0;
}

int SSL_ECDHE_KeyExchange::SetupServerKeys(SSL_Server_Key_Exchange_st *serverkeys)
{
	const SSL_ServerECDHParams *params;
	EC_GROUP *group;
	EC_POINT *peer;

	if(!serverkeys)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return 1;
	}

	params = serverkeys->GetECParams();
	if(params == NULL)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return 1;
	}

	if(params->GetCurveType() != SSL_ECDHE_CURVE_TYPE_NAMED || params->GetNamedCurve() != SSL_ECDHE_CURVE_P256)
	{
		// Only secp256r1 is offered in supported_groups, so anything else is not negotiated
		RaiseAlert(SSL_Fatal, SSL_Handshake_Failure);
		return 1;
	}

	const SSL_varvector8 &point = params->GetPoint();

	group = EC_GROUP_new_by_curve_name(NID_X9_62_prime256v1);
	if(group == NULL)
	{
		RaiseAlert(SSL_Internal, SSL_Allocation_Failure);
		return 1;
	}

	peer = EC_POINT_new(group);
	if(peer == NULL || !EC_POINT_oct2point(group, peer, point.GetDirect(), point.GetLength(), NULL))
	{
		if(peer != NULL)
			EC_POINT_free(peer);
		EC_GROUP_free(group);
		RaiseAlert(SSL_Fatal, SSL_Illegal_Parameter);
		return 1;
	}

	if(ecdhe_peer != NULL)
		EC_POINT_free(static_cast<EC_POINT *>(ecdhe_peer));
	if(ecdhe_group != NULL)
		EC_GROUP_free(static_cast<EC_GROUP *>(ecdhe_group));
	ecdhe_group = group;
	ecdhe_peer = peer;
	ecdhe_debug_logf("ECDHE: server point decoded, len=%u first=%02x", (unsigned) point.GetLength(), (unsigned) (point.GetLength() ? point.GetDirect()[0] : 0));

	return 0;
}

void SSL_ECDHE_KeyExchange::PreparePremaster()
{
	ecdhe_debug_logf("PreparePremaster entry: receive_server_keys=%d group=%p peer=%p", (int) receive_server_keys, ecdhe_group, ecdhe_peer);
	EC_GROUP *group = static_cast<EC_GROUP *>(ecdhe_group);
	EC_POINT *peer = static_cast<EC_POINT *>(ecdhe_peer);
	EC_KEY *key;
	size_t point_len;
	size_t field_len;
	int secret_len;

	if(receive_server_keys != Handshake_Received || group == NULL || peer == NULL)
	{
		RaiseAlert(SSL_Fatal, SSL_Handshake_Failure);
		return;
	}

	key = EC_KEY_new();
	if(key == NULL || !EC_KEY_set_group(key, group) || !EC_KEY_generate_key(key))
	{
		if(key != NULL)
			EC_KEY_free(key);
		RaiseAlert(SSL_Internal, SSL_Allocation_Failure);
		return;
	}

	// ClientECDiffieHellmanPublic: our public point, uncompressed; the message adds the 1-byte length
	point_len = EC_POINT_point2oct(group, EC_KEY_get0_public_key(key), POINT_CONVERSION_UNCOMPRESSED, NULL, 0, NULL);
	if(point_len == 0 || point_len > 255)
	{
		EC_KEY_free(key);
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return;
	}
	pre_master_secret_encrypted.Resize((uint32) point_len);
	if(EC_POINT_point2oct(group, EC_KEY_get0_public_key(key), POINT_CONVERSION_UNCOMPRESSED, pre_master_secret_encrypted.GetDirect(), point_len, NULL) != point_len)
	{
		EC_KEY_free(key);
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return;
	}

	// The premaster secret is the x coordinate of the shared point (RFC 4492, 5.10)
	field_len = (EC_GROUP_get_degree(group) + 7) / 8;
	pre_master_secret.Resize((uint32) field_len);
	secret_len = ECDH_compute_key(pre_master_secret.GetDirect(), field_len, peer, key, NULL);
	EC_KEY_free(key);
	if(secret_len <= 0 || (size_t) secret_len != field_len)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return;
	}

	ecdhe_debug_logf("ECDHE: premaster computed, point len=%u secret len=%u", (unsigned) point_len, (unsigned) field_len);
	AccessConnectionState()->DetermineSecurityStrength(NULL);
}

SSL_KeyExchangeAlgorithm SSL_ECDHE_KeyExchange::GetKeyExhangeAlgorithm()
{
	return SSL_Ephemeral_Elliptic_Curve_KEA;
}

#endif // _NATIVE_SSL_SUPPORT_
