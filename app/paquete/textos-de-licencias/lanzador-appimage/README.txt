The AppImage launcher and the libraries inside it
=================================================

This applies only to the AppImage. The .deb does not carry this program.

The first bytes of TALOS-<version>-x86_64.AppImage are a small, separate program: the AppImage launcher ("type2-runtime"),
which mounts the rest of the file and starts TALOS. TALOS uses the binary published by the AppImage project, unmodified:

  type2-runtime, release 20251108, file runtime-x86_64
  sha256 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
  https://github.com/AppImage/type2-runtime/releases/tag/20251108

It is a static executable, so it contains code from these libraries. The text of each licence is in this folder:

  type2-runtime 20251108   MIT               type2-runtime-LICENSE.txt
  libfuse 3.15.0, patched  LGPL-2.1          libfuse-LGPL-2.1.txt
  squashfuse 0.5.2         BSD-2-Clause      squashfuse-LICENSE.txt
  musl libc 1.2.5          MIT and others    musl-COPYRIGHT.txt
  zstd 1.5.6               BSD-3-Clause      zstd-LICENSE.txt
  zlib 1.3.1               zlib              zlib-LICENSE.txt
  mimalloc                 MIT               mimalloc-LICENSE.txt

libfuse
-------

The launcher uses the library libfuse. libfuse and its use are covered by the GNU Lesser General Public License,
version 2.1, whose full text is in libfuse-LGPL-2.1.txt.
Copyright (C) 2001-2007 Miklos Szeredi <miklos@szeredi.hu>; its other authors are listed in its AUTHORS file.

The source code of the library and of the launcher is in appimage-launcher-source.tar.xz, attached to the same release as
this AppImage (https://github.com/talosatelier/talos/releases). It holds these files, also at their authors' sites, with how
to build the launcher again with a modified libfuse:

  libfuse 3.15.0
    https://github.com/libfuse/libfuse/releases/download/fuse-3.15.0/fuse-3.15.0.tar.xz
    sha256 70589cfd5e1cff7ccd6ac91c86c01be340b227285c5e200baa284e401eea2ca0
  the launcher, the change it makes to libfuse (patches/libfuse/mount.c.diff) and the build scripts (BUILD.md)
    https://github.com/AppImage/type2-runtime/tree/20251108
    commit dd6cebedcbddde9c82f89b011e8e1d40b6e43868
  squashfuse 0.5.2
    https://github.com/vasi/squashfuse/archive/0.5.2.tar.gz
    sha256 db0238c5981dabbd80ee09ae15387f390091668ca060a7bc38047912491443d3

To use a rebuilt launcher, put it in front of the rest of the AppImage (bash):

  n=$(./TALOS-<version>-x86_64.AppImage --appimage-offset)
  cat my-launcher <(tail -c +$((n + 1)) TALOS-<version>-x86_64.AppImage) > TALOS-mine.AppImage
  chmod +x TALOS-mine.AppImage
