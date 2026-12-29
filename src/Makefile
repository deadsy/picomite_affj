#------------------------------------------------------------------------------
# Makefile to get PicoMite sources and apply the AFFJ changes.
#
# src/picomite is generated: pinned upstream tarball + patches/*.patch (in
# order) + overlay/ (new files, copied over the tree). It is made a local git
# repo: the pristine upstream is tagged `upstream`, each patch is one commit
# (subject = patch file name), and the overlay is left uncommitted.
#
# Workflow: edit in src/picomite, commit (or `git commit --fixup` + rebase into
# the right patch's commit), then `make -C src export` to rewrite patches/ from
# the commits. Any change to patches/ or overlay/ makes the next build
# re-extract src/picomite, discarding uncommitted/unexported edits there.
#
# TinyUSB (with Pico-PIO-USB) is fetched by PicoMite's own
# tinyusb-patches/setup-tinyusb.sh into src/tinyusb-master, as upstream does.

TOP = $(shell realpath ..)
DL_DIR = $(TOP)/dl
SRC = $(TOP)/src

.PHONY: all
all: .stamp_picomite .stamp_tinyusb

.PHONY: clean
clean:
	-rm -rf $(PICOMITE_DIR) $(TINYUSB_DIR)
	-rm .stamp*

#-------------------------------------------------------------------------------
# PicoMite

PICOMITE_VER = abe71fe
PICOMITE_URL = https://github.com/UKTailwind/PicoMite/tarball/$(PICOMITE_VER)
PICOMITE_FILE = picomite-$(PICOMITE_VER).tar.gz
PICOMITE_TGZ = $(DL_DIR)/$(PICOMITE_FILE)
PICOMITE_DIR = $(SRC)/picomite

PATCHES = $(sort $(wildcard $(SRC)/patches/*.patch))
OVERLAY = $(shell find $(SRC)/overlay -type f 2>/dev/null)

GIT = git -C $(PICOMITE_DIR) -c diff.mnemonicPrefix=false -c diff.noprefix=false -c user.name=build -c user.email=build@localhost

$(PICOMITE_TGZ):
	mkdir -p $(DL_DIR)
	wget $(PICOMITE_URL) -O $(PICOMITE_TGZ)

.stamp_picomite: $(PICOMITE_TGZ) $(PATCHES) $(OVERLAY)
	-rm -rf $(PICOMITE_DIR)
	mkdir -p $(PICOMITE_DIR)
	tar -C $(PICOMITE_DIR) -zxf $(PICOMITE_TGZ) --strip-components 1
	$(GIT) init -q
	$(GIT) add -A -f
	$(GIT) commit -q -m "PicoMite $(PICOMITE_VER)"
	$(GIT) tag upstream
	for p in $(PATCHES); do \
		echo "applying $$p"; \
		$(GIT) apply --whitespace=nowarn $$p || exit 1; \
		$(GIT) add -A -f; \
		$(GIT) commit -q -m "$$(basename $$p .patch)" || exit 1; \
	done
	if [ -d $(SRC)/overlay ]; then cp -a $(SRC)/overlay/. $(PICOMITE_DIR)/; fi
	touch $@

# Show all AFFJ changes (committed or not) against pristine upstream.
.PHONY: diff
diff:
	@$(GIT) add -A -N
	@$(GIT) diff upstream

# Rewrite patches/ from the commits on top of `upstream` (one patch per commit,
# named by its subject). Touches the stamps so the build doesn't re-extract.
.PHONY: export
export:
	rm -f $(SRC)/patches/*.patch
	mkdir -p $(SRC)/patches
	for c in $$($(GIT) rev-list --reverse upstream..HEAD); do \
		n=$$($(GIT) log -1 --format=%s $$c); \
		$(GIT) diff $$c^ $$c > $(SRC)/patches/$$n.patch; \
	done
	touch .stamp_picomite .stamp_tinyusb

#-------------------------------------------------------------------------------
# TinyUSB (and Pico-PIO-USB), fetched and patched by PicoMite's own script

TINYUSB_DIR = $(SRC)/tinyusb-master

.stamp_tinyusb: .stamp_picomite
	-rm -rf $(TINYUSB_DIR)
	bash $(PICOMITE_DIR)/tinyusb-patches/setup-tinyusb.sh
	touch $@

#-------------------------------------------------------------------------------
