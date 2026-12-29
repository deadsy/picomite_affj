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

# PicoMite build variant (upstream CMakeLists.txt COMPILE)
VARIANT = FRUITJAM

BLD_PATH = $(TOP)/build
SRC_PATH = $(TOP)/src/picomite

.PHONY: all
all: src
	cmake -GNinja -S $(SRC_PATH) -B $(BLD_PATH) \
		-DPICO_SDK_PATH=$(SDK_PATH) \
		-DPICO_TOOLCHAIN_PATH=$(TOOLS_PATH) \
		-Dpicotool_DIR=$(PICOTOOL) \
		-Dpioasm_DIR=$(PIOASM) \
		-DCOMPILE=$(VARIANT)
	ninja -C $(BLD_PATH)
	PATH=$(TOOLS_PATH):$$PATH python3 -I $(SRC_PATH)/tools/GetHighestHexAddress.py \
		$(BLD_PATH)/PicoMite.hex $(BLD_PATH)/PicoMite.elf.map

#------------------------------------------------------------------------------

.PHONY: clean
clean:
	-rm -rf $(BLD_PATH)

.PHONY: clobber
clobber: clean
	make -C $(SRC) clean

.PHONY: src
src:
	make -C $(SRC) all

#------------------------------------------------------------------------------
