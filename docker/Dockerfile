# Wine in pure WoW64 mode: x86-64 host process (runs under Rosetta in OrbStack),
# 32-bit Windows code runs inside it. Avoids slow qemu-i386 emulation.
FROM --platform=linux/amd64 archlinux:latest
ENV WINEDEBUG=-all WINEPREFIX=/wine
RUN sed -i "s/^#DisableSandbox/DisableSandbox/" /etc/pacman.conf && grep -q ^DisableSandbox /etc/pacman.conf || echo DisableSandbox >> /etc/pacman.conf; pacman -Syu --noconfirm wine innoextract xorg-server-xvfb && pacman -Scc --noconfirm
RUN wineboot --init && wineserver -w
WORKDIR /src
