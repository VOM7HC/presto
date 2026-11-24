/*
 * ARM64 NEON kernels for the VP8 variance and SAD primitives.
 * The original bundled NEON assembly targets 32-bit ARM and cannot be used
 * by the Windows ARM64 toolchain, so these paths use AArch64 intrinsics.
 */

#include <arm_neon.h>
#include <stdint.h>

#include "vpx_rtcd.h"

static unsigned int
variance_neon(const unsigned char *src, int src_stride,
              const unsigned char *ref, int ref_stride,
              int width, int height, int variance_shift,
              unsigned int *sse)
{
    int32x4_t sum = vdupq_n_s32(0);
    uint32x4_t square_sum = vdupq_n_u32(0);
    int y, x;
    int32_t sum_lanes[4];
    uint32_t square_lanes[4];
    int32_t total_diff;
    uint32_t total_sse;
    uint32_t correction;

    for (y = 0; y < height; ++y)
    {
        for (x = 0; x < width; x += 8)
        {
            uint8x8_t src8 = vld1_u8(src + x);
            uint8x8_t ref8 = vld1_u8(ref + x);
            int16x8_t src16 = vreinterpretq_s16_u16(vmovl_u8(src8));
            int16x8_t ref16 = vreinterpretq_s16_u16(vmovl_u8(ref8));
            int16x8_t diff = vsubq_s16(src16, ref16);

            sum = vaddq_s32(sum, vpaddlq_s16(diff));
            square_sum = vaddq_u32(
                square_sum,
                vreinterpretq_u32_s32(vmull_s16(vget_low_s16(diff), vget_low_s16(diff))));
            square_sum = vaddq_u32(
                square_sum,
                vreinterpretq_u32_s32(vmull_s16(vget_high_s16(diff), vget_high_s16(diff))));
        }

        src += src_stride;
        ref += ref_stride;
    }

    vst1q_s32(sum_lanes, sum);
    vst1q_u32(square_lanes, square_sum);
    total_diff = sum_lanes[0] + sum_lanes[1] + sum_lanes[2] + sum_lanes[3];
    total_sse = square_lanes[0] + square_lanes[1] + square_lanes[2] + square_lanes[3];
    correction = (uint32_t)(((int64_t)total_diff * total_diff) >> variance_shift);

    *sse = total_sse;
    return total_sse - correction;
}

#define DEFINE_VARIANCE_NEON(name, width, height, shift) \
unsigned int name(const unsigned char *src, int src_stride, \
                  const unsigned char *ref, int ref_stride, unsigned int *sse) \
{ \
    return variance_neon(src, src_stride, ref, ref_stride, width, height, shift, sse); \
}

DEFINE_VARIANCE_NEON(vp8_variance8x8_neon, 8, 8, 6)
DEFINE_VARIANCE_NEON(vp8_variance8x16_neon, 8, 16, 7)
DEFINE_VARIANCE_NEON(vp8_variance16x8_neon, 16, 8, 7)
DEFINE_VARIANCE_NEON(vp8_variance16x16_neon, 16, 16, 8)

static unsigned int
sad_neon(const unsigned char *src, int src_stride,
         const unsigned char *ref, int ref_stride,
         int width, int height, int max_sad)
{
    uint16x8_t sums = vdupq_n_u16(0);
    uint16_t lanes[8];
    unsigned int total = 0;
    int y, x;

    for (y = 0; y < height; ++y)
    {
        for (x = 0; x < width; x += 8)
            sums = vaddw_u8(sums, vabd_u8(vld1_u8(src + x), vld1_u8(ref + x)));

        vst1q_u16(lanes, sums);
        total = lanes[0] + lanes[1] + lanes[2] + lanes[3] +
                lanes[4] + lanes[5] + lanes[6] + lanes[7];
        if (total > (unsigned int)max_sad)
            return total;

        src += src_stride;
        ref += ref_stride;
    }

    return total;
}

#define DEFINE_SAD_NEON(name, width, height) \
unsigned int name(const unsigned char *src, int src_stride, \
                  const unsigned char *ref, int ref_stride, int max_sad) \
{ \
    return sad_neon(src, src_stride, ref, ref_stride, width, height, max_sad); \
}

DEFINE_SAD_NEON(vp8_sad8x8_neon, 8, 8)
DEFINE_SAD_NEON(vp8_sad8x16_neon, 8, 16)
DEFINE_SAD_NEON(vp8_sad16x8_neon, 16, 8)
DEFINE_SAD_NEON(vp8_sad16x16_neon, 16, 16)
