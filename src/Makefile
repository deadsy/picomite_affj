#------------------------------------------------------------------------------
# Makefile to get PicoMite sources.

TOP = $(shell realpath ..)
DL_DIR = $(TOP)/dl

.PHONY: all
all: .stamp_picomite

.PHONY: clean
clean:
	-rm -rf $(PICOMITE_DIR)
	-rm .stamp*

#-------------------------------------------------------------------------------
# PicoMite

PICOMITE_VER = abe71fe
PICOMITE_URL = https://github.com/UKTailwind/PicoMite/tarball/$(PICOMITE_VER)
PICOMITE_FILE = picomite-$(PICOMITE_VER).tar.gz
PICOMITE_TGZ = $(DL_DIR)/$(PICOMITE_FILE)
PICOMITE_DIR = $(TOP)/src/picomite

$(PICOMITE_TGZ):
	mkdir -p $(DL_DIR)
	wget $(PICOMITE_URL) -O $(PICOMITE_TGZ)

.stamp_picomite: $(PICOMITE_TGZ)
	mkdir -p $(PICOMITE_DIR)
	tar -C $(PICOMITE_DIR) -zxf $(PICOMITE_TGZ) --strip-components 1
	#patch -d $(PICOMITE_DIR) -p1 < 100-vga_usb_rp2350.patch
	#patch -d $(PICOMITE_DIR) -p1 < 200-hstx_hardcode.patch
	touch $@

#-------------------------------------------------------------------------------
