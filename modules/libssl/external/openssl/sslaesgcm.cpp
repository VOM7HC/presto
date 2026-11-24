/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4 -*-
**
** Copyright (C) 2012 Opera Software AS.  All rights reserved.
**
** This file is part of the Opera web browser.  It may not be distributed
** under any circumstances.
**
** AES-128-GCM (RFC 5288, NIST SP 800-38D) on top of the bundled AES block cipher.
*/

#include "core/pch.h"

#if defined(_NATIVE_SSL_SUPPORT_) && defined(_SSL_USE_OPENSSL_)

#include "modules/libssl/sslbase.h"
#include "modules/libssl/external/openssl/sslaesgcm.h"

// Multiplication in GF(2^128) (NIST SP 800-38D, algorithm 1). Operands are big-endian
// 128-bit values: the hi word holds bytes 0-7 and the lo word holds bytes 8-15.
static void GCM_GFMult(uint64 xh, uint64 xl, uint64 yh, uint64 yl, uint64 &zh, uint64 &zl)
{
	uint64 rh = 0, rl = 0;
	uint64 vh = yh, vl = yl;

	for(int i = 0; i < 128; i++)
	{
		uint64 bit = (i < 64) ? ((xh >> (63 - i)) & 1) : ((xl >> (127 - i)) & 1);
		if(bit)
		{
			rh ^= vh;
			rl ^= vl;
		}

		uint64 lsb = vl & 1;
		vl = (vl >> 1) | (vh << 63);
		vh >>= 1;
		if(lsb)
			vh ^= (uint64) 0xE1 << 56;  // R = 11100001 || 0^120
	}

	zh = rh;
	zl = rl;
}

static uint64 GCM_LoadBE64(const byte *p)
{
	uint64 v = 0;
	for(int i = 0; i < 8; i++)
		v = (v << 8) | p[i];
	return v;
}

static void GCM_StoreBE64(uint64 v, byte *p)
{
	for(int i = 7; i >= 0; i--)
	{
		p[i] = (byte) (v & 0xFF);
		v >>= 8;
	}
}

// GHASH update: each block is XORed into the state and multiplied by H; a partial block is zero padded.
static void GCM_GHASH(uint64 &yh, uint64 &yl, uint64 hh, uint64 hl, const byte *data, uint32 len)
{
	while(len > 0)
	{
		byte block[16];
		uint32 n = len < 16 ? len : 16;

		op_memset(block, 0, sizeof(block));
		op_memcpy(block, data, n);

		uint64 xh = yh ^ GCM_LoadBE64(block);
		uint64 xl = yl ^ GCM_LoadBE64(block + 8);
		GCM_GFMult(xh, xl, hh, hl, yh, yl);

		data += n;
		len -= n;
	}
}

// GCTR: keystream block i is AES_K(salt || explicit nonce || counter) with the counter starting at 2
// (the pre-counter block J0 uses counter 1 and is reserved for the tag).
static void GCM_Crypt(const AES_KEY *key, const byte *salt, const byte *nonce, const byte *in, uint32 len, byte *out)
{
	byte counter[16];
	byte keystream[16];
	uint32 ctr = 2;

	op_memcpy(counter, salt, 4);
	op_memcpy(counter + 4, nonce, 8);

	while(len > 0)
	{
		counter[12] = (byte) (ctr >> 24);
		counter[13] = (byte) (ctr >> 16);
		counter[14] = (byte) (ctr >> 8);
		counter[15] = (byte) ctr;
		AES_encrypt(counter, keystream, key);

		uint32 n = len < 16 ? len : 16;
		for(uint32 j = 0; j < n; j++)
			out[j] = in[j] ^ keystream[j];

		in += n;
		out += n;
		len -= n;
		ctr++;
	}

	op_memset(keystream, 0, sizeof(keystream));
}

// Authentication tag: AES_K(J0) XOR GHASH_H(AAD, ciphertext, lengths)
static void GCM_Tag(const AES_KEY *key, const byte *salt, const byte *nonce, uint64 hh, uint64 hl,
	const byte *aad, uint32 aad_len, const byte *cipher, uint32 cipher_len, byte *tag)
{
	uint64 yh = 0, yl = 0;
	byte j0[16];
	byte ej0[16];
	byte s[16];

	GCM_GHASH(yh, yl, hh, hl, aad, aad_len);
	GCM_GHASH(yh, yl, hh, hl, cipher, cipher_len);

	// Final block: bit lengths of the AAD and of the ciphertext
	yh ^= (uint64) aad_len * 8;
	yl ^= (uint64) cipher_len * 8;
	GCM_GFMult(yh, yl, hh, hl, yh, yl);

	op_memcpy(j0, salt, 4);
	op_memcpy(j0 + 4, nonce, 8);
	j0[12] = 0;
	j0[13] = 0;
	j0[14] = 0;
	j0[15] = 1;
	AES_encrypt(j0, ej0, key);

	GCM_StoreBE64(yh, s);
	GCM_StoreBE64(yl, s + 8);
	for(int i = 0; i < 16; i++)
		tag[i] = ej0[i] ^ s[i];

	op_memset(ej0, 0, sizeof(ej0));
}

SSL_AES_GCM_Cipher::SSL_AES_GCM_Cipher()
	: key_loaded(FALSE), hash_hi(0), hash_lo(0)
{
	cipher_alg = SSL_AES_128_GCM;
	cipher_type = SSL_StreamCipher;
	in_block_size = 1;
	out_block_size = 1;
	key_size = 16;
	iv_size = 4;
	op_memset(&key_schedule, 0, sizeof(key_schedule));
	op_memset(implicit_iv, 0, sizeof(implicit_iv));
}

SSL_AES_GCM_Cipher::~SSL_AES_GCM_Cipher()
{
	op_memset(&key_schedule, 0, sizeof(key_schedule));
	op_memset(implicit_iv, 0, sizeof(implicit_iv));
	hash_hi = 0;
	hash_lo = 0;
	key_loaded = FALSE;
}

BOOL SSL_AES_GCM_Cipher::AEADEncrypt(const byte *aad, uint32 aad_len, const byte *explicit_nonce,
	const byte *plain, uint32 len, byte *cipher_out, byte *tag_out)
{
	if(!key_loaded)
		return FALSE;

	GCM_Crypt(&key_schedule, implicit_iv, explicit_nonce, plain, len, cipher_out);
	GCM_Tag(&key_schedule, implicit_iv, explicit_nonce, hash_hi, hash_lo, aad, aad_len, cipher_out, len, tag_out);
	return TRUE;
}

BOOL SSL_AES_GCM_Cipher::AEADDecrypt(const byte *aad, uint32 aad_len, const byte *explicit_nonce,
	const byte *cipher_in, uint32 len, const byte *tag_in, byte *plain_out)
{
	byte expected[16];
	int diff = 0;

	if(!key_loaded)
		return FALSE;

	GCM_Tag(&key_schedule, implicit_iv, explicit_nonce, hash_hi, hash_lo, aad, aad_len, cipher_in, len, expected);

	// Constant time comparison of the tags; nothing is released unless the tag matches
	for(int i = 0; i < 16; i++)
		diff |= expected[i] ^ tag_in[i];
	op_memset(expected, 0, sizeof(expected));
	if(diff != 0)
		return FALSE;

	GCM_Crypt(&key_schedule, implicit_iv, explicit_nonce, cipher_in, len, plain_out);
	return TRUE;
}

void SSL_AES_GCM_Cipher::InitEncrypt()
{
	RaiseAlert(SSL_Internal, SSL_InternalError);
}

byte *SSL_AES_GCM_Cipher::Encrypt(const byte *source, uint32 len, byte *target, uint32 &len1, uint32 bufferlen)
{
	// AEAD suites are protected through AEADEncrypt, the streaming interface must not be used
	len1 = 0;
	RaiseAlert(SSL_Internal, SSL_InternalError);
	return target;
}

byte *SSL_AES_GCM_Cipher::FinishEncrypt(byte *target, uint32 &len1, uint32 bufferlen)
{
	len1 = 0;
	RaiseAlert(SSL_Internal, SSL_InternalError);
	return target;
}

void SSL_AES_GCM_Cipher::InitDecrypt()
{
	RaiseAlert(SSL_Internal, SSL_InternalError);
}

byte *SSL_AES_GCM_Cipher::Decrypt(const byte *source, uint32 len, byte *target, uint32 &len1, uint32 bufferlen)
{
	len1 = 0;
	RaiseAlert(SSL_Internal, SSL_InternalError);
	return target;
}

byte *SSL_AES_GCM_Cipher::FinishDecrypt(byte *target, uint32 &len1, uint32 bufferlen)
{
	len1 = 0;
	RaiseAlert(SSL_Internal, SSL_InternalError);
	return target;
}

void SSL_AES_GCM_Cipher::SetCipherDirection(SSL_CipherDirection dir)
{
	// Direction does not matter for AEADEncrypt/AEADDecrypt
}

const byte *SSL_AES_GCM_Cipher::LoadKey(const byte *source)
{
	byte zero_block[16];
	byte h[16];

	key_loaded = FALSE;
	if(AES_set_encrypt_key(source, 8 * key_size, &key_schedule) != 0)
	{
		RaiseAlert(SSL_Internal, SSL_InternalError);
		return source + key_size;
	}

	op_memset(zero_block, 0, sizeof(zero_block));
	AES_encrypt(zero_block, h, &key_schedule);
	hash_hi = GCM_LoadBE64(h);
	hash_lo = GCM_LoadBE64(h + 8);
	op_memset(h, 0, sizeof(h));
	key_loaded = TRUE;

	return source + key_size;
}

const byte *SSL_AES_GCM_Cipher::LoadIV(const byte *source)
{
	op_memcpy(implicit_iv, source, sizeof(implicit_iv));
	return source + iv_size;
}

void SSL_AES_GCM_Cipher::BytesToKey(SSL_HashAlgorithmType mdtype, const SSL_varvector32 &string,
	const SSL_varvector32 &salt, int count)
{
	// Only TLS key expansion is used for GCM suites
	RaiseAlert(SSL_Internal, SSL_InternalError);
}

#endif // _NATIVE_SSL_SUPPORT_ && _SSL_USE_OPENSSL_
