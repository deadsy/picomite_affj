# Port of PicoMite to the Adafruit Fruit Jam (AFFJ)

The task is to take a pinned release of the PicoMite code and to modify it to run on the AFFJ.

# Source Code

Modifications are in the form of:

 * patches to existing source code
 * new files overalid into the existing source code

The source code for the build is created by:

 * un-tarring the pinned release
 * applying patches to that source code
 * overlaying new files (if needed) into that source code

This method is adopted to cleanly maintain a distinction between the original source and the modifcations needed to make it work on the AFFJ.
In the future I may upstream these changes to the PicoMite repo to provide out-of-the-box AFFJ support.

# Build

The source code is built using cmake/ninja and the build artifacts are created in a "build" directory.

# Resources

The pico sdk and associated build tools can be found locally under ~/personal/picox.
Other than references to sdk code, the code should be self contained (this repo + pico sdk only)

# Features

 * DVI output support uses the HSTX driver
 * USB supports the AFFJ USB hub
 * HID device support (keyboard, mouse)
 * SD Card is supported
 * Sound output is supported

# Development

 * Autonomous development using the carnot (~/work/carnot) affj target (tm6)
