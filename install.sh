#!/bin/sh
# Adds "Trackball Curve" to your menu, and brings your curve back at login. No root. Run it again if you move this folder.
# Undo: delete the two .desktop files it names.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case $here in *[\"\`\$\\%]*) echo "Move this folder to a path without quotes, \$, %, \\ or backticks." >&2; exit 1;; esac
apps=${XDG_DATA_HOME:-$HOME/.local/share}/applications
auto=${XDG_CONFIG_HOME:-$HOME/.config}/autostart
mkdir -p "$apps" "$auto"
cat > "$apps/trackball-curve.desktop" <<END
[Desktop Entry]
Type=Application
Name=Trackball Curve
Comment=Draw how your trackball or mouse speeds up
Exec=python3 "$here/editor.py"
Icon=input-mouse
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=mouse;trackball;pointer;acceleration;speed;curve;smooth;
END
cat > "$auto/trackball-smooth.desktop" <<END
[Desktop Entry]
Type=Application
Name=Trackball curve at login
Comment=Applies your pointer curve
Exec=python3 "$here/glide.py" login
END
echo "Added $apps/trackball-curve.desktop"
echo "Added $auto/trackball-smooth.desktop"
