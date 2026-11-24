/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** AES-128-GCM bulk cipher for the TLS 1.2 AEAD cipher suites (RFC 5288).
*/

#ifndef LIBSSL_SSLAESGCM_H
#define LIBSSL_SSLAESGCM_H

#if defined(_NATIVE_SSL_SUPPORT_) && defined(_SSL_USE_OPENSSL_)

#include "modules/libopeay/openssl/aes.h"
#include "modules/libssl/methods/sslcipher.h"

/**
 * AES-128-GCM (TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256).
 *
 * The bundled OpenSSL has no GCM mode, so GHASH and CTR are implemented here on top of
 * AES_encrypt. Records are protected through the AEAD interface (SSL_Cipher::IsAEAD): the
 * record layer in protocol/sslenc.cpp builds the additional data and the fragment layout,
 * the streaming Encrypt/Decrypt interface is not used for this suite.
 */
class SSL_AES_GCM_Cipher : public SSL_GeneralCipher
{
private:
	AES_KEY key_schedule;
	BOOL key_loaded;
	uint64 hash_hi;       // GHASH subkey H = AES_K(0^128), big-endian halves
	uint64 hash_lo;
	byte implicit_iv[4];  // salt from the key block (client_write_IV / server_write_IV)

public:
	SSL_AES_GCM_Cipher();
	virtual ~SSL_AES_GCM_Cipher();

	virtual BOOL IsAEAD() const { return TRUE; }
	virtual BOOL AEADEncrypt(const byte *aad, uint32 aad_len, const byte *explicit_nonce,
		const byte *plain, uint32 len, byte *cipher_out, byte *tag_out);
	virtual BOOL AEADDecrypt(const byte *aad, uint32 aad_len, const byte *explicit_nonce,
		const byte *cipher_in, uint32 len, const byte *tag_in, byte *plain_out);

	virtual void InitEncrypt();
	virtual byte *Encrypt(const byte *source, uint32 len, byte *target, uint32 &len1, uint32 bufferlen);
	virtual byte *FinishEncrypt(byte *target, uint32 &len1, uint32 bufferlen);

	virtual void InitDecrypt();
	virtual byte *Decrypt(const byte *source, uint32 len, byte *target, uint32 &len1, uint32 bufferlen);
	virtual byte *FinishDecrypt(byte *target, uint32 &len1, uint32 bufferlen);

	virtual void SetCipherDirection(SSL_CipherDirection dir);
	virtual const byte *LoadKey(const byte *source);
	virtual const byte *LoadIV(const byte *source);
	virtual void BytesToKey(SSL_HashAlgorithmType mdtype, const SSL_varvector32 &string,
		const SSL_varvector32 &salt, int count);
};

#endif // _NATIVE_SSL_SUPPORT_ && _SSL_USE_OPENSSL_
#endif // LIBSSL_SSLAESGCM_H
