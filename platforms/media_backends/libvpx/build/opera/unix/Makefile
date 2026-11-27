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

# Select libvpx's optimized x86 target where available. Its generic GNU target
# supplies the portable C implementation on architectures without a Linux
# target in this bundled libvpx version, including AArch64.
ifeq ($(shell uname -s),Linux)
ifeq ($(shell uname -m),x86_64)
VPX_TARGET_OPTION ?= --target=x86_64-linux-gcc
else ifeq ($(shell uname -m),aarch64)
VPX_TARGET_OPTION ?= --target=generic-gnu
endif
endif

# Build every requested macOS architecture. Xcode's ARCHS setting reaches this
# legacy target through project-skeleton.txt; falling back to the host keeps
# manual native builds working.
ifeq ($(shell uname -s),Darwin)
VPX_BUILD_ARCHS ?= $(strip $(if $(ARCHS),$(ARCHS),$(shell uname -m)))


.PHONY: .libvpx
.libvpx:
	@echo Building libvpx for $(VPX_BUILD_ARCHS)
	@set -e; \
	slices=""; \
	for arch in $(VPX_BUILD_ARCHS); do \
		case "$$arch" in \
				arm64|aarch64) target=generic-gnu; arch_flag=arm64; minimum_os=11.0 ;; \
				x86_64) target=x86_64-darwin12-gcc; arch_flag=x86_64; minimum_os=10.13 ;; \
			*) echo "Unsupported macOS libvpx architecture: $$arch" >&2; exit 1 ;; \
		esac; \
			extra_cflags="-arch $$arch_flag -mmacosx-version-min=$$minimum_os"; \
			base_cflags='$(patsubst --extra-cflags=%,%,$(EXTRA_CFLAGS_OPTION))'; \
			if [ -n "$$base_cflags" ]; then extra_cflags="$$base_cflags $$extra_cflags"; fi; \
		slice_dir="$(VPX_TMP_DIR)/slices/$$arch"; \
		mkdir -p "$$slice_dir"; \
		(cd "$$slice_dir" && export PATH="/opt/homebrew/bin:/usr/local/bin:$$PATH" && "$(VPX_DIR)/configure" \
			--target=$$target \
				--extra-cflags="$$extra_cflags" \
			--as=yasm \
			--enable-pic \
			--enable-runtime-cpu-detect \
			--disable-multithread \
			--disable-postproc \
			--disable-examples \
			--disable-install-docs \
			--disable-install-bins \
			--disable-install-srcs && $(MAKE)); \
		slices="$$slices $$slice_dir/libvpx.a"; \
	done; \
	if [ "$(words $(VPX_BUILD_ARCHS))" -gt 1 ]; then \
		lipo -create $$slices -output "$(VPX_TMP_DIR)/libvpx.a"; \
	else \
		cp $$slices "$(VPX_TMP_DIR)/libvpx.a"; \
	fi
else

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
endif

all: .libvpx

clean:
	rm -rf tmp
