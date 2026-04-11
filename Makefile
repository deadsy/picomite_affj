#------------------------------------------------------------------------------
# Makefile for PicoMite running on pico2 (rp2350) devices
# Configured for HDMI and USB.

TOP = $(shell realpath .)

EXT = /home/jasonh/personal/picox/ext
SRC = $(TOP)/src

SDK_PATH = $(EXT)/sdk
TOOLS_PATH = $(EXT)/usr/bin
PICOTOOL = $(EXT)/usr/lib/cmake/picotool
PIOASM = $(EXT)/usr/lib/cmake/pioasm

#------------------------------------------------------------------------------

# pick a rp2350 board
BOARD = waveshare_rp2350_zero

BLD_PATH = $(TOP)/build
SRC_PATH = $(TOP)/src/picomite

.PHONY: all
all: .stamp_src
	cmake -GNinja -S $(SRC_PATH) -B $(BLD_PATH) \
		-DPICO_SDK_PATH=$(SDK_PATH) \
		-DPICO_TOOLCHAIN_PATH=$(TOOLS_PATH) \
		-Dpicotool_DIR=$(PICOTOOL) \
		-Dpioasm_DIR=$(PIOASM) \
		-DCOMPILE=HDMIUSB \
		-DRP2350_BOARD=$(BOARD)
	ninja -C $(BLD_PATH)

#------------------------------------------------------------------------------

.PHONY: clean
clean:
	-rm -rf $(BLD_PATH)

.PHONY: clobber
clobber: clean
	make -C $(SRC) clean
	-rm .stamp*

.stamp_src:
	make -C $(SRC) all
	touch $@

#------------------------------------------------------------------------------
