# See platforms/build/documentation/ for information about the Opera makefile system

VPX_DIR ?= $(shell pwd)/../../..
VPX_MAKE_DIR ?= $(VPX_DIR)/build/opera/unix
VPX_TMP_DIR ?= $(VPX_MAKE_DIR)/tmp

# Suppress all warnings by default
EXTRA_CFLAGS_OPTION ?= --extra-cflags=-w

ifdef CROSS
	# The configure script for libvpx has a --target option
	# that (presumably) means the same thing as autoconf's
	# --host option.  That is, what system the built
	# executables will be run on.  autoconf's --target option
	# means something completely different.
	VPX_TARGET_OPTION = --target=generic-gnu
endif

# On macOS, pin the x86_64 target. Without it configure falls back to a
# "universal" darwin9 target and builds 32-bit i386 with a 10.5 minimum.
ifeq ($(shell uname -s),Darwin)
	VPX_TARGET_OPTION = --target=x86_64-darwin12-gcc
endif

.PHONY: .libvpx
.libvpx:
	@echo Building libvpx
	@mkdir -p $(VPX_TMP_DIR)
	@cd $(VPX_TMP_DIR) && \
	$(VPX_DIR)/configure \
		$(VPX_TARGET_OPTION) \
		$(EXTRA_CFLAGS_OPTION) \
		--as=yasm \
		--enable-pic \
		--enable-runtime-cpu-detect \
		--disable-multithread \
		--disable-postproc \
		--disable-examples \
		--disable-install-docs \
		--disable-install-bins \
		--disable-install-srcs && \
	$(MAKE)

all: .libvpx

clean:
	rm -rf tmp
