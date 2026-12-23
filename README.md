# Trackball Curve

Draw how your trackball or mouse speeds up, and feel it right away. For Linux on X11.

![The curve editor](screenshot.png)

- **Draw the curve.** Drag a dot and let go. Double-click adds a dot, right-click removes one.
- **Try it safely.** A curve works only while the app is open, until you press **Apply to system**. If the app closes or crashes, your own curve comes back.
- **Smooth.** Evens out a jumpy pointer (see below). On by default.
- **Save curves by name**, compare with the Linux default, undo.
- **Measure it.** A smoothness test (follow a dot) and a challenge (click, steer, creep) show min, average and max for your last runs.

## Install

You need X11 (not Wayland), the libinput driver, Python 3.9 or newer, GTK 3 and `xinput`. On Debian, Ubuntu or MX:

```sh
sudo apt install xinput python3-gi python3-gi-cairo gir1.2-gtk-3.0 libxtst6
git clone https://github.com/george-viaud/trackball-curve.git
cd trackball-curve
./editor.py
```

The first start asks which device it is for. `./install.sh` adds it to your menu and brings your curve back at login.

## Pointer acting up?

```sh
python3 glide.py off     # stop smoothing
python3 curve.py off     # back to the normal adaptive curve
```

## Why Smooth exists

With a custom curve, libinput works out the speed from a single report, with no averaging. Bluetooth reports arrive unevenly, sometimes two at once, so the same steady roll looks slow, then fast, then slow. The steeper your curve, the bigger the jumps.

`glide.py` does that sum itself. It averages the speed over about 40 ms and pays the movement out over about 10 ms, which is the delay it adds. It needs no root: it sets the driver's own movement to zero, reads the raw reports through `xinput` and moves the pointer through XTEST. Clicks and scrolling stay with the driver. If it stops, crashes or hangs, a watchdog gives the device back within about 3 seconds.

## Good to know

- Tested on one machine: a Bluetooth trackball on MX Linux (Debian 13), Xfce, libinput 1.28.1.
- Two connected devices with the same name are not told apart.
- With Smooth off, the driver forgets the curve when the device reconnects. The app puts it back while it is open.
- Your curves and test runs are plain files in this folder. Nothing leaves your computer.
- `./test_editor.py` runs the checks. They never touch your real device.

## License

Public domain ([Unlicense](LICENSE)).
