#!/bin/bash
# postrm del .deb de TALOS: el de electron-builder 26.18.0 (app-builder-lib/templates/linux/after-remove.tpl) tal
# cual, más una cosa al final: borrar la copia compilada del perfil de AppArmor que deja su postinst
# (`apparmor_parser --write-cache`) en /var/cache/apparmor/<huella>/${executable}. Lo usa paquete/configuracion.mjs
# (deb.afterRemove); electron-builder cambia ${executable} y ${sanitizedProductName} al construir.

# Delete the link to the binary
# update-alternatives --remove <name> <path>: 'path' must be the registered alternative binary,
# not the generic symlink — see https://man7.org/linux/man-pages/man1/update-alternatives.1.html
if type update-alternatives >/dev/null 2>&1; then
    update-alternatives --remove '${executable}' '/opt/${sanitizedProductName}/${executable}'
else
    rm -f '/usr/bin/${executable}'
fi

APPARMOR_PROFILE_DEST='/etc/apparmor.d/${executable}'

# Remove and unload apparmor profile.
if [ -f "$APPARMOR_PROFILE_DEST" ]; then
  # Unload the profile from the running kernel before deleting the file so the
  # policy is not left enforced until the next reboot.  Mirror the chroot guard
  # used in the after-install script — live AppArmor operations are not
  # meaningful inside a chroot.
  # https://wiki.debian.org/AppArmor/HowToUse
  if apparmor_status --enabled > /dev/null 2>&1; then
    if ! { [ -x '/usr/bin/ischroot' ] && /usr/bin/ischroot; } && hash apparmor_parser 2>/dev/null; then
      apparmor_parser --remove "$APPARMOR_PROFILE_DEST" || true
    fi
  fi
  rm -f "$APPARMOR_PROFILE_DEST"
fi

# Lo de TALOS: sin esto, tras `apt purge` quedaba /var/cache/apparmor/<huella>/${executable} (visto en Ubuntu 24.04.5).
rm -f /var/cache/apparmor/*/'${executable}'