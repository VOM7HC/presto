/* -*- Mode: c++; tab-width: 4; indent-tabs-mode: nil; c-basic-offset: 4; c-file-style: "stroustrup" -*- */

#include "core/pch.h"

#ifdef ES_OPPSEUDOTHREAD

#include "modules/ecmascript/carakan/src/es_pch.h"

#include "modules/ecmascript/oppseudothread/oppseudothread.h"
#include "modules/memory/src/memory_executable.h"

#if !defined OPPSEUDOTHREAD_STACK_SWAPPING && !defined OPPSEUDOTHREAD_THREADED
# warning "////////// OpPseudoThread is disabled! //////////"
#endif // !OPPSEUDOTHREAD_STACK_SWAPPING && !OPPSEUDOTHREAD_THREADED

#ifndef OPPSEUDOTHREAD_THREADED
#ifndef OPPSEUDOTHREAD_STACK_SWAPPING

BOOL
OpPseudoThread_StartImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char **original_stack, unsigned char *thread_stack)
{
    TRAPD(r, callback(thread));
    return OpStatus::IsSuccess(r);
}

BOOL
OpPseudoThread_ResumeImpl(OpPseudoThread *thread, unsigned char **original_stack, unsigned char *thread_stack)
{
    return TRUE;
}

BOOL
OpPseudoThread_YieldImpl(OpPseudoThread *thread, unsigned char **original_stack, unsigned char *thread_stack)
{
    LEAVE(OpStatus::ERR_NO_MEMORY);
    return FALSE;
}

void
OpPseudoThread_SuspendImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char *original_stack)
{
    callback(thread);
}
void
OpPseudoThread_ReserveImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char *new_stack_ptr)
{
}

unsigned
OpPseudoThread_StackSpaceRemainingImpl(void *stack_bottom)
{
    return INT_MAX;
}

#else // OPPSEUDOTHREAD_STACK_SWAPPING

#ifdef ARCHITECTURE_IA32

typedef unsigned char MachineInstruction;

#ifdef ARCHITECTURE_AMD64_UNIX

const MachineInstruction cv_StartImpl[] =
{
    0x55,                               // push %rbp
    0x53,                               // push %rbx
    0x41, 0x54,                         // push %r12
    0x41, 0x55,                         // push %r13
    0x41, 0x56,                         // push %r14
    0x41, 0x57,                         // push %r15
    0x48, 0x89, 0x22,                   // mov %rsp, (%rdx)
    0x48, 0x8b, 0xe1,                   // mov %rcx, %rsp
    0x48, 0x83, 0xe4, 0xf0,             // and $0xf0, %rsp
    0x48, 0x83, 0xec, 0x08,             // sub $0x8, %rsp
    0x52,                               // push %rdx
    0xff, 0xd6,                         // call *%rsi
    0x5a,                               // pop %rdx
    0x48, 0x8b, 0x22,                   // mov (%rdx), %rsp
    0x41, 0x5f,                         // pop %r15
    0x41, 0x5e,                         // pop %r14
    0x41, 0x5d,                         // pop %r13
    0x41, 0x5c,                         // pop %r12
    0x5b,                               // pop %rbx
    0x5d,                               // pop %rbp
    0xb8, 0x01, 0x00, 0x00, 0x00,       // mov $0x1, %rax
    0xc3                                // ret
};
const MachineInstruction cv_ResumeImpl[] =
{
    0x55,                               // push %rbp
    0x53,                               // push %rbx
    0x41, 0x54,                         // push %r12
    0x41, 0x55,                         // push %r13
    0x41, 0x56,                         // push %r14
    0x41, 0x57,                         // push %r15
    0x48, 0x89, 0x27,                   // mov %rsp, (%rdi)
    0x48, 0x8b, 0xe6,                   // mov %rsi, %rsp
    0x41, 0x5f,                         // pop %r15
    0x41, 0x5e,                         // pop %r14
    0x41, 0x5d,                         // pop %r13
    0x41, 0x5c,                         // pop %r12
    0x5b,                               // pop %rbx
    0x5d,                               // pop %rbp
    0xc3                                // ret
};
const MachineInstruction cv_YieldImpl[] =
{
    0x55,                               // push %rbp
    0x53,                               // push %rbx
    0x41, 0x54,                         // push %r12
    0x41, 0x55,                         // push %r13
    0x41, 0x56,                         // push %r14
    0x41, 0x57,                         // push %r15
    0x48, 0x89, 0x27,                   // mov %rsp, (%rdi)
    0x48, 0x8b, 0xe6,                   // mov %rsi, %rsp
    0x41, 0x5f,                         // pop %r15
    0x41, 0x5e,                         // pop %r14
    0x41, 0x5d,                         // pop %r13
    0x41, 0x5c,                         // pop %r12
    0x5b,                               // pop %rbx
    0x5d,                               // pop %rbp
    0x48, 0x31, 0xc0,                   // xor %rax, %rax
    0xc3                                // ret
};
const MachineInstruction cv_SuspendImpl[] =
{
    0x53,                               // push %rbx
    0x48, 0x8b, 0xdc,                   // mov %rsp, %rbx
    0x48, 0x8b, 0xe2,                   // mov %rdx, %rsp
    0x48, 0x83, 0xe4, 0xf0,             // and $fffffffffffffff0, %rsp
    0xff, 0xd6,                         // call *%rsi
    0x48, 0x8b, 0xe3,                   // mov %rbx, %rsp
    0x5b,                               // pop %rbx
    0xc3                                // ret
};
const MachineInstruction cv_ReserveImpl[] =
{
    0x53,                               // push %rbx
    0x48, 0x8b, 0xdc,                   // mov %rsp, %rbx
    0x48, 0x8b, 0xe2,                   // mov %rdx, %rsp
    0xff, 0xd6,                         // call *%rsi
    0x48, 0x8b, 0xe3,                   // mov %rbx, %rsp
    0x5b,                               // pop %rbx
    0xc3                                // ret
};
const MachineInstruction cv_StackSpaceRemainingImpl[] =
{
    0x48, 0x8b, 0xc4,                   // mov %rsp, %rax
    0x48, 0x2b, 0xc7,                   // sub %rdi, %rax
    0xc3                                // ret
};

#elif defined(ARCHITECTURE_AMD64_WINDOWS)

/* If you don't want to pay for saving XMM6-XMM15 across stack
   switches, and is certain that no harm is done, disable. */
#define ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS

const MachineInstruction cv_StartImpl[] =
{
    0x53,                                     // push %rbx
    0x55,                                     // push %rbp
    0x56,                                     // push %rsi
    0x57,                                     // push %rdi
    0x41, 0x54,                               // push %r12
    0x41, 0x55,                               // push %r13
    0x41, 0x56,                               // push %r14
    0x41, 0x57,                               // push %r15
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x48, 0x81, 0xec, 0xa8, 0x00, 0x00, 0x00, // sub $0xa8,%rsp
    0x66, 0x0f, 0x29, 0x34, 0x24,             // movapd %xmm6,(%rsp)
    0x66, 0x0f, 0x29, 0x7c, 0x24, 0x10,       // movapd %xmm7,0x10(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x44, 0x24, 0x20, // movapd %xmm8,0x20(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x4c, 0x24, 0x30, // movapd %xmm9,0x30(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x54, 0x24, 0x40, // movapd %xmm10,0x40(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x5c, 0x24, 0x50, // movapd %xmm11,0x50(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x64, 0x24, 0x60, // movapd %xmm12,0x60(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x6c, 0x24, 0x70, // movapd %xmm13,0x70(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0xb4, 0x24,       // movapd %xmm14,0x80(%rsp)
    0x80, 0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x29, 0xbc, 0x24,       // movapd %xmm15,0x90(%rsp)
    0x90, 0x00, 0x00, 0x00,
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x49, 0x89, 0x20,                         // mov %rsp, (%r8)
    0x4c, 0x89, 0xcc,                         // mov %r9, %rsp
    0x48, 0x83, 0xe4, 0xf0,                   // and $0xf0, %rsp
    0x48, 0x83, 0xec, 0x08,                   // sub $0x8, %rsp
    0x41, 0x50,                               // push %r8
    0x48, 0x83, 0xec, 0x20,                   // sub $0x20, %rsp
    0xff, 0xd2,                               // callq *%rdx
    0x48, 0x83, 0xc4, 0x20,                   // add $0x20, %rsp
    0x41, 0x58,                               // pop %r8
    0x49, 0x8b, 0x20,                         // mov (%r8), %rsp
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x66, 0x0f, 0x28, 0x34, 0x24,             // movapd (%rsp),%xmm6
    0x66, 0x0f, 0x28, 0x7c, 0x24, 0x10,       // movapd 0x10(%rsp),%xmm7
    0x66, 0x44, 0x0f, 0x28, 0x44, 0x24, 0x20, // movapd 0x20(%rsp),%xmm8
    0x66, 0x44, 0x0f, 0x28, 0x4c, 0x24, 0x30, // movapd 0x30(%rsp),%xmm9
    0x66, 0x44, 0x0f, 0x28, 0x54, 0x24, 0x40, // movapd 0x40(%rsp),%xmm10
    0x66, 0x44, 0x0f, 0x28, 0x5c, 0x24, 0x50, // movapd 0x50(%rsp),%xmm11
    0x66, 0x44, 0x0f, 0x28, 0x64, 0x24, 0x60, // movapd 0x60(%rsp),%xmm12
    0x66, 0x44, 0x0f, 0x28, 0x6c, 0x24, 0x70, // movapd 0x70(%rsp),%xmm13
    0x66, 0x44, 0x0f, 0x28, 0xb4, 0x24, 0x80, // movapd 0x80(%rsp),%xmm14
    0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x28, 0xbc, 0x24, 0x90, // movapd 0x90(%rsp),%xmm15
    0x00, 0x00, 0x00,
    0x48, 0x81, 0xc4, 0xa8, 0x00, 0x00, 0x00, // add $0xa8,%rsp
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x41, 0x5f,                               // pop %r15
    0x41, 0x5e,                               // pop %r14
    0x41, 0x5d,                               // pop %r13
    0x41, 0x5c,                               // pop %r12
    0x5f,                                     // pop %rdi
    0x5e,                                     // pop %rsi
    0x5d,                                     // pop %rbp
    0x5b,                                     // pop %rbx
    0xb8, 0x01, 0x00, 0x00, 0x00,             // mov 0x1, %eax
    0xc3                                      // ret
};
const MachineInstruction cv_ResumeImpl[] =
{
    0x53,                                     // push %rbx
    0x55,                                     // push %rbp
    0x56,                                     // push %rsi
    0x57,                                     // push %rdi
    0x41, 0x54,                               // push %r12
    0x41, 0x55,                               // push %r13
    0x41, 0x56,                               // push %r14
    0x41, 0x57,                               // push %r15
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x48, 0x81, 0xec, 0xa8, 0x00, 0x00, 0x00, // sub $0xa8,%rsp
    0x66, 0x0f, 0x29, 0x34, 0x24,             // movapd %xmm6,(%rsp)
    0x66, 0x0f, 0x29, 0x7c, 0x24, 0x10,       // movapd %xmm7,0x10(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x44, 0x24, 0x20, // movapd %xmm8,0x20(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x4c, 0x24, 0x30, // movapd %xmm9,0x30(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x54, 0x24, 0x40, // movapd %xmm10,0x40(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x5c, 0x24, 0x50, // movapd %xmm11,0x50(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x64, 0x24, 0x60, // movapd %xmm12,0x60(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x6c, 0x24, 0x70, // movapd %xmm13,0x70(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0xb4, 0x24,       // movapd %xmm14,0x80(%rsp)
    0x80, 0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x29, 0xbc, 0x24,       // movapd %xmm15,0x90(%rsp)
    0x90, 0x00, 0x00, 0x00,
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x48, 0x89, 0x21,                         // mov %rsp, (%rcx)
    0x48, 0x89, 0xd4,                         // mov %rdx, %rsp
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x66, 0x0f, 0x28, 0x34, 0x24,             // movapd (%rsp),%xmm6
    0x66, 0x0f, 0x28, 0x7c, 0x24, 0x10,       // movapd 0x10(%rsp),%xmm7
    0x66, 0x44, 0x0f, 0x28, 0x44, 0x24, 0x20, // movapd 0x20(%rsp),%xmm8
    0x66, 0x44, 0x0f, 0x28, 0x4c, 0x24, 0x30, // movapd 0x30(%rsp),%xmm9
    0x66, 0x44, 0x0f, 0x28, 0x54, 0x24, 0x40, // movapd 0x40(%rsp),%xmm10
    0x66, 0x44, 0x0f, 0x28, 0x5c, 0x24, 0x50, // movapd 0x50(%rsp),%xmm11
    0x66, 0x44, 0x0f, 0x28, 0x64, 0x24, 0x60, // movapd 0x60(%rsp),%xmm12
    0x66, 0x44, 0x0f, 0x28, 0x6c, 0x24, 0x70, // movapd 0x70(%rsp),%xmm13
    0x66, 0x44, 0x0f, 0x28, 0xb4, 0x24, 0x80, // movapd 0x80(%rsp),%xmm14
    0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x28, 0xbc, 0x24, 0x90, // movapd 0x90(%rsp),%xmm15
    0x00, 0x00, 0x00,
    0x48, 0x81, 0xc4, 0xa8, 0x00, 0x00, 0x00, // add $0xa8,%rsp
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x41, 0x5f,                               // pop %r15
    0x41, 0x5e,                               // pop %r14
    0x41, 0x5d,                               // pop %r13
    0x41, 0x5c,                               // pop %r12
    0x5f,                                     // pop %rdi
    0x5e,                                     // pop %rsi
    0x5d,                                     // pop %rbp
    0x5b,                                     // pop %rbx
    0xc3                                      // ret
};
const MachineInstruction cv_YieldImpl[] =
{
    0x53,                                     // push %rbx
    0x55,                                     // push %rbp
    0x56,                                     // push %rsi
    0x57,                                     // push %rdi
    0x41, 0x54,                               // push %r12
    0x41, 0x55,                               // push %r13
    0x41, 0x56,                               // push %r14
    0x41, 0x57,                               // push %r15
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x48, 0x81, 0xec, 0xa8, 0x00, 0x00, 0x00, // sub $0xa8,%rsp
    0x66, 0x0f, 0x29, 0x34, 0x24,             // movapd %xmm6,(%rsp)
    0x66, 0x0f, 0x29, 0x7c, 0x24, 0x10,       // movapd %xmm7,0x10(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x44, 0x24, 0x20, // movapd %xmm8,0x20(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x4c, 0x24, 0x30, // movapd %xmm9,0x30(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x54, 0x24, 0x40, // movapd %xmm10,0x40(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x5c, 0x24, 0x50, // movapd %xmm11,0x50(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x64, 0x24, 0x60, // movapd %xmm12,0x60(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0x6c, 0x24, 0x70, // movapd %xmm13,0x70(%rsp)
    0x66, 0x44, 0x0f, 0x29, 0xb4, 0x24,       // movapd %xmm14,0x80(%rsp)
    0x80, 0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x29, 0xbc, 0x24,       // movapd %xmm15,0x90(%rsp)
    0x90, 0x00, 0x00, 0x00,
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x48, 0x89, 0x21,                         // mov %rsp, (%rcx)
    0x48, 0x89, 0xd4,                         // mov %rdx, %rsp
#ifdef ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x66, 0x0f, 0x28, 0x34, 0x24,             // movapd (%rsp),%xmm6
    0x66, 0x0f, 0x28, 0x7c, 0x24, 0x10,       // movapd 0x10(%rsp),%xmm7
    0x66, 0x44, 0x0f, 0x28, 0x44, 0x24, 0x20, // movapd 0x20(%rsp),%xmm8
    0x66, 0x44, 0x0f, 0x28, 0x4c, 0x24, 0x30, // movapd 0x30(%rsp),%xmm9
    0x66, 0x44, 0x0f, 0x28, 0x54, 0x24, 0x40, // movapd 0x40(%rsp),%xmm10
    0x66, 0x44, 0x0f, 0x28, 0x5c, 0x24, 0x50, // movapd 0x50(%rsp),%xmm11
    0x66, 0x44, 0x0f, 0x28, 0x64, 0x24, 0x60, // movapd 0x60(%rsp),%xmm12
    0x66, 0x44, 0x0f, 0x28, 0x6c, 0x24, 0x70, // movapd 0x70(%rsp),%xmm13
    0x66, 0x44, 0x0f, 0x28, 0xb4, 0x24, 0x80, // movapd 0x80(%rsp),%xmm14
    0x00, 0x00, 0x00,
    0x66, 0x44, 0x0f, 0x28, 0xbc, 0x24, 0x90, // movapd 0x90(%rsp),%xmm15
    0x00, 0x00, 0x00,
    0x48, 0x81, 0xc4, 0xa8, 0x00, 0x00, 0x00, // add $0xa8,%rsp
#endif // ARCHITECTURE_AMD64_WINDOWS_SAVE_XMM_REGS
    0x41, 0x5f,                               // pop %r15
    0x41, 0x5e,                               // pop %r14
    0x41, 0x5d,                               // pop %r13
    0x41, 0x5c,                               // pop %r12
    0x5f,                                     // pop %rdi
    0x5e,                                     // pop %rsi
    0x5d,                                     // pop %rbp
    0x5b,                                     // pop %rbx
    0x48, 0x31, 0xc0,                         // xor %rax, %rax
    0xc3                                      // ret
};
const MachineInstruction cv_SuspendImpl[] =
{
    0x53,                                     // push %rbx
    0x48, 0x89, 0xe3,                         // mov %rsp, %rbx
    0x4c, 0x89, 0xc4,                         // mov %r8, %rsp
    0x48, 0x83, 0xe4, 0xf0,                   // and $0xfffffffffffffff0, %rsp
    0x48, 0x83, 0xec, 0x20,                   // sub 0x20, %rsp
    0xff, 0xd2,                               // call *%rdx
    0x48, 0x83, 0xc4, 0x20,                   // add $0x20, %rsp
    0x48, 0x89, 0xdc,                         // mov %rbx, %rsp
    0x5b,                                     // pop %rbx
    0xc3                                      // ret
};
const MachineInstruction cv_ReserveImpl[] =
{
    0x53,                                     // push %rbx
    0x48, 0x89, 0xe3,                         // mov %rsp, %rbx
    0x4c, 0x89, 0xc4,                         // mov %r8, %rsp
    0x48, 0x83, 0xec, 0x20,                   // sub $0x20, %rsp
    0xff, 0xd2,                               // call *%rdx
    0x48, 0x83, 0xc4, 0x20,                   // add $0x20, %rsp
    0x48, 0x89, 0xdc,                         // mov %rbx, %rsp
    0x5b,                                     // pop %rbx
    0xc3                                      // ret
};
const MachineInstruction cv_StackSpaceRemainingImpl[] =
{
    0x48, 0x89, 0xe0,                         // mov %rsp, %rax
    0x48, 0x29, 0xc8,                         // sub %rcx, %rax
    0xc3                                      // ret
};

#endif // ARCHITECTURE_AMD64_UNIX || ARCHITECTURE_AMD64_WINDOWS
#endif // ARCHITECTURE_IA32






#ifdef CONSTANT_DATA_IS_EXECUTABLE
# define GET_CODE_VECTOR(target, source) target = cv_##source##Impl
#else // CONSTANT_DATA_IS_EXECUTABLE
# define GET_CODE_VECTOR(target, source) target = static_cast<MachineInstruction *>(g_opera->ecmascript_module.opt_meta_methods[ES_OPT_##source])

void
OpPseudoThread::InitCodeVectors()
{
    OP_ASSERT(ES_OPT_COUNT == ARRAY_SIZE(g_opera->ecmascript_module.opt_meta_methods));

#define initcv(M) \
    const OpExecMemory* blk_##M = g_executableMemory->AllocateL(sizeof(cv_##M##Impl)); \
    op_memcpy(blk_##M->address, cv_##M##Impl, sizeof(cv_##M##Impl));                         \
    OpExecMemoryManager::FinalizeL(blk_##M);                                                 \
    g_opera->ecmascript_module.opt_meta_methods[ES_OPT_##M] = blk_##M->address;              \
    g_opera->ecmascript_module.runtime->opt_meta_method_block[ES_OPT_##M] = blk_##M;

    initcv(Start);
    initcv(Resume);
    initcv(Yield);
    initcv(Suspend);
    initcv(Reserve);
    initcv(StackSpaceRemaining);

#undef initcv
}

#endif // CONSTANT_DATA_IS_EXECUTABLE

BOOL
OpPseudoThread_StartImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char **original_stack, unsigned char *thread_stack)
{
    union
    {
        const MachineInstruction *cv;
        BOOL (*fn)(OpPseudoThread *, OpPseudoThread::Callback, unsigned char **, unsigned char *);
    } u;
    GET_CODE_VECTOR(u.cv, Start);
    return u.fn(thread, callback, original_stack, thread_stack);
}

BOOL
OpPseudoThread_ResumeImpl(OpPseudoThread *thread, unsigned char **original_stack, unsigned char *thread_stack)
{
    union
    {
        const MachineInstruction *cv;
        BOOL (*fn)(unsigned char **, unsigned char *);
    } u;
    GET_CODE_VECTOR(u.cv, Resume);
    return u.fn(original_stack, thread_stack);
}

void
OpPseudoThread_YieldImpl(OpPseudoThread *thread, unsigned char **thread_stack, unsigned char *original_stack)
{
    union
    {
        const MachineInstruction *cv;
        void (*fn)(unsigned char **, unsigned char *);
    } u;
    GET_CODE_VECTOR(u.cv, Yield);
    u.fn(thread_stack, original_stack);
}

void
OpPseudoThread_SuspendImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char *original_stack)
{
    union
    {
        const MachineInstruction *cv;
        void (*fn)(OpPseudoThread *, OpPseudoThread::Callback, unsigned char *);
    } u;
    GET_CODE_VECTOR(u.cv, Suspend);
    u.fn(thread, callback, original_stack);
}

void
OpPseudoThread_ReserveImpl(OpPseudoThread *thread, OpPseudoThread::Callback callback, unsigned char *new_stack_ptr)
{
    union
    {
        const MachineInstruction *cv;
        void (*fn)(OpPseudoThread *, OpPseudoThread::Callback, unsigned char *);
    } u;
    GET_CODE_VECTOR(u.cv, Reserve);
    u.fn(thread, callback, new_stack_ptr);
}

unsigned
OpPseudoThread_StackSpaceRemainingImpl(void *bottom)
{
    union
    {
        const MachineInstruction *cv;
        unsigned (*fn)(void *);
    } u;
    GET_CODE_VECTOR(u.cv, StackSpaceRemaining);
    return u.fn(bottom);
}

#endif // OPPSEUDOTHREAD_STACK_SWAPPING

#if defined(ES_RECORD_PEAK_STACK)

#define PAT_CH 0xFC

static unsigned char *
FindPeakStackPointer(unsigned char *block, unsigned block_size)
{
    unsigned size = block_size / sizeof(UINTPTR);

    UINTPTR pattern = 0;
    op_memset(&pattern, PAT_CH, sizeof(UINTPTR));

    UINTPTR *start = reinterpret_cast<UINTPTR *>(block), *end = start + size;
    while (size > 1)
    {
        size = size / 2;
        if (start[size - 1] == pattern)
        {
            if (start[size] != pattern)
            {
                OP_ASSERT(reinterpret_cast<unsigned char *>(start + size - 1) <= (block + block_size));
                OP_ASSERT(reinterpret_cast<unsigned char *>(start + size - 1) >= block);

                start += size - 1;
                return reinterpret_cast<unsigned char *>(start);
            }
            else
                start += size;
        }
        else
            end -= size;
    }

    return block + block_size;
}

static unsigned char *
SetPatternImpl(unsigned char *start, unsigned length)
{
    return static_cast<unsigned char *>(op_memset(start, PAT_CH, length - sizeof(UINTPTR)));
}
#endif // defined(ES_RECORD_PEAK_STACK)

OpPseudoThread::OpPseudoThread()
    : is_using_standard_stack(TRUE),
      original_stack(NULL),
#if defined(ES_RECORD_PEAK_STACK)
      max_peak(0),
      max_stack_size(0),
#endif
      first(NULL),
      current(NULL),
      reserve_previous(NULL)
{
}

OpPseudoThread::~OpPseudoThread()
{
    MemoryBlock *block = first;

    while (block)
    {
        MemoryBlock *next = block->next;
        if (block->segment)
            OpMemory::DestroySegment(block->segment);
        OP_DELETE(block);
        block = next;
    }
}

OP_STATUS
OpPseudoThread::Initialize(unsigned stacksize)
{
    MemoryBlock *block = first = current = OP_NEW(MemoryBlock, ());

    if (!block)
        return OpStatus::ERR_NO_MEMORY;

    block->segment = OpMemory::CreateStackSegment(stacksize);

    /* 'Block' is anchored via 'this->first' and is destroyed by the
       destructor. */
    if (!block->segment)
        return OpStatus::ERR_NO_MEMORY;

    block->memory = static_cast<unsigned char *>(block->segment->address);
    block->actual_size = block->usable_size = stacksize;

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    block->usable_size -= 64;
    op_memset(block->memory + block->usable_size, 0, 64);
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

#if defined(ES_RECORD_PEAK_STACK)
    block->stack_space_unused = stacksize;
    block->previoius_stack_pointer = block->memory + stacksize;
    block->previous_peak = 0;
    previous_reserved_stacksize = stacksize;
#endif

    thread_stack_ptr = block->memory + block->usable_size;
    return OpStatus::OK;
}

BOOL
OpPseudoThread::Start(Callback callback)
{
    OP_ASSERT(is_using_standard_stack);

    is_using_standard_stack = FALSE;

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    current_crashlog_thread = this;
    crashlog_trampoline_stack_ptr = NULL;
    crashlog_trampoline_callback = callback;
    callback = &CrashlogTrampoline;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_SYSTEM_TO_CUSTOM, NULL, current->segment);

    BOOL res = OpPseudoThread_StartImpl(this, callback, &original_stack, current->memory + current->usable_size);

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_CUSTOM_TO_SYSTEM, current->segment, NULL);

    is_using_standard_stack = TRUE;
#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    current_crashlog_thread = NULL;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

    return res;
}

BOOL
OpPseudoThread::Resume()
{
    OP_ASSERT(is_using_standard_stack);

    is_using_standard_stack = FALSE;
#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    current_crashlog_thread = this;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_SYSTEM_TO_CUSTOM, NULL, current->segment);

    BOOL res = OpPseudoThread_ResumeImpl(this, &original_stack, thread_stack_ptr);

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_CUSTOM_TO_SYSTEM, current->segment, NULL);

    is_using_standard_stack = TRUE;
#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    current_crashlog_thread = NULL;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

    return res;
}

void
OpPseudoThread::Yield()
{
    OP_ASSERT(!is_using_standard_stack);

    OpPseudoThread_YieldImpl(this, &thread_stack_ptr, original_stack);

    current->InitializeTail(current->previous ? current->previous->stack_ptr : NULL, original_stack);
}

void
OpPseudoThread::Suspend(Callback callback)
{
#if defined(ES_RECORD_PEAK_STACK)
    current->stack_space_unused = StackSpaceRemaining();
#endif // _DEBUG

    if (!is_using_standard_stack)
    {
        unsigned char *original_stack_ptr = original_stack;

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
        current->stack_ptr = current->memory + StackSpaceRemaining();

        original_stack_ptr -= 64;

        unsigned char *ptr = reinterpret_cast<unsigned char *>(reinterpret_cast<UINTPTR>(original_stack - (16 + sizeof(void *))) & ~static_cast<UINTPTR>(15));

        op_memcpy(ptr, "CarakanPrevStack", 16);
        reinterpret_cast<void **>(ptr + 16)[0] = current->stack_ptr;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

        suspend_callback = callback;

        is_using_standard_stack = TRUE;
        OpPseudoThread_SuspendImpl(this, SuspendTrampoline, original_stack_ptr);
        is_using_standard_stack = FALSE;
    }
    else
        callback(this);
}

/* static */ void
OpPseudoThread::SuspendTrampoline(OpPseudoThread *thread)
{
    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_CUSTOM_TO_SYSTEM, thread->current->segment, NULL);

    thread->suspend_callback(thread);

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_SYSTEM_TO_CUSTOM, NULL, thread->current->segment);
}

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
/* static */ OpPseudoThread *OpPseudoThread::current_crashlog_thread = NULL;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

#if defined(ES_RECORD_PEAK_STACK)
/* static */ void
OpPseudoThread::ComputeStackUsage(OpPseudoThread *thread)
{
    unsigned char* peak = FindPeakStackPointer(thread->current->memory, thread->current->stack_space_unused);
    OP_ASSERT(peak <= (thread->current->memory + thread->current->stack_space_unused));
    OP_ASSERT(INTPTR(thread->current->previoius_stack_pointer - peak) >= 0);

    thread->current->previous_peak = thread->current->previoius_stack_pointer - peak;
    thread->max_peak = es_maxu(thread->max_peak, thread->current->previous_peak);
    thread->current->previoius_stack_pointer = thread->current->memory + thread->current->stack_space_unused;
    unsigned stack_size = 0;
    MemoryBlock *b = thread->current;
    while (b != NULL)
    {
        stack_size += (thread->current->usable_size - thread->current->stack_space_unused);
        b = b->previous;
    }

    thread->max_stack_size = es_maxu(thread->max_stack_size, stack_size);
}
/* static */ void
OpPseudoThread::SetPattern(OpPseudoThread *thread)
{
    OP_ASSERT(thread->current->stack_space_unused < thread->current->usable_size);
    OP_ASSERT(thread->current->stack_space_unused >= sizeof(UINTPTR));

    unsigned char* peak = FindPeakStackPointer(thread->current->memory, thread->current->stack_space_unused);
    if (peak < thread->current->memory + thread->current->stack_space_unused)
        SetPatternImpl(peak - 1, (thread->current->memory + thread->current->stack_space_unused) - peak + 1);
}
#endif

OP_STATUS
OpPseudoThread::Reserve(Callback callback, unsigned stacksize)
{
#if defined(ES_RECORD_PEAK_STACK)
    current->stack_space_unused = StackSpaceRemaining();
    if (!is_using_standard_stack)
    {
        Suspend(ComputeStackUsage);
        OP_ASSERT(current->previous_peak < previous_reserved_stacksize);
    }
    previous_reserved_stacksize = stacksize;
#endif
    if (!is_using_standard_stack && StackSpaceRemaining() < stacksize)
    {
#if defined(ES_RECORD_PEAK_STACK)
        OP_STATUS res = DoReserve(callback, stacksize);
        Suspend(SetPattern);
        return res;
#else
        return DoReserve(callback, stacksize);
#endif
    }
    else
    {
        callback(this);
#if defined(ES_RECORD_PEAK_STACK)
        if (!is_using_standard_stack)
            Suspend(SetPattern);
#endif
        return OpStatus::OK;
    }
}

unsigned
OpPseudoThread::StackSpaceRemaining()
{
    return OpPseudoThread_StackSpaceRemainingImpl(current->memory);
}

unsigned char *
OpPseudoThread::StackLimit()
{
#ifdef OPPSEUDOTHREAD_STACK_SWAPPING
    return current->memory;
#else // OPPSEUDOTHREAD_STACK_SWAPPING
    return 0;
#endif // OPPSEUDOTHREAD_STACK_SWAPPING
}

unsigned char *
OpPseudoThread::StackTop()
{
#ifdef OPPSEUDOTHREAD_STACK_SWAPPING
    return current->memory + current->usable_size;
#else // OPPSEUDOTHREAD_STACK_SWAPPING
    return 0;
#endif // OPPSEUDOTHREAD_STACK_SWAPPING
}

#ifdef _DEBUG

void
OpPseudoThread::DetectPointersIntoRanges(MemoryRange *ranges, unsigned ranges_count, void (*callback)(void *, void *), void *callback_data)
{
    DetectPointersIntoRangesInternal(is_using_standard_stack ? current->stack_space_unused : StackSpaceRemaining(), ranges, ranges_count, callback, callback_data);
}

void
OpPseudoThread::DetectPointersIntoRangesInternal(unsigned stack_space_remaining, MemoryRange *ranges, unsigned ranges_count, void (*callback)(void *, void *), void *callback_data)
{
    UINTPTR bottom = reinterpret_cast<UINTPTR>(ranges[0].start), top = bottom + ranges[0].length;

    for (unsigned index = 1; index < ranges_count; ++index)
        if (reinterpret_cast<UINTPTR>(ranges[index].start) < bottom)
            bottom = reinterpret_cast<UINTPTR>(ranges[index].start);
        else if (reinterpret_cast<UINTPTR>(ranges[index].start) + ranges[index].length > top)
            top = reinterpret_cast<UINTPTR>(ranges[index].start) + ranges[index].length;

    MemoryBlock *block = first;

    while (block)
    {
        unsigned char *memory = block->memory;
        unsigned size = block->usable_size;

        if (block == current)
        {
            memory += stack_space_remaining;
            size -= stack_space_remaining;
        }

        OP_ASSERT((reinterpret_cast<UINTPTR>(memory) & (sizeof(UINTPTR) - 1)) == 0);

        UINTPTR *ptr = reinterpret_cast<UINTPTR *>(memory), *stop = ptr + (size / sizeof(UINTPTR));

        while (ptr != stop)
        {
            if (*ptr >= bottom && *ptr <= top)
                for (unsigned index = 0; index < ranges_count; ++index)
                    if (*ptr >= reinterpret_cast<UINTPTR>(ranges[index].start) && *ptr < reinterpret_cast<UINTPTR>(ranges[index].start) + ranges[index].length)
                    {
                        callback(callback_data, reinterpret_cast<void *>(*ptr));
                        break;
                    }

            ++ptr;
        }

        if (block == current)
            break;
        else
            block = block->next;
    }
}

#endif // _DEBUG

OP_STATUS
OpPseudoThread::DoReserve(Callback callback, unsigned stacksize)
{
    MemoryBlock *previous = reserve_previous = current;

    previous->stack_ptr = current->memory + StackSpaceRemaining();

    reserved_stacksize = stacksize;
    Suspend(AllocateNewBlock);

    if (previous == current)
        return OpStatus::ERR_NO_MEMORY;

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    crashlog_trampoline_stack_ptr = previous->stack_ptr;
    crashlog_trampoline_callback = callback;
    callback = &CrashlogTrampoline;
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

    reserve_previous = previous;
    reserve_callback = callback;

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_BEFORE_CUSTOM_TO_CUSTOM, previous->segment, current->segment);

    OpPseudoThread_ReserveImpl(this, ReserveTrampoline, current->memory + current->usable_size);

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_AFTER_CUSTOM_TO_CUSTOM, current->segment, previous->segment);

    current = previous;
    return OpStatus::OK;
}

/* static */ void
OpPseudoThread::ReserveTrampoline(OpPseudoThread *thread)
{
    /* Store in local variable to preserve value in case of nested Reserve()
       calls (which are very likely to happen given that Reserve() is primarily
       used in the case of heavy recursion.) */
    MemoryBlock *previous = thread->reserve_previous;

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_AFTER_CUSTOM_TO_CUSTOM, previous->segment, thread->current->segment);

    thread->reserve_callback(thread);

    OpMemory::SignalStackSwitch(OpMemory::STACK_SWITCH_BEFORE_CUSTOM_TO_CUSTOM, thread->current->segment, previous->segment);
}

/* static */ void
OpPseudoThread::AllocateNewBlock(OpPseudoThread *thread)
{
    MemoryBlock *block, *next = thread->current->next;

    if (next && next->usable_size >= thread->reserved_stacksize)
    {
        thread->current = next;
#if defined(ES_RECORD_PEAK_STACK)
        thread->current->stack_space_unused = thread->current->size;
        thread->current->previoius_stack_pointer = thread->current->memory + thread->current->size;
        thread->current->previous_peak = 0;
#endif
    }
    else
    {
        while (next)
        {
            MemoryBlock *next_next = next->next;
            OP_DELETE(next);
            next = next_next;
        }

        block = OP_NEW(MemoryBlock, (thread->current));

        if (!block)
            return;

        unsigned blocksize = block->previous->actual_size * 2;

        while (blocksize < thread->reserved_stacksize)
            blocksize += blocksize;

        block->segment = OpMemory::CreateStackSegment(blocksize);

        if (!block->segment)
        {
            OP_DELETE(block);
            return;
        }

        block->memory = static_cast<unsigned char *>(block->segment->address);
        block->actual_size = block->usable_size = blocksize;

#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
        block->usable_size -= 64;
        op_memset(block->memory + block->usable_size, 0, 64);
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

#if defined(ES_RECORD_PEAK_STACK)
        block->stack_space_unused = blocksize;
        block->previoius_stack_pointer = block->memory + blocksize;
        block->previous_peak = 0;
#endif

        thread->current = thread->current->next = block;
    }
}

void
OpPseudoThread::MemoryBlock::InitializeTail(void *previous_stack_ptr, void *original_stack_ptr)
{
#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT
    if (actual_size - usable_size == 64)
    {
        unsigned char *ptr = reinterpret_cast<unsigned char *>(reinterpret_cast<UINTPTR>(memory + actual_size - (16 + sizeof(void *))) & ~static_cast<UINTPTR>(15));

        op_memcpy(ptr, "CarakanPrevStack", 16);
        reinterpret_cast<void **>(ptr + 16)[0] = previous_stack_ptr ? previous_stack_ptr : original_stack_ptr;
    }
#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT
}


#ifdef OPPSEUDOTHREAD_CRASHLOG_SUPPORT

/* static */ void
OpPseudoThread::CrashlogTrampoline(OpPseudoThread *thread)
{
    thread->current->InitializeTail(thread->crashlog_trampoline_stack_ptr, thread->original_stack);
    thread->crashlog_trampoline_callback(thread);
}

#endif // OPPSEUDOTHREAD_CRASHLOG_SUPPORT

#endif // OPPSEUDOTHREAD_THREADED
#endif // ES_OPPSEUDOTHREAD
